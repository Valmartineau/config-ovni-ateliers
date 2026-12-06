from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.serveur import creer_app

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
def client(tmp_path):
    cfg = Config(port=8765, donnees=tmp_path / "data", taches=tmp_path / "taches.md", todo_ice=tmp_path / "todo.md",
                 vault=tmp_path / "vault", claude_md=tmp_path / "CLAUDE.md", dossier_travail=tmp_path)
    return TestClient(creer_app(cfg), base_url="http://127.0.0.1:8765")


def test_page_d_accueil_servie(client):
    assert client.get("/").status_code == 200


def test_service_worker_servi_a_la_racine(client):
    r = client.get("/sw.js")
    assert r.status_code == 200
    assert "javascript" in r.headers["content-type"]
    assert r.headers["cache-control"] == "no-store"


def test_autre_site_refuse(client):
    r = client.get("/api/sante", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403, "une page d'un autre site ne doit pas pouvoir appeler le serveur"


def test_nom_d_hote_piege_refuse(tmp_path):
    cfg = Config(port=8765, donnees=tmp_path / "d")
    r = TestClient(creer_app(cfg), base_url="http://evil.example:8765").get("/api/sante")
    assert r.status_code == 403


def test_disposition_valide_enregistree_et_invalide_refusee(client):
    assert client.put("/api/reglages/disposition", json={"valeur": [["agenda", "L"], ["quota", "S"]]}).status_code == 200
    assert client.get("/api/reglages").json()["disposition"] == [["agenda", "L"], ["quota", "S"]]
    assert client.put("/api/reglages/disposition", json={"valeur": [["virus", "L"]]}).status_code == 400


def test_widgets_travaux_outils_memoire_acceptes(client):
    valeur = [["travaux", "M"], ["outils", "L"], ["memoire", "M"]]
    assert client.put("/api/reglages/disposition", json={"valeur": valeur}).status_code == 200
    assert client.get("/api/reglages").json()["disposition"] == valeur


def test_teinte_avec_couleur_invalide_refusee(client):
    bonne = [{"id": "t1", "nom": "Forêt", "a": "#3fb37f", "b": "#f2a7c3"}]
    assert client.put("/api/reglages/teintes", json={"valeur": bonne}).status_code == 200
    mauvaise = [{"id": "t1", "nom": "x", "a": "red;}</style>", "b": "#ffffff"}]
    assert client.put("/api/reglages/teintes", json={"valeur": mauvaise}).status_code == 400


def test_mode_clair_enregistre_et_mode_inconnu_refuse(client):
    assert client.get("/api/reglages").json()["mode"] == "auto", "par défaut le dashboard suit le Mac"
    assert client.put("/api/reglages/mode", json={"valeur": "clair"}).status_code == 200
    assert client.get("/api/reglages").json()["mode"] == "clair"
    assert client.put("/api/reglages/mode", json={"valeur": "rose"}).status_code == 400


def test_dictee_refuse_un_faux_enregistrement(client):
    r = client.post("/api/dictee", content=b"<script>", headers={"Content-Type": "audio/wav"})
    assert r.status_code == 400 and "WAV" in r.json()["detail"]


def test_reglage_inconnu_refuse(client):
    assert client.put("/api/reglages/ical_url", json={"valeur": "https://x"}).status_code == 404, \
        "le lien iCal ne s'écrit que par la route dédiée qui le vérifie"


def test_taches_aller_retour(client):
    t = client.post("/api/taches", json={"texte": "Rappeler le menuisier", "section": "Perso"}).json()
    assert client.patch(f"/api/taches/{t['id']}").json()["fait"] is True
    assert client.patch("/api/taches/inconnue").status_code == 409


def test_image_acceptee_et_faux_fichier_refuse(client):
    r = client.post("/api/images", files={"fichier": ("a.png", PNG, "image/png")})
    assert r.status_code == 200
    assert client.get(r.json()["url"]).status_code == 200
    faux = client.post("/api/images", files={"fichier": ("a.png", b"<script>", "image/png")})
    assert faux.status_code == 400, "un fichier qui n'est pas une image doit être refusé"


def test_chemin_d_image_piege_refuse(client):
    assert client.get("/api/images/..%2F..%2Fetc%2Fpasswd").status_code == 404


def test_action_rapide_tache_ecrit_dans_le_fichier(client, tmp_path):
    r = client.post("/api/rapide/valider", json={"genre": "tache", "titre": "Rappeler le menuisier", "section": "Perso"})
    assert r.status_code == 200
    assert "- [ ] Rappeler le menuisier" in (tmp_path / "taches.md").read_text(encoding="utf-8")


def test_ajout_agenda_inerte_tant_que_non_valide(client):
    r = client.post("/api/rapide/valider", json={"genre": "agenda", "titre": "Coiffeur", "date": "2026-11-19", "heure": "10:30"})
    assert r.status_code == 409, "aucune écriture dans l'agenda avant validation par l'utilisateur"


def test_agenda_non_configure(client):
    assert client.get("/api/agenda").json() == {"configure": False, "evenements": []}


def test_lien_ical_de_partage_refuse(client):
    r = client.put("/api/agenda/lien", json={"url": "https://calendar.google.com/calendar/u/0?cid=abc"})
    assert r.status_code == 400 and "adresse secrète" in r.json()["detail"]


def test_websocket_projet_inconnu_refuse(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/conversation?projet=../../etc", headers={"Origin": "http://127.0.0.1:8765"}) as ws:
            ws.receive_json()


def test_websocket_d_un_autre_site_refuse(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/conversation", headers={"Origin": "https://evil.example"}) as ws:
            ws.receive_json()


def test_quota_sans_terminal_passe_par_usage(client, monkeypatch):
    from app import quota
    appels = []

    async def faux_usage(cwd):
        appels.append(cwd)
        return "Current session: 12% used\nCurrent week (all models): 34% used"
    monkeypatch.setattr(quota, "interroger", faux_usage)
    pc = client.get("/api/quota").json()["pourcentages"]
    assert pc["cinq_heures"] == {"pourcentage": 12} and pc["sept_jours"] == {"pourcentage": 34}
    client.get("/api/quota")
    assert len(appels) == 1, "le résultat doit être gardé quelques minutes, pas redemandé à chaque affichage"
    assert appels[0].endswith("interne"), "l'appel interne ne doit pas apparaître dans l'historique"


def test_quota_usage_en_panne_ne_casse_rien(client, monkeypatch):
    from app import quota

    async def en_panne(cwd):
        raise RuntimeError("claude introuvable")
    monkeypatch.setattr(quota, "interroger", en_panne)
    r = client.get("/api/quota")
    assert r.status_code == 200 and r.json()["pourcentages"] is None


def test_prenom_enregistre_et_valide(client):
    assert client.get("/api/reglages").json()["prenom"] == ""
    assert client.put("/api/reglages/prenom", json={"valeur": "  Alex "}).status_code == 200
    assert client.get("/api/reglages").json()["prenom"] == "Alex"
    for mauvais in ["x" * 31, "A\nB", 12, None]:
        assert client.put("/api/reglages/prenom", json={"valeur": mauvais}).status_code == 400, mauvais


def test_reglage_de_conversation_valide(client):
    with client.websocket_connect("ws://127.0.0.1:8765/ws/conversation", headers={"Origin": "http://127.0.0.1:8765"}) as ws:
        assert ws.receive_json() == {"type": "reprise", "occupe": False, "modele": "default", "mode": "default", "effort": "default"}
        assert ws.receive_json() == {"type": "dossiers_conv", "dossiers": []}
        ws.send_json({"type": "regler", "mode": "acceptEdits", "modele": "opus"})
        assert ws.receive_json() == {"type": "reglages_conv", "modele": "opus", "mode": "acceptEdits", "effort": "default"}
        ws.send_json({"type": "regler", "modele": "../../etc"})
        assert ws.receive_json()["type"] == "erreur"
        ws.send_json({"type": "regler", "mode": "bypassPermissions"})
        assert ws.receive_json() == {"type": "erreur", "message": "Mode inconnu."}


def test_ordre_du_menu_et_epingles(client):
    ok = client.put("/api/reglages/menu_ordre", json={"valeur": ["taches", "accueil", "historique"]})
    assert ok.status_code == 200
    assert client.put("/api/reglages/menu_ordre", json={"valeur": ["accueil", "accueil"]}).status_code == 400, "pas de doublon"
    assert client.put("/api/reglages/menu_ordre", json={"valeur": ["../../etc"]}).status_code == 400, "routes connues seulement"
    uuid = "2cc1a467-6fef-4024-9917-317a5cad205f"
    bon = [{"genre": "conversation", "id": uuid, "titre": "OBD"}, {"genre": "projet", "id": "NAS", "titre": "NAS", "x": 1}]
    assert client.put("/api/reglages/epingles", json={"valeur": bon}).status_code == 200
    r = client.get("/api/reglages").json()
    assert r["menu_ordre"] == ["taches", "accueil", "historique"]
    assert r["epingles"][1] == {"genre": "projet", "id": "NAS", "titre": "NAS"}, "champs inconnus retirés"
    for mauvais in ([{"genre": "conversation", "id": "pas-un-uuid", "titre": "x"}], [{"genre": "fichier", "id": "x", "titre": "x"}],
                    [{"genre": "projet", "id": "NAS", "titre": " \n "}], [bon[0], bon[0]], [{"genre": "projet", "id": str(i), "titre": "x"} for i in range(13)]):
        assert client.put("/api/reglages/epingles", json={"valeur": mauvais}).status_code == 400, mauvais


def test_agenda_date_de_debut_validee(client):
    client.app.state.store.set("ical_url", "https://exemple.invalid/basic.ics")
    assert client.get("/api/agenda?debut=pas-une-date").status_code == 400
    assert client.get("/api/agenda?debut=1990-01-01").status_code == 400



def test_titre_d_epingle_normalise(client):
    p = [{"genre": "projet", "id": "NAS", "titre": "Ligne 1\nLigne\u00a02"}]
    assert client.put("/api/reglages/epingles", json={"valeur": p}).status_code == 200
    assert client.get("/api/reglages").json()["epingles"][0]["titre"] == "Ligne 1 Ligne 2"


def test_identifiant_de_plugin_jamais_une_option(client):
    assert client.post("/api/connecteurs/plugins", json={"id": "--all", "actif": False}).status_code == 400


def test_suggestions_de_fichiers_du_dossier_de_la_conversation(client, tmp_path):
    (tmp_path / "plan-socle.md").write_text("x")
    with client.websocket_connect("ws://127.0.0.1:8765/ws/conversation", headers={"Origin": "http://127.0.0.1:8765"}) as ws:
        ws.receive_json(); ws.receive_json()  # reprise, dossiers de la conversation
        ws.send_json({"type": "fichiers", "q": "socle", "n": 3})
        r = ws.receive_json()
        assert r == {"type": "fichiers", "n": 3, "chemins": ["plan-socle.md"]}, "chemins relatifs au dossier, jamais absolus"


def _fausse_session(racine, cwd):
    """Une conversation Claude Code minimale dans un dossier de config temporaire (jamais le vrai ~/.claude)."""
    import json
    sid = "11111111-2222-4333-8444-555555555555"
    import os
    import re
    dossier = racine / "projects" / re.sub(r"[^a-zA-Z0-9]", "-", os.path.realpath(cwd))
    dossier.mkdir(parents=True)
    lignes = [{"type": "user", "uuid": "u1", "sessionId": sid, "cwd": str(cwd), "timestamp": "2026-11-21T10:00:00Z",
               "message": {"role": "user", "content": "Prépare le socle"}},
              {"type": "assistant", "uuid": "a1", "parentUuid": "u1", "sessionId": sid, "cwd": str(cwd), "timestamp": "2026-11-21T10:00:05Z",
               "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/x/socle.md"}},
                                                            {"type": "text", "text": "Le socle est prêt."}]}}]
    (dossier / f"{sid}.jsonl").write_text("\n".join(json.dumps(l) for l in lignes) + "\n")
    return sid


