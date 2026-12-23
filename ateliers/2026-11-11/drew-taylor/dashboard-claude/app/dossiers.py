"""Dossiers que Claude peut lire et modifier en plus de son dossier de travail (équivalent de /add-dir).

Frontière de confiance : un chemin venu de la page n'est accepté que s'il est un dossier existant DANS le dossier
personnel, sans partie cachée (.ssh, .claude…) et hors de ~/Library (trousseau, réglages).
Exception : les dossiers synchronisés avec le cloud (Google Drive, iCloud, OneDrive, Dropbox), rangés dans ~/Library,
sont acceptés APRÈS confirmation explicite de l'utilisateur (ils peuvent contenir des données client).
Propre au dashboard : la config de Claude Code n'est jamais modifiée.
"""
import os
from pathlib import Path
from typing import Optional


class DossierRefuse(ValueError):
    """Message lisible par l'utilisateur."""


class ConfirmationCloud(DossierRefuse):
    """Dossier synchronisé avec le cloud : accepté seulement si l'utilisateur confirme."""


MESSAGE_CLOUD = ("Ce dossier est synchronisé avec le cloud (Google Drive, iCloud…) et peut contenir des données client. "
                 "Donner à Claude l'accès en lecture et en écriture ?")


def est_cloud(parties: tuple) -> bool:
    """Parties du chemin relatives au dossier personnel → dossier cloud (ou l'un de ses sous-dossiers) ?"""
    return (parties[:2] == ("Library", "CloudStorage") and len(parties) >= 3) or \
        (parties[:3] == ("Library", "Mobile Documents", "com~apple~CloudDocs"))


def valider(chemin: str, maison: Path, cloud_ok: bool = False) -> str:
    """Chemin absolu réel du dossier, ou DossierRefuse. « ~ » accepté en tête.
    Dossier cloud sans cloud_ok → ConfirmationCloud (à redemander avec la confirmation de l'utilisateur)."""
    if not isinstance(chemin, str) or not chemin.strip() or len(chemin) > 1000 or "\x00" in chemin:
        raise DossierRefuse("Chemin invalide.")
    maison = Path(os.path.realpath(maison))
    brut = chemin.strip()
    brut = str(maison) + brut[1:] if brut == "~" or brut.startswith("~/") else brut
    if not os.path.isabs(brut):
        raise DossierRefuse("Chemin invalide.")
    reel = Path(os.path.realpath(brut))  # suit les liens : un lien vers ~/.ssh est refusé aussi
    if reel != maison and maison not in reel.parents:
        raise DossierRefuse("Seuls les dossiers de ton dossier personnel sont acceptés.")
    parties = reel.relative_to(maison).parts
    if any(p.startswith(".") for p in parties):
        raise DossierRefuse("Les dossiers cachés ne sont pas acceptés (ils contiennent souvent des réglages ou des secrets).")
    if parties[:1] == ("Library",) and not est_cloud(parties):
        raise DossierRefuse("Ce dossier de ~/Library n'est pas accepté (trousseau, réglages). Seuls les dossiers cloud le sont.")
    if not reel.is_dir():
        raise DossierRefuse("Ce dossier n'existe pas.")
    if est_cloud(parties) and not cloud_ok:
        raise ConfirmationCloud(MESSAGE_CLOUD)
    return str(reel)


def nature(chemin: str, maison: Path) -> str:
    """« cloud » pour un dossier synchronisé, sinon « local » (affichage ☁)."""
    m = Path(os.path.realpath(maison))
    try:
        return "cloud" if est_cloud(Path(chemin).relative_to(m).parts) else "local"
    except ValueError:
        return "local"


def racines_cloud(maison: Path) -> list:
    """Dossiers cloud présents (Google Drive, OneDrive, Dropbox, iCloud) : raccourcis du navigateur de la page."""
    m = Path(os.path.realpath(maison))
    sortie = []
    stockage = m / "Library" / "CloudStorage"
    if stockage.is_dir():
        sortie += sorted(str(d) for d in stockage.iterdir() if d.is_dir() and not d.name.startswith("."))
    icloud = m / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    if icloud.is_dir():
        sortie.append(str(icloud))
    return sortie


def court(chemin: str, maison: Path) -> str:
    m = os.path.realpath(maison)
    return "~" + chemin[len(m):] if chemin == m or chemin.startswith(m + "/") else chemin


FOURNISSEURS = {"GoogleDrive": "Google Drive", "OneDrive": "OneDrive", "Dropbox": "Dropbox"}


def affiche(chemin: str, maison: Path) -> str:
    """Nom lisible : « Google Drive/Mon Drive/Client » plutôt que ~/Library/CloudStorage/GoogleDrive-<adresse mail>/…
    (l'adresse du compte n'est jamais affichée). Affichage seulement : le vrai chemin reste utilisé partout ailleurs."""
    m = Path(os.path.realpath(maison))
    try:
        parties = Path(chemin).relative_to(m).parts
    except ValueError:
        return chemin
    if parties[:2] == ("Library", "CloudStorage") and len(parties) >= 3:
        fournisseur = parties[2].split("-", 1)[0]
        return "/".join([FOURNISSEURS.get(fournisseur, fournisseur), *parties[3:]])
    if parties[:3] == ("Library", "Mobile Documents", "com~apple~CloudDocs"):
        return "/".join(["iCloud Drive", *parties[3:]])
    return court(chemin, maison)


def parcourir(chemin: Optional[str], maison: Path, limite: int = 500) -> dict:
    """Sous-dossiers visibles d'un dossier accepté (navigateur de la page). Rien d'autre que des noms."""
    ici = valider(chemin or "~", maison, cloud_ok=True)  # parcourir ≠ donner accès : seuls des noms de dossiers sont lus
    sous = []
    try:
        with os.scandir(ici) as it:
            for e in it:
                if e.name.startswith(".") or (ici == os.path.realpath(maison) and e.name == "Library"):
                    continue
                try:
                    if e.is_dir():
                        sous.append(e.name)
                except OSError:
                    continue
    except OSError as err:
        raise DossierRefuse("Ce dossier ne peut pas être lu.") from err
    m = os.path.realpath(maison)
    parent = None
    if ici != m:
        parent = court(str(Path(ici).parent), maison)
        if ici in racines_cloud(maison):
            parent = "~"  # on remonte d'un dossier cloud vers le dossier personnel, jamais dans ~/Library
    return {"chemin": court(ici, maison), "parent": parent, "dossiers": sorted(sous, key=str.lower)[:limite],
            "affiche": affiche(ici, maison),
            "cloud": [{"chemin": court(c, maison), "nom": affiche(c, maison)} for c in racines_cloud(maison)] if ici == m else []}


def existants(chemins: list) -> list:
    """Dossiers encore présents (un dossier supprimé ou débranché est ignoré, sans erreur)."""
    return [c for c in chemins if isinstance(c, str) and os.path.isdir(c)]
