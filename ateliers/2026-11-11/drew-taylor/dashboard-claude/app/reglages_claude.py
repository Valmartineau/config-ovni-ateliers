"""Réglages de Claude Code en lecture seule (équivalents de /status, /permissions, /hooks dans le terminal).

Lit settings.json (tous tes dossiers) et settings.local.json du dossier de config de Claude Code.
Rien n'est modifié ici : pour changer une règle, on passe par une conversation (/update-config), qui demande ton accord.
Les valeurs des variables d'environnement (`env`) ne sont JAMAIS renvoyées : elles peuvent contenir des secrets.
"""
import json
import shutil
import subprocess
from pathlib import Path

FICHIERS = (("settings.json", "Tous tes dossiers"), ("settings.local.json", "Ce Mac seulement"))
MODES = {"default": "Demander", "acceptEdits": "Modifs auto", "plan": "Plan", "auto": "Auto", "bypassPermissions": "Sans demander (risqué)",
         "dontAsk": "Ne pas demander"}


def _lire(f: Path) -> dict:
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _texte(x, n=300) -> str:
    return str(x)[:n]


def version() -> str:
    exe = shutil.which("claude")
    if not exe:
        return ""
    try:
        r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip()[:80] if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def resumer(dossier_claude: Path) -> dict:
    sources = []
    for nom, portee in FICHIERS:
        d = _lire(dossier_claude / nom)
        if not d:
            continue
        perms = d.get("permissions") if isinstance(d.get("permissions"), dict) else {}
        regles = {g: [_texte(r) for r in perms.get(g) or [] if isinstance(r, str)][:300] for g in ("allow", "ask", "deny")}
        hooks = []
        for evenement, groupes in (d.get("hooks") or {}).items() if isinstance(d.get("hooks"), dict) else []:
            for g in groupes if isinstance(groupes, list) else []:
                if not isinstance(g, dict):
                    continue
                for h in g.get("hooks") or []:
                    if isinstance(h, dict):
                        hooks.append({"evenement": _texte(evenement, 60), "filtre": _texte(g.get("matcher") or "", 120),
                                      "commande": _texte(h.get("command") or h.get("type") or "")})
        sources.append({
            "fichier": nom, "portee": portee, "regles": regles, "hooks": hooks[:100],
            "mode": MODES.get(str(perms.get("defaultMode") or ""), _texte(perms.get("defaultMode") or "", 40)),
            "dossiers_en_plus": [_texte(x) for x in perms.get("additionalDirectories") or [] if isinstance(x, str)][:50],
            "modele": _texte(d.get("model") or "", 60), "style": _texte(d.get("outputStyle") or "", 60),
            "plugins_actifs": sorted(k for k, v in (d.get("enabledPlugins") or {}).items() if v is True)[:100]
            if isinstance(d.get("enabledPlugins"), dict) else [],
            "variables": sorted(str(k)[:60] for k in (d.get("env") or {}))[:50] if isinstance(d.get("env"), dict) else [],
        })
    return {"sources": sources}