def test_renommer_et_exporter_une_conversation(client, tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    sid = _fausse_session(tmp_path / "cfg", tmp_path)
    assert client.put(f"/api/conversations/{sid}/titre", json={"titre": "  "}).status_code == 400
    assert client.put(f"/api/conversations/{sid}/titre", json={"titre": "x" * 81}).status_code == 400
    r = client.put(f"/api/conversations/{sid}/titre", json={"titre": "Socle  vitrine"})
    assert r.status_code == 200 and r.json()["titre"] == "Socle vitrine"
    assert client.get(f"/api/conversations/{sid}").json()["titre"] == "Socle vitrine", "titre relu par Claude Code"
    e = client.get(f"/api/conversations/{sid}/export")
    assert e.status_code == 200 and "attachment" in e.headers["content-disposition"]
    assert e.text.startswith("# Socle vitrine") and "## Moi\n\nPrépare le socle" in e.text and "- Lit socle.md" in e.text
    assert "Le socle est prêt." in e.text
    assert client.get("/api/conversations/pas-un-uuid/export").status_code in (400, 404)


def test_page_claude_code_lecture_seule(client, tmp_path):
    import json
    (tmp_path / "settings.json").write_text(json.dumps({"permissions": {"deny": ["Bash(git push:*)"]}, "env": {"JETON": "secret-123"}}))
    r = client.get("/api/claude-code")
    assert r.status_code == 200 and r.json()["sources"][0]["regles"]["deny"] == ["Bash(git push:*)"]
    assert "secret-123" not in r.text


def test_piece_jointe_rangee_et_dossiers_valides(client, tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / "Projets").mkdir(); (tmp_path / ".ssh").mkdir()
    r = client.post("/api/pieces", files={"fichier": ("../plan socle.step", b"ISO-10303", "application/octet-stream")})
    assert r.status_code == 200 and r.json()["nom"] == "plan socle.step"
    assert client.post("/api/pieces", files={"fichier": ("vide.txt", b"", "text/plain")}).status_code == 400
    assert client.post("/api/dossiers", json={"chemin": "~/.ssh"}).status_code == 400
    ok = client.post("/api/dossiers", json={"chemin": "~/Projets"})
    assert ok.status_code == 200 and ok.json()["dossiers"][0]["court"] == "~/Projets"
    vus = client.get("/api/dossiers/parcourir", params={"chemin": "~"}).json()["dossiers"]
    assert "Projets" in vus and ".ssh" not in vus
    assert client.post("/api/dossiers/retirer", json={"chemin": ok.json()["dossiers"][0]["chemin"]}).json()["dossiers"] == []


def test_dossier_ajoute_a_la_conversation_par_la_page(client, tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / "Plans").mkdir()
    with client.websocket_connect("ws://127.0.0.1:8765/ws/conversation", headers={"Origin": "http://127.0.0.1:8765"}) as ws:
        ws.receive_json(); ws.receive_json()
        ws.send_json({"type": "ajouter_dossier", "chemin": "/etc"})
        assert ws.receive_json()["type"] == "erreur_dossier"
        ws.send_json({"type": "ajouter_dossier", "chemin": "~/Plans"})
        r = ws.receive_json()
        assert r["type"] == "dossiers_conv" and r["dossiers"][0]["court"] == "~/Plans"


def test_memoire_legere_sans_texte(client, tmp_path):
    (tmp_path / "mem").mkdir()
    r = client.get("/api/memoire", params={"leger": "true"})
    assert r.status_code == 200 and all("texte" not in s for s in r.json()["souvenirs"])


def test_dossier_cloud_demande_confirmation(client, tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / "Library/CloudStorage/GoogleDrive-compte/Mon Drive/Client").mkdir(parents=True)
    drive = "~/Library/CloudStorage/GoogleDrive-compte/Mon Drive/Client"
    assert client.post("/api/dossiers", json={"chemin": drive}).status_code == 409
    ok = client.post("/api/dossiers", json={"chemin": drive, "confirme": True})
    assert ok.status_code == 200 and ok.json()["dossiers"][0]["nature"] == "cloud"
    with client.websocket_connect("ws://127.0.0.1:8765/ws/conversation", headers={"Origin": "http://127.0.0.1:8765"}) as ws:
        ws.receive_json(); ws.receive_json()
        ws.send_json({"type": "ajouter_dossier", "chemin": drive})
        assert ws.receive_json()["type"] == "confirmer_dossier"
        ws.send_json({"type": "ajouter_dossier", "chemin": drive, "confirme": True})
        assert ws.receive_json()["dossiers"][0]["nature"] == "cloud"
