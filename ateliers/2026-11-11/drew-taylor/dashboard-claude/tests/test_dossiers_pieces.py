import os

import pytest

from app import dossiers, pieces


@pytest.fixture
def maison(tmp_path):
    m = tmp_path / "maison"
    for d in ("Projets/Socle", ".ssh", "Library/CloudStorage/GoogleDrive-compte/Mon Drive/Client", "Library/Preferences",
              "Library/CloudStorage/GoogleDrive-compte/Mon Drive/.cache", "Documents"):
        (m / d).mkdir(parents=True)
    (m / "Documents" / "lien-ssh").symlink_to(m / ".ssh")
    (m / "fichier.txt").write_text("x")
    return m


def test_dossier_accepte_et_chemin_reel(maison):
    assert dossiers.valider("~/Projets/Socle", maison) == os.path.realpath(maison / "Projets/Socle")
    assert dossiers.valider(str(maison / "Projets" / ".." / "Documents"), maison).endswith("/Documents")


@pytest.mark.parametrize("chemin", ["~/.ssh", "~/Documents/lien-ssh", "~/Library/Preferences", "~/Library", "~/Library/CloudStorage",
                                    "~/Library/CloudStorage/GoogleDrive-compte/Mon Drive/.cache", "/etc", "~/../",
                                    "~/inexistant", "~/fichier.txt", "Projets", "", "~/x\x00y"])
def test_dossiers_refuses(maison, chemin):
    with pytest.raises(dossiers.DossierRefuse):
        dossiers.valider(chemin, maison)


def test_parcourir_cache_les_dossiers_sensibles(maison):
    r = dossiers.parcourir("~", maison)
    assert r["chemin"] == "~" and r["parent"] is None and r["dossiers"] == ["Documents", "Projets"]
    assert r["cloud"] == [{"chemin": "~/Library/CloudStorage/GoogleDrive-compte", "nom": "Google Drive"}]
    assert dossiers.parcourir("~/Projets", maison) == {"chemin": "~/Projets", "parent": "~", "dossiers": ["Socle"], "affiche": "~/Projets", "cloud": []}
    d = dossiers.parcourir("~/Library/CloudStorage/GoogleDrive-compte", maison)
    assert d["parent"] == "~" and d["dossiers"] == ["Mon Drive"], "remonte vers ~, jamais dans ~/Library"


def test_dossier_cloud_seulement_avec_confirmation(maison):
    drive = "~/Library/CloudStorage/GoogleDrive-compte/Mon Drive/Client"
    with pytest.raises(dossiers.ConfirmationCloud):
        dossiers.valider(drive, maison)
    chemin = dossiers.valider(drive, maison, cloud_ok=True)
    assert chemin.endswith("Mon Drive/Client") and dossiers.nature(chemin, maison) == "cloud"
    assert dossiers.nature(dossiers.valider("~/Projets", maison), maison) == "local"
    with pytest.raises(dossiers.DossierRefuse) as e:
        dossiers.valider("~/Library/Preferences", maison, cloud_ok=True)
    assert not isinstance(e.value, dossiers.ConfirmationCloud), "la confirmation n'ouvre jamais le reste de ~/Library"


def test_nom_propre():
    assert pieces.nom_propre("../../etc/passwd") == "passwd"
    assert pieces.nom_propre(".cache") == "cache"
    assert pieces.nom_propre("Devis\nclient.pdf") == "Devisclient.pdf"
    assert pieces.nom_propre("") == "fichier"
    assert pieces.nom_propre("a" * 200 + ".step").endswith(".step") and len(pieces.nom_propre("a" * 200 + ".step")) <= 100


def test_ranger_retrouver_et_refuser(tmp_path):
    r = pieces.ranger(tmp_path, "plan socle.step", b"ISO-10303")
    assert r["nom"] == "plan socle.step" and r["taille"] == 9
    p = pieces.chemin(tmp_path, r["id"])
    assert p is not None and p.read_bytes() == b"ISO-10303"
    assert pieces.chemin(tmp_path, "2026-11-21/abcdef12-../../x") is None
    assert pieces.chemin(tmp_path, "inventé") is None
    with pytest.raises(ValueError):
        pieces.ranger(tmp_path, "vide.txt", b"")
    with pytest.raises(ValueError):
        pieces.ranger(tmp_path, "gros.bin", b"0" * (pieces.TAILLE_MAX + 1))


def test_texte_pour_claude():
    assert pieces.texte_pour_claude([]) == ""
    assert "- /a/b.pdf" in pieces.texte_pour_claude(["/a/b.pdf"])


