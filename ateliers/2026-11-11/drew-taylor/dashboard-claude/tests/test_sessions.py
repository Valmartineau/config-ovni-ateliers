import json
from types import SimpleNamespace

from app import historique, sessions


def ecrire(dossier, pid, **d):
    (dossier / f"{pid}.json").write_text(json.dumps({"pid": pid, **d}), encoding="utf-8")


def test_etats_des_sessions_vivantes(tmp_path):
    ecrire(tmp_path, 1, sessionId="a", status="waiting", waitingFor="permission prompt", entrypoint="cli")
    ecrire(tmp_path, 2, sessionId="b", status="busy", entrypoint="sdk-py", kind="bg")
    ecrire(tmp_path, 3, sessionId="c", status="waiting", waitingFor="user input")
    ecrire(tmp_path, 4, sessionId="d", status="idle")
    ecrire(tmp_path, 99, sessionId="morte", status="busy")
    (tmp_path / "abime.json").write_text("{pas du json", encoding="utf-8")
    e = sessions.etats(tmp_path, vivant=lambda pid: pid != 99)
    assert e["a"]["statut"] == "accord" and e["a"]["libelle"] == "Attend ton accord" and e["a"]["origine"] == "Terminal"
    assert e["b"]["statut"] == "travaille" and e["b"]["arriere_plan"] is True
    assert e["c"]["statut"] == "attend"
    assert e["d"]["statut"] == "ouverte"
    assert "morte" not in e, "un processus disparu n'est plus une session ouverte"


def test_dossier_absent(tmp_path):
    assert sessions.etats(tmp_path / "rien") == {}


def test_details_et_projet_le_plus_precis():
    s = [SimpleNamespace(session_id="1", custom_title=None, summary="Agenda", first_prompt="Ajoute l'agenda", last_modified=5,
                         cwd="/Users/alex/dashboard-claude/app", git_branch="main", created_at=1, file_size=10)]
    proj = [{"nom": "Config", "dossier": "/Users/alex"}, {"nom": "Dashboard", "dossier": "/Users/alex/dashboard-claude"},
            {"nom": "Autre", "dossier": "/Users/alex/dashboard"}]
    c = historique.conversations(lambda limit: s, [], 30, proj)[0]
    assert c["projet"] == "Dashboard" and c["branche"] == "main" and c["premier"] == "Ajoute l'agenda"


def test_recherche_dans_les_messages(tmp_path):
    (tmp_path / "1.jsonl").write_text('{"message":"Plaques de Liège"}\n', encoding="utf-8")
    (tmp_path / "2.jsonl").write_text('{"message":"autre"}\n', encoding="utf-8")
    fichiers = [("1", tmp_path / "1.jsonl"), ("2", tmp_path / "2.jsonl"), ("3", tmp_path / "absent.jsonl")]
    assert historique.chercher(fichiers, "liège") == ({"1"}, False), "un fichier introuvable rend la recherche partielle"
    assert historique.chercher(fichiers[:2], "liège") == ({"1"}, True)
    assert historique.chercher(fichiers, "  ") == (set(), True)


def test_recherche_continue_apres_un_gros_fichier(tmp_path):
    (tmp_path / "gros.jsonl").write_text("x" * 100, encoding="utf-8")
    (tmp_path / "petit.jsonl").write_text("liège", encoding="utf-8")
    trouves, complete = historique.chercher([("g", tmp_path / "gros.jsonl"), ("p", tmp_path / "petit.jsonl")], "liège", limite_octets=50)
    assert trouves == {"p"} and complete is False


def test_exclusion_par_dossier_et_non_par_prefixe():
    assert historique._exclue("/tmp/a", ["/tmp"]) and historique._exclue("/tmp", ["/tmp/"])
    assert not historique._exclue("/tmpwork/a", ["/tmp"])
