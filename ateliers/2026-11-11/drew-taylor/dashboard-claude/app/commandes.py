"""Commandes « / » proposées dans les conversations : skills de l'utilisateur, skills des plugins, commandes utiles.

La liste des noms vient de Claude Code lui-même (message d'initialisation d'une conversation),
les descriptions sont lues dans les fichiers SKILL.md. Avant la première conversation, on se
contente des skills trouvés sur le disque.
"""
import re
from pathlib import Path
from typing import Optional

# Commandes de Claude Code qui marchent dans le dashboard (envoyées comme un message), en français.
INTEGREES = {
    "compact": "Résumer la conversation pour libérer de la place",
    "context": "Voir ce qui occupe la mémoire de la conversation",
    "init": "Créer un CLAUDE.md qui décrit le dossier de travail",
    "review": "Relire une demande de fusion (pull request)",
    "security-review": "Passer les changements en cours au crible de la sécurité",
    "code-review": "Relire le code modifié",
    "simplify": "Simplifier le code modifié",
    "usage": "Voir la consommation de ton forfait",
    "debug": "Chercher la cause d'un bug pas à pas",
    "verify": "Vérifier qu'un changement marche vraiment",
    "dataviz": "Créer un graphique ou un tableau de bord",
    "claude-api": "Aide sur l'API Claude et ses modèles",
    "run": "Lancer l'application du projet pour voir un changement",
    "update-config": "Modifier les réglages de Claude Code (settings.json)",
    "design": "Travail de design d'interface",
    "design-sync": "Synchroniser un design",
    "send-to-project": "Envoyer une tâche à une autre session",
    "insights": "Analyse de tes sessions Claude Code",
    "recap": "Résumé de la session",
    "goal": "Fixer un objectif à la session",
}
# Commandes du terminal interactif : elles ne marchent pas envoyées comme un message.
# Celles qui ont un équivalent dans le dashboard y mènent (« action ») ; les autres sont montrées grisées.
# ponytail: liste écrite à la main. Plafond : une nouvelle commande de terminal apparaît comme commande normale
# jusqu'à ce qu'on l'ajoute ici. Upgrade : se fier à `terminal_slash_commands` si Claude Code la complète un jour.
TERMINAL = {
    "clear": ("Repartir d'une conversation vierge", "#/nouvelle"),
    "resume": ("Reprendre une conversation précédente", "#/historique"),
    "model": ("Changer de modèle", "modele"),
    "mcp": ("Voir et gérer les connecteurs (MCP)", "#/connecteurs"),
    "plugin": ("Voir et gérer les plugins", "#/connecteurs"),
    "reload-plugins": ("Recharger les plugins", "#/connecteurs"),
    "memory": ("Voir ce que Claude retient", "#/memoire"),
    "agents": ("Voir les travaux en arrière-plan", "#/travaux"),
    "list-agents": ("Voir les travaux en arrière-plan", "#/travaux"),
    "help": ("Antisèche des gestes et commandes", "#/antiseche"),
    "config": ("Réglages", "#/reglages"),
    "color": ("Couleurs de l'interface", "#/reglages"),
    "doctor": ("Diagnostiquer l'installation de Claude Code", None),
    "permissions": ("Voir les autorisations (lecture seule)", "#/claude-code"),
    "hooks": ("Voir les automatismes (hooks)", "#/claude-code"),
    "status": ("Version et réglages de Claude Code", "#/claude-code"),
    "cost": ("Coût de la session", "cout"),
    "login": ("Se connecter à son compte", None),
    "logout": ("Se déconnecter", None),
    "export": ("Exporter la conversation en Markdown", "exporter"),
    "add-dir": ("Autoriser un dossier en plus pour cette conversation", "dossiers"),
    "rename": ("Renommer la conversation", "renommer"),
    "fast": ("Mode rapide", None),
    "effort": ("Niveau d'effort de réflexion", "effort"),
    "output-style": ("Style des réponses", None),
    "focus": ("Mode concentration", None),
    "statusline": ("Régler la ligne d'état du terminal", None),
    "terminal-setup": ("Régler les raccourcis du terminal", None),
    "theme": ("Thème du terminal", None),
    "vim": ("Mode vim", None),
    "ide": ("Relier un éditeur de code", None),
    "feedback": ("Envoyer un retour à Anthropic", None),
    "release-notes": ("Nouveautés de Claude Code", None),
    "autocompact": ("Résumé automatique", None),
    "auto-mode-setup": ("Régler le mode Auto", None),
    "reload-skills": ("Recharger les skills", None),
    "import": ("Importer", None),
    "heapdump": ("Diagnostic mémoire", None),
    "advisor": ("Conseiller", None),
    "ultrareview": ("Relecture approfondie dans le cloud", None),
    "usage-credits": ("Crédits d'utilisation", None),
    "extra-usage": ("Utilisation supplémentaire", None),
    "design-consent": ("Consentement design", None),
    "design-revoke": ("Retirer le consentement design", None),
    "team-onboarding": ("Accueil d'équipe", None),
    "loop": ("Répéter une tâche à intervalle", None),
    "schedule": ("Planifier un agent dans le cloud", None),
    "batch": ("Lancer un lot de tâches", None),
    "skill-doctor": ("Diagnostiquer un skill", None),
    "fewer-permission-prompts": ("Réduire les demandes d'autorisation", None),
    "plugin-authoring": ("Créer un mod de Claude Code", None),
    "run-skill-generator": ("Générer un skill", None),
    "workflow-launch-exec": ("Lancer un workflow", None),
    "bye": ("Fermer la session", None),
    "fermer-sessions": ("Fermer les sessions ouvertes", None),
    "exit": ("Quitter Claude Code", None),
}
_NOM = re.compile(r"^[a-zA-Z0-9_:.-]{1,80}$")


