"""Historique des conversations Claude Code (les mêmes que `claude --resume`)."""
from pathlib import Path
from typing import Callable, Optional

from .libelles import libelle
from .claude import ENTETE_DOSSIERS
from .pieces import separer

_BRUIT = ("<command-", "<local-command", "<system-reminder", "Caveat:", "<task-notification")


def _blocs(message: dict) -> list:
    contenu = (message or {}).get("content")
    if isinstance(contenu, str):
        return [{"type": "text", "text": contenu}]
    return contenu if isinstance(contenu, list) else []


def _texte_utile(t: str) -> str:
    t = (t or "").strip()
    return "" if not t or t.startswith(_BRUIT) else t


def convertir(messages: list) -> list:
    """Messages bruts (dict avec 'type' et 'message') → éléments d'affichage.

    {"role": "moi", "texte", "images"} ou {"role": "claude", "texte", "etapes": [{"type", "texte"}]}.
    Dans un tour de Claude, les textes intermédiaires deviennent des étapes « pense »,
    le dernier texte est la réponse.
    """
    sortie, tour = [], None

    def fermer():
        nonlocal tour
        if tour is not None:
            textes = tour.pop("_textes")
            tour["texte"] = textes[-1] if textes else ""
            for i in range(len(tour["etapes"]) - 1, -1, -1):  # la réponse finale n'est pas une étape
                if tour["etapes"][i] == {"type": "pense", "texte": tour["texte"]}:
                    del tour["etapes"][i]
                    break
            if tour["texte"] or tour["etapes"]:
                sortie.append(tour)
            tour = None

    for m in messages:
        blocs = _blocs(m.get("message"))
        if m.get("type") == "user":
            textes = [_texte_utile(b.get("text", "")) for b in blocs if b.get("type") == "text"]
            textes = [t for t in textes if t]
            images = sum(1 for b in blocs if b.get("type") == "image")
            if not textes and not images:
                continue  # résultat d'outil ou message système : pas un message de l'utilisateur
            fermer()
            texte, joints = separer("\n\n".join(textes).split(ENTETE_DOSSIERS)[0])
            sortie.append({"role": "moi", "texte": texte, "images": images, "pieces": joints})
        elif m.get("type") == "assistant":
            if tour is None:
                tour = {"role": "claude", "etapes": [], "_textes": []}
            for b in blocs:
                if b.get("type") == "text" and b.get("text", "").strip():
                    tour["etapes"].append({"type": "pense", "texte": b["text"].strip()})
                    tour["_textes"].append(b["text"].strip())
                elif b.get("type") == "tool_use":
                    tour["etapes"].append({"type": "action", "texte": libelle(b.get("name", ""), b.get("input") or {})})
    fermer()
    return sortie


def _exclue(cwd: Optional[str], exclus: list) -> bool:
    if not cwd:
        return False
    c = str(cwd).rstrip("/")
    return any(c == str(e).rstrip("/") or c.startswith(str(e).rstrip("/") + "/") for e in exclus)


def _projet(cwd: str, projets: list) -> str:
    """Nom du projet dont le dossier contient cwd (le plus précis gagne)."""
    meilleur = ""
    lon = -1
    for p in projets or []:
        d = str(p.get("dossier") or "")
        if d and (cwd == d or cwd.startswith(d.rstrip("/") + "/")) and len(d) > lon:
            meilleur, lon = p["nom"], len(d)
    return meilleur


def conversations(lister: Callable, exclus: list, limite: int = 30, projets: Optional[list] = None) -> list:
    """`lister` = claude_agent_sdk.list_sessions (injecté pour les tests)."""
    sortie = []
    for s in lister(limit=limite * 3):
        if _exclue(s.cwd, exclus):
            continue
        c = {"id": s.session_id, "titre": s.custom_title or s.summary or s.first_prompt or "Sans titre",
             "maj": s.last_modified, "cwd": s.cwd or ""}
        if projets is not None:  # informations en plus pour la page Historique
            c.update({"projet": _projet(s.cwd or "", projets), "branche": getattr(s, "git_branch", None) or "",
                      "premier": (getattr(s, "first_prompt", None) or "")[:200], "cree": getattr(s, "created_at", None),
                      "taille": getattr(s, "file_size", None)})
        sortie.append(c)
        if len(sortie) >= limite:
            break
    return sortie


def chercher(fichiers: list, mot: str, limite_octets: int = 30_000_000) -> tuple:
    """(identifiants trouvés, recherche complète ?) : conversations dont le fichier contient `mot` (sans casse).

    fichiers = [(id, Path)]. ponytail: recherche brute dans le .jsonl (inclut les sorties d'outils).
    Plafond : quelques centaines de conversations, lu à chaque recherche. Upgrade : index SQLite FTS mis à jour en tâche de fond.
    """
    mot = mot.lower().strip()
    trouves, lus, complete = set(), 0, True
    if not mot:
        return trouves, complete
    for id_, f in fichiers:
        try:
            taille = f.stat().st_size
            if lus + taille > limite_octets:
                complete = False  # trop gros pour le budget : on passe, les suivants peuvent encore être lus
                continue
            lus += taille
            if mot in f.read_text(encoding="utf-8", errors="replace").lower():
                trouves.add(id_)
        except OSError:
            complete = False  # fichier introuvable ou illisible
            continue
    return trouves, complete


def en_markdown(titre: str, cwd: str, elements: list) -> str:
    """Conversation → Markdown lisible (comme /export dans le terminal) : messages, étapes de Claude, réponses."""
    lignes = [f"# {titre or 'Conversation'}", "", f"Dossier : `{cwd or '~'}`", ""]
    for e in elements:
        if e["role"] == "moi":
            lignes += ["## Moi", "", e["texte"] or "", *([f"_({e['images']} image(s) jointe(s))_"] if e.get("images") else []), ""]
        else:
            lignes += ["## Claude", ""]
            actions = [x["texte"] for x in e.get("etapes", []) if x["type"] == "action"]
            if actions:
                lignes += ["<details><summary>" + f"{len(actions)} étape(s)" + "</summary>", "", *[f"- {a}" for a in actions], "", "</details>", ""]
            lignes += [e.get("texte") or "", ""]
    return "\n".join(lignes).rstrip() + "\n"


def messages(lire: Callable, session_id: str) -> list:
    """`lire` = claude_agent_sdk.get_session_messages (injecté pour les tests)."""
    bruts = [{"type": m.type, "message": m.message} for m in lire(session_id)]
    return convertir(bruts)
