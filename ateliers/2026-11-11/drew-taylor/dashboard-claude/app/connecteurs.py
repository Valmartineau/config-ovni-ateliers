"""Connecteurs (serveurs MCP) et plugins de Claude Code : voir et gérer, sans terminal.

- MCP : état en direct demandé à Claude Code (SDK : get_mcp_status, toggle_mcp_server, reconnect_mcp_server).
  Activer / désactiver est enregistré par Claude Code lui-même, PAR DOSSIER de travail
  (`disabledMcpServers` dans ~/.claude.json) : vérifié le 2026-11-14 avec un second client.
- Plugins : commande officielle `claude plugin list|enable|disable --json` (Claude Code écrit ses propres réglages).
  Aucune installation ni suppression de plugin depuis le dashboard.
Aucun message n'est envoyé à Claude : ces appels ne consomment pas de quota.
"""
import asyncio
import json
import shutil
from pathlib import Path
from typing import Optional

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

DELAI = 60  # secondes : Claude Code doit brancher tous les connecteurs avant de répondre
ETATS = {"connected": "Connecté", "pending": "Connexion en cours", "failed": "En échec", "needs-auth": "Connexion à autoriser",
         "disabled": "Désactivé"}
PORTEES = {"claudeai": "Compte claude.ai", "user": "Tous tes dossiers", "project": "Projet (.mcp.json)", "local": "Ce dossier seulement",
           "managed": "Géré par l'organisation", "dynamic": "Ajouté par un plugin"}
PORTEES_PLUGIN = {"user": "Tous tes dossiers", "project": "Ce projet", "local": "Ce dossier", "session": "Mod chargé au lancement",
                  "synced": "Synchronisé depuis claude.ai"}
# ponytail: seuls les plugins « user » se règlent ici. Plafond : un plugin de portée projet/local reste en lecture.
# Upgrade : lancer `claude plugin` dans le dossier du projet choisi (cwd) et le vérifier en vrai avant de l'ouvrir.
MODIFIABLES = {"user"}


class ConnecteurErreur(Exception):
    """Message lisible par l'utilisateur."""


def _client(cwd: str) -> ClaudeSDKClient:
    return ClaudeSDKClient(options=ClaudeAgentOptions(
        cwd=cwd, cli_path=shutil.which("claude"), setting_sources=["user", "project", "local"],
        extra_args={"no-session-persistence": None}, env={"MCP_CONNECTION_NONBLOCKING": "false"}))


async def _avec_client(cwd: str, action):
    c = _client(cwd)
    try:
        await asyncio.wait_for(c.connect(), DELAI)
        return await asyncio.wait_for(action(c), DELAI)
    except asyncio.TimeoutError as e:
        raise ConnecteurErreur("Claude Code n'a pas répondu à temps.") from e
    finally:
        try:
            await c.disconnect()
        except Exception:
            pass


def mcp_public(m: dict) -> dict:
    statut = str(m.get("status") or "")
    portee = str(m.get("scope") or "")
    outils = [str(t.get("name")) for t in m.get("tools") or [] if isinstance(t, dict) and t.get("name")]
    return {"nom": str(m.get("name") or ""), "statut": statut, "libelle": ETATS.get(statut, statut or "Inconnu"),
            "portee": portee, "portee_libelle": PORTEES.get(portee, portee or "—"),
            "type": str((m.get("config") or {}).get("type") or m.get("transport") or ""),
            "outils": outils[:60], "nb_outils": len(outils), "erreur": str(m.get("error") or "")[:300]}


async def etat_mcp(cwd: str) -> list:
    async def lire(c):
        return (await c.get_mcp_status()).get("mcpServers") or []
    return sorted((mcp_public(m) for m in await _avec_client(cwd, lire)), key=lambda m: (m["statut"] == "disabled", m["nom"].lower()))


async def agir_mcp(cwd: str, nom: str, action: str) -> None:
    if action not in ("activer", "desactiver", "reconnecter"):
        raise ConnecteurErreur("Action inconnue.")

    async def faire(c):
        noms = {m.get("name") for m in (await c.get_mcp_status()).get("mcpServers") or []}
        if nom not in noms:  # jamais un nom inventé par la page
            raise ConnecteurErreur("Connecteur inconnu dans ce dossier.")
        if action == "reconnecter":
            await c.reconnect_mcp_server(nom)
        else:
            await c.toggle_mcp_server(nom, action == "activer")
    try:
        await _avec_client(cwd, faire)
    except ConnecteurErreur:
        raise
    except Exception as e:
        raise ConnecteurErreur(f"Claude Code a refusé : {e}"[:300]) from e


async def _claude_plugin(*args: str) -> str:
    claude = shutil.which("claude")
    if not claude:
        raise ConnecteurErreur("Claude Code est introuvable sur ce Mac.")
    p = await asyncio.create_subprocess_exec(claude, "plugin", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                             cwd=str(Path.home()))  # dossier fixe : jamais celui du serveur
    try:
        sortie, erreur = await asyncio.wait_for(p.communicate(), DELAI)
    except asyncio.TimeoutError as e:
        p.kill()
        raise ConnecteurErreur("Claude Code n'a pas répondu à temps.") from e
    if p.returncode != 0:
        raise ConnecteurErreur((erreur.decode(errors="replace").strip() or sortie.decode(errors="replace").strip() or "Échec.")[:300])
    return sortie.decode(errors="replace")


def plugin_public(p: dict) -> dict:
    ident, portee = str(p.get("id") or ""), str(p.get("scope") or "")
    return {"id": ident, "nom": ident.split("@")[0], "source": ident.split("@")[1] if "@" in ident else "",
            "version": str(p.get("version") or ""), "portee": portee, "portee_libelle": PORTEES_PLUGIN.get(portee, portee),
            "actif": bool(p.get("enabled")), "modifiable": portee in MODIFIABLES}


async def plugins() -> list:
    try:
        brut = json.loads(await _claude_plugin("list", "--json"))
    except ValueError as e:
        raise ConnecteurErreur("Réponse illisible de Claude Code.") from e
    return [plugin_public(p) for p in brut if isinstance(p, dict) and p.get("id")]


async def basculer_plugin(ident: str, actif: bool) -> dict:
    p: Optional[dict] = next((x for x in await plugins() if x["id"] == ident), None)
    if p is None:
        raise ConnecteurErreur("Plugin inconnu.")
    if not p["modifiable"]:
        raise ConnecteurErreur(f"Ce plugin ({p['portee_libelle'].lower()}) ne se règle pas ici.")
    if p["actif"] != actif:
        await _claude_plugin("enable" if actif else "disable", ident, "--scope", p["portee"])
    return next(x for x in await plugins() if x["id"] == ident)