def _frontmatter(chemin: Path) -> dict:
    try:
        texte = chemin.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    if not texte.startswith("---"):
        return {}
    fin = texte.find("\n---", 3)
    meta = {}
    for l in texte[3:fin if fin > 0 else len(texte)].splitlines():
        cle, sep, val = l.partition(":")
        if sep and cle.strip() in ("name", "description"):
            meta[cle.strip()] = val.strip().strip('"').strip("'")
    return meta


def _resume(description: str) -> str:
    d = re.sub(r"^Use (quand|when)\s+", "", description.strip(), flags=re.I)
    d = d.split(" — ")[0].split(". ")[0]
    return (d[:1].upper() + d[1:])[:140] if d else ""


def descriptions(dossier_claude: Path, plugins: Optional[list] = None) -> dict:
    sortie = {}
    for f in sorted((dossier_claude / "skills").glob("*/SKILL.md")):
        meta = _frontmatter(f)
        sortie[meta.get("name") or f.parent.name] = _resume(meta.get("description", ""))
    for f in sorted((dossier_claude / "commands").glob("*.md")):
        sortie[f.stem] = _resume(_frontmatter(f).get("description", ""))
    for p in plugins or []:
        racine = Path(str(p.get("path", "")))
        nom_plugin = str(p.get("name", ""))
        if not nom_plugin or not racine.is_dir():
            continue
        for f in sorted(racine.glob("skills/*/SKILL.md")):
            meta = _frontmatter(f)
            sortie[f"{nom_plugin}:{meta.get('name') or f.parent.name}"] = _resume(meta.get("description", ""))
    return sortie


def liste(noms: Optional[list], terminal: Optional[list], descr: dict, descr_claude: Optional[dict] = None) -> list:
    """Toutes les commandes : skills de l'utilisateur, skills des plugins, commandes de Claude Code,
    puis commandes du terminal (avec leur équivalent dans le dashboard quand il existe).

    descr : descriptions lues sur le disque (SKILL.md) ; descr_claude : celles fournies par Claude Code.
    """
    descr_claude = descr_claude or {}
    term = set(TERMINAL) | {n for n in (terminal or []) if isinstance(n, str)}
    candidats = (list(noms) if noms else list(descr) + list(INTEGREES)) + list(TERMINAL)
    vus, sortie = set(), []
    for n in candidats:
        if not isinstance(n, str) or not _NOM.match(n) or n in vus or n.startswith("__"):
            continue
        vus.add(n)
        if n in term:
            texte, action = TERMINAL.get(n, (descr_claude.get(n) or "Commande du terminal", None))
            sortie.append({"nom": n, "description": texte, "genre": "terminal", "action": action})
        elif n in descr:
            sortie.append({"nom": n, "description": descr[n], "genre": "skill"})
        else:
            sortie.append({"nom": n, "description": INTEGREES.get(n) or descr_claude.get(n) or "Commande de Claude Code",
                           "genre": "commande"})
    ordre = {"skill": 0, "commande": 1, "terminal": 2}
    # dans le terminal : celles qui mènent quelque part avant les grisées
    sortie.sort(key=lambda c: (ordre[c["genre"]], c.get("action") is None if c["genre"] == "terminal" else False,
                               ":" in c["nom"], c["nom"]))
    return sortie
