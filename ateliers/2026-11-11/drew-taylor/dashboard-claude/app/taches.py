"""Tâches simples de l'utilisateur dans un fichier Markdown lisible et modifiable à la main.

Format (`~/todo/taches.md`) :

    # Tâches
    ## Pro
    - [ ] Commander les plaques de liège !haute
    - [x] Choisir l'ambiance du dashboard
    ## Perso
    - [ ] Rappeler le menuisier !basse
    - [ ] Envoyer le devis @2026-11-20 !haute      (échéance facultative : @AAAA-MM-JJ)

Règles anti-perte : on relit toujours le fichier juste avant d'écrire, on ne touche
qu'à la ligne visée, toutes les autres lignes (même inconnues) sont conservées, et
l'écriture est atomique (fichier temporaire puis renommage).
"""
import hashlib
import os
import re
import tempfile
import threading
from pathlib import Path
from datetime import date
from typing import Optional

SECTIONS = ("Pro", "Perso")
PRIORITES = ("haute", "moyenne", "basse")
_LIGNE = re.compile(r"^(\s*)- \[( |x|X)\] (.*?)\s*$")
_PRIO = re.compile(r"\s+!(haute|basse)$")
_ECHEANCE = re.compile(r"\s+@(\d{4}-\d{2}-\d{2})$")
_TITRE_ICE = re.compile(r"^###\s+\[ICE\s+(\d+)\]\s+(.+?)(?:\s+—\s+ajouté.*)?$")
_verrou = threading.Lock()


class TacheIntrouvable(Exception):
    """La tâche a été modifiée ou supprimée ailleurs depuis le dernier affichage."""


def _id(section: str, texte_brut: str, rang: int) -> str:
    return hashlib.sha1(f"{section}\n{texte_brut}\n{rang}".encode()).hexdigest()[:12]


def _analyser(lignes: list) -> list:
    """Renvoie la liste des tâches avec leur numéro de ligne."""
    taches, section, vus = [], None, {}
    for i, ligne in enumerate(lignes):
        if ligne.startswith("## "):
            section = ligne[3:].strip()
            continue
        m = _LIGNE.match(ligne)
        if not m or section is None:
            continue
        brut = m.group(3)
        p = _PRIO.search(brut)
        priorite = p.group(1) if p else "moyenne"
        reste = _PRIO.sub("", brut)
        e = _ECHEANCE.search(reste)
        texte = _ECHEANCE.sub("", reste).strip()
        cle = (section, brut)
        vus[cle] = vus.get(cle, -1) + 1
        taches.append({"id": _id(section, brut, vus[cle]), "section": section, "texte": texte,
                       "fait": m.group(2).lower() == "x", "priorite": priorite, "echeance": e.group(1) if e else "",
                       "_ligne": i})
    return taches


def _lire_lignes(chemin: Path) -> list:
    if not chemin.exists():
        return ["# Tâches", "", "## Pro", "", "## Perso", ""]
    return chemin.read_text(encoding="utf-8").splitlines()


def _ecrire(chemin: Path, lignes: list) -> None:
    chemin = chemin.resolve()  # un lien symbolique : on écrit dans le vrai fichier, on ne remplace pas le lien
    chemin.parent.mkdir(parents=True, exist_ok=True)
    mode = chemin.stat().st_mode & 0o777 if chemin.exists() else None
    fd, tmp = tempfile.mkstemp(dir=str(chemin.parent), prefix=".taches-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(lignes).rstrip("\n") + "\n")
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(tmp, mode)  # mêmes droits qu'avant
        os.replace(tmp, chemin)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _publique(t: dict) -> dict:
    return {k: v for k, v in t.items() if not k.startswith("_")}


def lire(chemin: Path, todo_ice: Optional[Path] = None) -> dict:
    taches = [_publique(t) for t in _analyser(_lire_lignes(chemin))]
    ice = []
    if todo_ice and todo_ice.exists():
        for ligne in todo_ice.read_text(encoding="utf-8").splitlines():
            m = _TITRE_ICE.match(ligne.strip())
            if m:
                ice.append({"score": int(m.group(1)), "titre": m.group(2).strip()})
    return {"taches": taches, "ice": ice}


def _brut(texte: str, section: str, priorite: str, echeance: str = "") -> str:
    """Valide et compose le texte d'une ligne de tâche (sans la case)."""
    texte = " ".join(str(texte).split())
    if not texte:
        raise ValueError("La tâche est vide.")
    if len(texte) > 300:
        raise ValueError("La tâche dépasse 300 caractères.")
    if section not in SECTIONS:
        raise ValueError(f"Section inconnue : {section}")
    if priorite not in PRIORITES:
        raise ValueError(f"Priorité inconnue : {priorite}")
    if echeance:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(echeance)):
            raise ValueError("Échéance invalide (format AAAA-MM-JJ).")
        try:
            date.fromisoformat(echeance)
        except ValueError:
            raise ValueError("Échéance invalide (format AAAA-MM-JJ).")
    suite = (f" @{echeance}" if echeance else "") + ("" if priorite == "moyenne" else f" !{priorite}")
    if _relire(texte + suite) != (texte, priorite, echeance or ""):
        texte += " ."  # le texte finit par un mot qui ressemble à une échéance ou une priorité : on le protège
    return texte + suite


