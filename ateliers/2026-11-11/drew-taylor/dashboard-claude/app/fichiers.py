"""Suggestions « @fichier » (comme dans le terminal) : fichiers du dossier de travail de la conversation.

Le dossier vient toujours du serveur (dossier de la conversation), jamais de la page ; on ne renvoie que des
chemins relatifs à ce dossier. Dépôt git : `git ls-files` (respecte .gitignore). Sinon : parcours borné.
"""
import os
import subprocess
from pathlib import Path

IGNORES = {"node_modules", ".venv", "venv", "__pycache__", "Library", "Applications", ".git", "dist", "build"}
# ponytail: parcours plafonné (profondeur 4, 5000 fichiers) pour rester instantané dans le dossier personnel.
# Plafond : un fichier plus profond n'est pas proposé (on peut toujours taper son chemin). Upgrade : index en tâche de fond.
PROFONDEUR, PLAFOND = 4, 5000


def lister(dossier: str) -> list:
    racine = Path(dossier)
    try:
        r = subprocess.run(["git", "-C", str(racine), "ls-files", "--cached", "--others", "--exclude-standard"],
                           capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.splitlines()[:PLAFOND * 4]
    except (OSError, subprocess.SubprocessError):
        pass
    sortie = []
    for haut, dossiers, fichiers in os.walk(racine):
        rel = Path(haut).relative_to(racine)
        if len(rel.parts) >= PROFONDEUR:
            dossiers[:] = []
        dossiers[:] = sorted(d for d in dossiers if not d.startswith(".") and d not in IGNORES)
        for f in sorted(fichiers):
            if not f.startswith("."):
                sortie.append(str(rel / f) if rel.parts else f)
                if len(sortie) >= PLAFOND:
                    return sortie
    return sortie


def chercher(chemins: list, motif: str, limite: int = 15) -> list:
    """Chemins contenant le motif (sans casse) ; ceux dont le NOM commence par le motif d'abord, puis les plus courts."""
    m = motif.lower().strip()
    trouves = [c for c in chemins if m in c.lower()] if m else list(chemins)
    trouves.sort(key=lambda c: (not os.path.basename(c).lower().startswith(m), len(c), c))
    return trouves[:limite]
