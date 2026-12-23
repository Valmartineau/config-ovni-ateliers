"""Questions à choix de Claude (AskUserQuestion) : carte de réponses, réponses renvoyées dans `answers`."""
import asyncio

from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny

from app.claude import Conversation, questions_propres, reponses_valides

Q = {"questions": [
    {"question": "Quelle couleur ?", "header": "Couleur", "multiSelect": False,
     "options": [{"label": "Rouge", "description": "chaud"}, {"label": "Bleu", "description": "froid"}]},
    {"question": "Quelles options ?", "header": "Options", "multiSelect": True,
     "options": [{"label": "A", "description": ""}, {"label": "B", "description": ""}]}]}


def test_questions_nettoyees():
    q = questions_propres(Q["questions"] + [{"pas": "une question"}, "texte"])
    assert len(q) == 2 and q[1]["multiSelect"] is True and q[0]["options"][1]["label"] == "Bleu"


def test_reponses_completes_et_multiples():
    q = questions_propres(Q["questions"])
    assert reponses_valides(q, {"Quelle couleur ?": "Rouge", "Quelles options ?": ["A", "B"]}) == \
        {"Quelle couleur ?": "Rouge", "Quelles options ?": "A, B"}


def test_reponse_manquante_refusee():
    q = questions_propres(Q["questions"])
    assert reponses_valides(q, {"Quelle couleur ?": "Rouge"}) is None
    assert reponses_valides(q, {"Quelle couleur ?": "  ", "Quelles options ?": "A"}) is None


async def test_question_repondue_renvoie_answers():
    envoyes = []

    async def envoyer(ev):
        envoyes.append(ev)
    c = Conversation(envoyer, cwd="/tmp")
    tache = asyncio.create_task(c._autorisation("AskUserQuestion", Q, None))
    await asyncio.sleep(0.01)
    demande = [e for e in envoyes if e["type"] == "question"][0]
    assert not [e for e in envoyes if e["type"] == "accord"], "pas de carte Autoriser/Refuser pour une question"
    assert c.repondre_question(demande["id"], {"Quelle couleur ?": "Autre chose", "Quelles options ?": ["B"]})
    r = await tache
    assert isinstance(r, PermissionResultAllow)
    assert r.updated_input["answers"] == {"Quelle couleur ?": "Autre chose", "Quelles options ?": "B"}
    assert r.updated_input["questions"] == Q["questions"]


async def test_question_page_fermee_refusee():
    async def envoyer(ev):
        pass
    c = Conversation(envoyer, cwd="/tmp")
    tache = asyncio.create_task(c._autorisation("AskUserQuestion", Q, None))
    await asyncio.sleep(0.01)
    await c.fermer()
    assert isinstance(await tache, PermissionResultDeny)


async def test_question_en_attente_signalee_comme_question():
    async def envoyer(ev):
        pass
    c = Conversation(envoyer, cwd="/tmp")
    tache = asyncio.create_task(c._autorisation("AskUserQuestion", Q, None))
    await asyncio.sleep(0.01)
    assert len(c.questions) == 1 and set(c._accords) == c.questions
    await c.fermer()
    await tache
    assert not c.questions