def _relire(brut: str) -> tuple:
    """(texte, priorité, échéance) tels que _analyser les lirait."""
    p = _PRIO.search(brut)
    reste = _PRIO.sub("", brut)
    e = _ECHEANCE.search(reste)
    return _ECHEANCE.sub("", reste).strip(), p.group(1) if p else "moyenne", e.group(1) if e else ""


def _inserer(lignes: list, section: str, ligne: str) -> int:
    """Ajoute `ligne` après la dernière tâche de la section (créée si besoin) ; renvoie sa position."""
    # même reconnaissance du titre qu'à la lecture (_analyser) : « ## Pro  » avec espaces finaux compte
    debut = next((i for i, l in enumerate(lignes) if l.startswith("## ") and l[3:].strip() == section), None)
    if debut is None:
        if lignes and lignes[-1].strip():
            lignes.append("")
        lignes += [f"## {section}", ""]
        debut = len(lignes) - 2
    pos = debut + 1
    for i in range(debut + 1, len(lignes)):
        if lignes[i].startswith("## "):
            break
        if _LIGNE.match(lignes[i]):
            pos = i + 1
    lignes.insert(pos, ligne)
    return pos


def ajouter(chemin: Path, texte: str, section: str = "Perso", priorite: str = "moyenne", echeance: str = "") -> dict:
    brut = _brut(texte, section, priorite, echeance)
    with _verrou:
        lignes = _lire_lignes(chemin)
        pos = _inserer(lignes, section, f"- [ ] {brut}")
        _ecrire(chemin, lignes)
        ajoutee = [t for t in _analyser(lignes) if t["_ligne"] == pos][0]
    return _publique(ajoutee)


def modifier(chemin: Path, id_: str, texte: Optional[str] = None, section: Optional[str] = None,
             priorite: Optional[str] = None, echeance: Optional[str] = None) -> dict:
    """Change le texte, la section, la priorité ou l'échéance d'une tâche (None = inchangé)."""
    with _verrou:
        lignes = _lire_lignes(chemin)
        t = _trouver(lignes, id_)
        i = t["_ligne"]
        m = _LIGNE.match(lignes[i])
        nouvelle_section = t["section"] if section is None else section
        brut = _brut(t["texte"] if texte is None else texte, nouvelle_section,
                     t["priorite"] if priorite is None else priorite, t["echeance"] if echeance is None else echeance)
        ligne = f"{m.group(1)}- [{m.group(2)}] {brut}"
        if nouvelle_section == t["section"]:
            lignes[i] = ligne
            pos = i
        else:
            del lignes[i]
            pos = _inserer(lignes, nouvelle_section, ligne.lstrip())
        _ecrire(chemin, lignes)
        return _publique([x for x in _analyser(lignes) if x["_ligne"] == pos][0])


def _trouver(lignes: list, id_: str) -> dict:
    for t in _analyser(lignes):
        if t["id"] == id_:
            return t
    raise TacheIntrouvable(id_)


def basculer(chemin: Path, id_: str) -> dict:
    with _verrou:
        lignes = _lire_lignes(chemin)
        t = _trouver(lignes, id_)
        i = t["_ligne"]
        lignes[i] = re.sub(r"- \[( |x|X)\]", "- [ ]" if t["fait"] else "- [x]", lignes[i], count=1)
        _ecrire(chemin, lignes)
        return _publique(_analyser(lignes)[[x["_ligne"] for x in _analyser(lignes)].index(i)])


def supprimer(chemin: Path, id_: str) -> None:
    with _verrou:
        lignes = _lire_lignes(chemin)
        t = _trouver(lignes, id_)
        del lignes[t["_ligne"]]
        _ecrire(chemin, lignes)
