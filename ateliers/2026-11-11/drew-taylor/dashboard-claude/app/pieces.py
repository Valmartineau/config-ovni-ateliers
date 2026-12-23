"""Pièces jointes autres que les images : rangées sur le Mac, Claude les lit par leur chemin.

Les images restent envoyées directement à Claude (app/securite.py). Ici : tout autre fichier, 30 Mo au plus,
copié sous ~/.dashboard-claude/pieces-jointes/<AAAA-MM-JJ>/<8 hex>-<nom nettoyé>. Le fichier d'origine n'est pas touché.
"""
import re
import uuid
from datetime import date
from pathlib import Path
from typing import Optional

TAILLE_MAX = 30 * 1024 * 1024
ID = re.compile(r"^\d{4}-\d{2}-\d{2}/[0-9a-f]{8}-[^/\\]{1,120}$")


def nom_propre(nom: str) -> str:
    """Nom lisible sans danger : jamais de dossier, de caractère de contrôle ni de nom caché."""
    nom = Path(str(nom or "").replace("\\", "/")).name
    nom = re.sub(r"[\x00-\x1f/:]", "", nom).strip().lstrip(".")
    nom = re.sub(r"\s+", " ", nom)
    if len(nom) > 100:
        base, point, ext = nom.rpartition(".")
        nom = (base[:90] + "." + ext[:9]) if point and len(ext) <= 9 else nom[:100]
    return nom or "fichier"


def ranger(dossier: Path, nom: str, donnees: bytes, jour: Optional[date] = None) -> dict:
    if not donnees:
        raise ValueError("Fichier vide.")
    if len(donnees) > TAILLE_MAX:
        raise ValueError("Fichier trop gros (30 Mo maximum).")
    propre = nom_propre(nom)
    id_ = f"{(jour or date.today()).isoformat()}/{uuid.uuid4().hex[:8]}-{propre}"
    cible = dossier / id_
    cible.parent.mkdir(parents=True, exist_ok=True)
    with open(cible, "xb") as f:  # « x » : jamais écraser
        f.write(donnees)
    return {"id": id_, "nom": propre, "taille": len(donnees)}


def chemin(dossier: Path, id_: str) -> Optional[Path]:
    """Chemin d'une pièce jointe connue, ou None (identifiant inventé, fichier absent)."""
    if not isinstance(id_, str) or not ID.match(id_) or ".." in id_:
        return None
    p = dossier / id_
    return p if p.is_file() and dossier.resolve() in p.resolve().parents else None


ENTETE = "\n\n[Fichiers joints — lis-les avec tes outils :]\n"


def separer(texte: str) -> tuple:
    """Message enregistré → (texte tapé, noms des fichiers joints), pour l'historique."""
    avant, sep, liste = (texte or "").partition(ENTETE)
    if not sep:
        return texte, []
    noms = [Path(l[2:].strip()).name.split("-", 1)[-1] for l in liste.splitlines() if l.startswith("- ")]
    return avant, noms


def texte_pour_claude(chemins: list) -> str:
    """Ajouté au message : où lire les fichiers joints."""
    if not chemins:
        return ""
    return ENTETE + "\n".join(f"- {c}" for c in chemins)
