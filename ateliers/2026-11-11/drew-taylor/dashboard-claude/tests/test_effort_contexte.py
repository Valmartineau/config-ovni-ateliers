"""Effort (/effort), jauge de contexte (/context) et coût cumulé (/cost)."""
import pytest

from app.claude import Conversation, contexte_resume


async def _rien(ev):
    pass


async def test_effort_valide_passe_dans_les_options():
    c = Conversation(_rien, cwd="/tmp")
    await c.regler(effort="max")
    assert c._options().effort == "max" and c._reconnecter is False, "pas encore lancé : rien à relancer"
    await c.regler(effort="default")
    assert c._options().effort is None


async def test_effort_inconnu_refuse():
    c = Conversation(_rien, cwd="/tmp")
    with pytest.raises(ValueError):
        await c.regler(effort="enorme")


async def test_effort_change_en_cours_relance_au_message_suivant():
    c = Conversation(_rien, cwd="/tmp")
    c._client = object()  # Claude Code déjà lancé
    await c.regler(effort="low")
    assert c._reconnecter is True
    c._client = None


async def test_cout_cumule_entre_connexions():
    c = Conversation(_rien, cwd="/tmp")
    c._cout_connexion = 0.30
    await c._fermer_client()  # relance (changement d'effort) : le total de Claude Code repart de zéro
    c._cout_connexion = 0.05
    assert c.cout == 0.35


def test_contexte_resume():
    r = contexte_resume({"totalTokens": 50000, "maxTokens": 200000, "percentage": 25.04, "categories": [
        {"name": "Messages", "tokens": 30000, "color": "x"}, {"name": "Outils", "tokens": 20000, "color": "y"},
        {"name": "Différés", "tokens": 9999, "color": "z", "isDeferred": True}, {"name": "Vide", "tokens": 0, "color": "w"}]})
    assert r == {"pourcentage": 25.0, "total": 50000, "max": 200000,
                 "categories": [{"nom": "Messages", "jetons": 30000}, {"nom": "Outils", "jetons": 20000}]}


def test_contexte_illisible_leve():
    with pytest.raises(Exception):
        contexte_resume({})
