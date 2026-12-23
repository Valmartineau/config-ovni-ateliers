"""État en direct des sessions Claude Code ouvertes (terminal, appli, dashboard, arrière-plan).

Source : ~/.claude/sessions/<pid>.json, écrit par Claude Code pour chaque session vivante
(`status` : busy · idle · waiting, et `waitingFor` quand il attend quelque chose).
Un fichier dont le processus n'existe plus est ignoré (session fermée sans nettoyage).
"""
import json
import os
from pathlib import Path
from typing import Callable

ORIGINES = {"cli": "Terminal", "sdk-py": "Appli / dashboard", "sdk-ts": "Appli", "claude-desktop": "Appli"}


def _vivant(pid) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # existe, mais appartient à un autre utilisateur
    return True


def statut(status: str, attend: str) -> tuple:
    """(code, libellé) affichés dans l'historique."""
    if status == "waiting":
        if "permission" in (attend or ""):
            return "accord", "Attend ton accord"
        return "attend", "Attend ta réponse"
    if status == "busy":
        return "travaille", "Claude travaille"
    return "ouverte", "Ouverte, au repos"


def etats(dossier: Path, vivant: Callable = _vivant) -> dict:
    """session_id → {statut, libelle, attend, origine, arriere_plan}."""
    sortie = {}
    if not dossier.is_dir():
        return sortie
    for f in dossier.glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or not isinstance(d.get("sessionId"), str) or not vivant(d.get("pid")):
            continue
        attend = str(d.get("waitingFor") or "")[:80]
        code, lib = statut(str(d.get("status") or ""), attend)
        precedent = sortie.get(d["sessionId"])
        if precedent and precedent["statut"] in ("accord", "attend", "travaille") and code == "ouverte":
            continue  # même session ouverte deux fois : on garde l'état le plus parlant
        sortie[d["sessionId"]] = {"statut": code, "libelle": lib, "attend": attend,
                                  "origine": ORIGINES.get(str(d.get("entrypoint")), "Autre"),
                                  "arriere_plan": d.get("kind") == "bg"}
    return sortie
