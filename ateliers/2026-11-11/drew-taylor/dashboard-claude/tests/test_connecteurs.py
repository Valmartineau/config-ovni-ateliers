import json

import pytest
from app import connecteurs

LISTE = [{"id": "superpowers@claude-plugins-official", "version": "7.0.2", "scope": "user", "enabled": True},
         {"id": "ma-dictee@inline", "scope": "session", "enabled": True},
         {"id": "outil@synced", "scope": "synced", "enabled": True}]


def test_mcp_traduit_en_francais():
    m = connecteurs.mcp_public({"name": "claude.ai Gmail", "status": "needs-auth", "scope": "claudeai", "config": {"type": "claudeai-proxy"},
                                "tools": [{"name": "search"}, {"name": "send"}]})
    assert m["libelle"] == "Connexion à autoriser" and m["portee_libelle"] == "Compte claude.ai"
    assert m["outils"] == ["search", "send"] and m["nb_outils"] == 2


def test_plugins_seuls_ceux_de_l_utilisateur_sont_modifiables():
    p = [connecteurs.plugin_public(x) for x in LISTE]
    assert [x["modifiable"] for x in p] == [True, False, False]
    assert p[0]["nom"] == "superpowers" and p[0]["source"] == "claude-plugins-official"


@pytest.fixture
def faux_claude(monkeypatch):
    appels, etat = [], {"liste": [dict(x) for x in LISTE]}

    async def faux(*args):
        appels.append(args)
        if args[0] == "list":
            return json.dumps(etat["liste"])
        etat["liste"][0]["enabled"] = args[0] == "enable"
        return "{}"
    monkeypatch.setattr(connecteurs, "_claude_plugin", faux)
    return appels


async def test_basculer_plugin_par_la_commande_officielle(faux_claude):
    p = await connecteurs.basculer_plugin("superpowers@claude-plugins-official", False)
    assert p["actif"] is False
    assert ("disable", "superpowers@claude-plugins-official", "--scope", "user") in faux_claude


async def test_plugins_non_modifiables_ou_inconnus_refuses(faux_claude):
    with pytest.raises(connecteurs.ConnecteurErreur):
        await connecteurs.basculer_plugin("ma-dictee@inline", False)
    with pytest.raises(connecteurs.ConnecteurErreur):
        await connecteurs.basculer_plugin("invente@nulle-part", True)
    assert not any(a[0] in ("enable", "disable") for a in faux_claude)


class FauxClient:
    def __init__(self):
        self.actions = []

    async def connect(self):
        pass

    async def disconnect(self):
        pass

    async def get_mcp_status(self):
        return {"mcpServers": [{"name": "claude.ai Gmail", "status": "connected"}]}

    async def toggle_mcp_server(self, nom, on):
        self.actions.append(("toggle", nom, on))

    async def reconnect_mcp_server(self, nom):
        self.actions.append(("reconnect", nom))


async def test_mcp_nom_verifie_avant_d_agir(monkeypatch):
    c = FauxClient()
    monkeypatch.setattr(connecteurs, "_client", lambda cwd: c)
    await connecteurs.agir_mcp("/x", "claude.ai Gmail", "desactiver")
    assert c.actions == [("toggle", "claude.ai Gmail", False)]
    with pytest.raises(connecteurs.ConnecteurErreur):
        await connecteurs.agir_mcp("/x", "serveur inventé", "activer")
    with pytest.raises(connecteurs.ConnecteurErreur):
        await connecteurs.agir_mcp("/x", "claude.ai Gmail", "supprimer")
    assert len(c.actions) == 1