def test_separer_pour_l_historique():
    t = "Regarde ça" + pieces.texte_pour_claude(["/x/pieces-jointes/2026-11-21/abcd1234-plan socle.step"])
    assert pieces.separer(t) == ("Regarde ça", ["plan socle.step"])
    assert pieces.separer("simple") == ("simple", [])


async def test_dossiers_transmis_a_claude_code_et_relance():
    from app.claude import Conversation

    async def rien(ev):
        pass
    c = Conversation(rien, cwd="/tmp", dossiers=lambda conv: ["/global", "/pieces"] + conv.dossiers_conv)
    await c.regler_dossiers(["/plans"])
    assert c._options().add_dirs == ["/global", "/pieces", "/plans"]
    assert c._reconnecter is False, "pas encore lancé : rien à relancer"
    c._client = object()
    await c.regler_dossiers([])
    assert c._reconnecter is True and c._options().add_dirs == ["/global", "/pieces"]
    c._client = None


def test_tampon_assez_grand_pour_un_pdf_joint():
    """Bug du 21/11 : « JSON message exceeded maximum buffer size of 1048576 » quand Claude lit un PDF joint."""
    from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport

    from app.claude import Conversation

    async def rien(ev):
        pass
    o = Conversation(rien, cwd="/tmp")._options()
    t = SubprocessCLITransport(prompt="", options=o)
    assert t._max_buffer_size >= pieces.TAILLE_MAX * 4 // 3 + 1024 * 1024, "pièce jointe de 30 Mo encodée en base64"


def test_affichage_sans_adresse_du_compte(maison):
    c = dossiers.valider("~/Library/CloudStorage/GoogleDrive-compte/Mon Drive/Client", maison, cloud_ok=True)
    assert dossiers.affiche(c, maison) == "Google Drive/Mon Drive/Client"
    assert dossiers.affiche(dossiers.valider("~/Projets", maison), maison) == "~/Projets"


class _FauxClient:
    """Claude Code simulé : retient les messages reçus, répond tout de suite."""
    recus: list = []

    def __init__(self, options=None):
        self.options = options

    async def connect(self):
        pass

    async def disconnect(self):
        pass

    async def query(self, message):
        _FauxClient.recus.append(message)

    async def receive_messages(self):
        from claude_agent_sdk import ResultMessage
        yield ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1,
                            session_id="11111111-2222-4333-8444-555555555555", total_cost_usd=0.0, result="ok")

    async def get_context_usage(self):
        raise RuntimeError("non simulé")


async def test_claude_est_prevenu_des_dossiers_ouverts(monkeypatch):
    """Bug du 22/11 : l'accès était donné (--add-dir) mais Claude ne savait pas quel dossier on lui avait ouvert."""
    from app import claude as module
    monkeypatch.setattr(module, "ClaudeSDKClient", _FauxClient)
    _FauxClient.recus = []

    async def rien(ev):
        pass
    c = module.Conversation(rien, cwd="/tmp", dossiers=lambda conv: ["/Drive/Formation", *conv.dossiers_conv])
    await c.tour("Analyse le dossier")
    assert "/Drive/Formation" in _FauxClient.recus[-1] and _FauxClient.recus[-1].startswith("Analyse le dossier")
    await c.tour("Et la suite ?")
    assert _FauxClient.recus[-1] == "Et la suite ?", "déjà annoncé à ce Claude Code : pas de répétition"
    await c.regler_dossiers(["/Plans"])   # ajout en cours de conversation → relance → nouvelle annonce
    await c.tour("Regarde les plans")
    assert "/Plans" in _FauxClient.recus[-1] and "/Drive/Formation" in _FauxClient.recus[-1]


def test_annonce_des_dossiers_masquee_dans_l_historique():
    from app import historique
    from app.claude import annonce_dossiers
    brut = [{"type": "user", "message": {"role": "user", "content": "Analyse le dossier" + annonce_dossiers(["/Drive/Formation"])}}]
    assert historique.convertir(brut)[0]["texte"] == "Analyse le dossier"


async def test_dossier_ajoute_dans_la_page_vaut_aussi_pour_une_conversation_ouverte(monkeypatch):
    """Bug du 22/11 (2e symptôme) : ajouté dans la page Dossiers pendant une conversation → ignoré par elle."""
    from app import claude as module
    monkeypatch.setattr(module, "ClaudeSDKClient", _FauxClient)
    _FauxClient.recus = []
    globaux = []

    async def rien(ev):
        pass
    c = module.Conversation(rien, cwd="/tmp", dossiers=lambda conv: list(globaux))
    await c.tour("Bonjour")
    globaux.append("/Drive/Formation")  # ajouté depuis la page Dossiers
    await c.tour("Analyse le dossier")
    assert "/Drive/Formation" in _FauxClient.recus[-1]
