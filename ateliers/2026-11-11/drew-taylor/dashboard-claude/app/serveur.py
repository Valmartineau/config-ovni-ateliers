"""Serveur local du dashboard : API + interface + WebSocket de conversation.

Lancer : .venv/bin/python -m app.serveur   (écoute sur 127.0.0.1 seulement)
"""
import asyncio
import base64
import os
import re
import tempfile
import time
import uuid
from datetime import date, datetime
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import claude_agent_sdk as sdk
from fastapi import FastAPI, File, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import (agenda, commandes, connecteurs, dictee, dossiers, fichiers, historique, memoire, pieces, projets, quota, rapide,
               reglages_claude, sessions,
               taches, travaux)
from .claude import Conversation, liste_modeles
from .config import Config
from .securite import TAILLE_MAX_MESSAGE, requete_autorisee, type_image
from .store import Store

WIDGETS = {"agenda", "todo", "reprendre", "projets", "quota", "date", "travaux", "outils", "memoire"}
TAILLES = {"S", "M", "L", "XL"}
ROUTES_MENU = {"accueil", "nouvelle", "historique", "projets", "taches", "agenda", "outils", "memoire", "travaux", "galerie",
               "antiseche", "connecteurs", "dossiers"}
GENRES_EPINGLE = {"conversation", "projet"}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_UUID = re.compile(r"^[0-9a-f-]{36}$")
_MODELE = re.compile(r"^[a-z0-9][a-z0-9.\-]{0,60}$")
_IMAGE_ID = re.compile(r"^[0-9a-f]{32}\.(png|jpg|gif|webp)$")
QUOTA_CACHE = 180  # secondes : au-delà, le pourcentage est redemandé à Claude Code


def creer_app(cfg: Optional[Config] = None) -> FastAPI:
    cfg = cfg or Config()
    cfg.preparer()
    store = Store(cfg.base)
    app = FastAPI(title="Dashboard Claude", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cfg, app.state.store = cfg, store

    # ---------- frontière : seules les pages du dashboard peuvent appeler le serveur ----------
    @app.middleware("http")
    async def garde(request: Request, suite):
        if not requete_autorisee(request.headers.get("host"), request.headers.get("origin"), cfg.port):
            return JSONResponse({"erreur": "Accès refusé."}, status_code=403)
        reponse = await suite(request)
        reponse.headers["X-Content-Type-Options"] = "nosniff"
        reponse.headers["Referrer-Policy"] = "no-referrer"
        reponse.headers["Cache-Control"] = "no-store"
        return reponse

    # ---------- interface ----------
    @app.get("/")
    async def accueil():
        return FileResponse(cfg.web / "index.html")

    # Servi à la racine pour que sa portée couvre toute l'interface (notifications d'accord avec boutons).
    @app.get("/sw.js")
    async def service_worker():
        return FileResponse(cfg.web / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-store"})

    app.mount("/web", StaticFiles(directory=str(cfg.web)), name="web")

    @app.get("/api/sante")
    async def sante():
        return {"ok": True}

    # ---------- réglages ----------
    @app.get("/api/reglages")
    async def lire_reglages():
        return {"disposition": store.get("disposition"), "teintes": store.get("teintes", []),
                "teinte_active": store.get("teinte_active", "ambre"), "menu_reduit": store.get("menu_reduit", False),
                "mode": store.get("mode", "auto"), "prenom": store.get("prenom", ""),
                "menu_ordre": store.get("menu_ordre", []), "epingles": store.get("epingles", []),
                "ical_configure": bool(store.get("ical_url")),
                "agenda_ecriture_validee": store.get("agenda_ecriture_validee", False)}

    @app.put("/api/reglages/{cle}")
    async def ecrire_reglage(cle: str, request: Request):
        valeur = (await request.json()).get("valeur")
        if cle == "disposition":
            if not (isinstance(valeur, list) and len(valeur) <= 20 and all(
                    isinstance(x, list) and len(x) == 2 and x[0] in WIDGETS and x[1] in TAILLES for x in valeur)):
                raise HTTPException(400, "Disposition invalide.")
        elif cle == "teintes":
            if not (isinstance(valeur, list) and len(valeur) <= 30 and all(
                    isinstance(t, dict) and isinstance(t.get("id"), str) and len(t["id"]) <= 40
                    and isinstance(t.get("nom"), str) and 0 < len(t["nom"]) <= 24
                    and _HEX.match(str(t.get("a", ""))) and _HEX.match(str(t.get("b", ""))) for t in valeur)):
                raise HTTPException(400, "Teintes invalides.")
            valeur = [{"id": t["id"], "nom": t["nom"], "a": t["a"], "b": t["b"]} for t in valeur]
        elif cle == "teinte_active":
            if not (isinstance(valeur, str) and len(valeur) <= 40):
                raise HTTPException(400, "Teinte invalide.")
        elif cle == "mode":
            if valeur not in ("auto", "sombre", "clair"):
                raise HTTPException(400, "Mode inconnu.")
        elif cle == "prenom":
            valeur = valeur.strip() if isinstance(valeur, str) else None
            if valeur is None or len(valeur) > 30 or any(not c.isprintable() for c in valeur):
                raise HTTPException(400, "Prénom invalide (30 caractères au plus).")
        elif cle == "menu_ordre":
            if not (isinstance(valeur, list) and len(valeur) <= len(ROUTES_MENU) and len(set(map(str, valeur))) == len(valeur)
                    and all(isinstance(r, str) and r in ROUTES_MENU for r in valeur)):
                raise HTTPException(400, "Ordre du menu invalide.")
        elif cle == "epingles":
            def epingle_ok(p) -> bool:
                if isinstance(p, dict) and isinstance(p.get("titre"), str):
                    p["titre"] = " ".join(p["titre"].split())[:80]  # retours à la ligne, espaces insécables → espace simple
                if not (isinstance(p, dict) and p.get("genre") in GENRES_EPINGLE and isinstance(p.get("id"), str)
                        and isinstance(p.get("titre"), str) and 0 < len(p["titre"]) <= 80 and p["titre"].isprintable()):
                    return False
                return bool(_UUID.fullmatch(p["id"])) if p["genre"] == "conversation" else 0 < len(p["id"]) <= 60 and p["id"].isprintable()
            if not (isinstance(valeur, list) and len(valeur) <= 12 and all(epingle_ok(p) for p in valeur)
                    and len({(p["genre"], p["id"]) for p in valeur}) == len(valeur)):
                raise HTTPException(400, "Épingles invalides.")
            valeur = [{"genre": p["genre"], "id": p["id"], "titre": p["titre"]} for p in valeur]
        elif cle in ("menu_reduit", "agenda_ecriture_validee"):
            if not isinstance(valeur, bool):
                raise HTTPException(400, "Valeur invalide.")
        else:
            raise HTTPException(404, "Réglage inconnu.")
        store.set(cle, valeur)
        return {"ok": True}

    class Ical(BaseModel):
        url: str

    @app.put("/api/agenda/lien")
    async def regler_ical(corps: Ical):
        try:
            url = agenda.verifier_url(corps.url)
            agenda.vider_cache()
            evs = await asyncio.to_thread(agenda.evenements, url)
        except agenda.AgendaErreur as e:
            raise HTTPException(400, str(e))
        store.set("ical_url", url)
        return {"ok": True, "nombre": len(evs)}

    @app.delete("/api/agenda/lien")
    async def oublier_ical():
        store.supprimer("ical_url")
        agenda.vider_cache()
        return {"ok": True}

    @app.get("/api/agenda")
    async def lire_agenda(jours: int = 3, debut: str = ""):
        url = store.get("ical_url")
        if not url:
            return {"configure": False, "evenements": []}
        jours = max(1, min(jours, 42))  # 42 jours : une grille de mois complète (6 semaines)
        depart = None
        if debut:
            try:
                depart = date.fromisoformat(debut)
            except ValueError:
                raise HTTPException(400, "Date de début invalide (AAAA-MM-JJ).")
            if abs((depart - date.today()).days) > 800:
                raise HTTPException(400, "Date trop éloignée.")
        try:
            return {"configure": True, "evenements": await asyncio.to_thread(agenda.evenements, url, depart, jours)}
        except agenda.AgendaErreur as e:
            return {"configure": True, "evenements": [], "erreur": str(e)}

    # ---------- tâches ----------
    class NouvelleTache(BaseModel):
        texte: str
        section: str = "Perso"
        priorite: str = "moyenne"
        echeance: str = ""

    class ModifTache(BaseModel):
        texte: Optional[str] = None
        section: Optional[str] = None
        priorite: Optional[str] = None
        echeance: Optional[str] = None

    @app.get("/api/taches")
    async def lire_taches():
        return taches.lire(cfg.taches, cfg.todo_ice)

    @app.post("/api/taches")
    async def ajouter_tache(t: NouvelleTache):
        try:
            return taches.ajouter(cfg.taches, t.texte, t.section, t.priorite, t.echeance)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.put("/api/taches/{id_}")
    async def modifier_tache(id_: str, m: ModifTache):
        try:
            return taches.modifier(cfg.taches, id_, m.texte, m.section, m.priorite, m.echeance)
        except taches.TacheIntrouvable:
            raise HTTPException(409, "Cette tâche a changé ailleurs. La liste a été rechargée.")
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.patch("/api/taches/{id_}")
    async def basculer_tache(id_: str):
        try:
            return taches.basculer(cfg.taches, id_)
        except taches.TacheIntrouvable:
            raise HTTPException(409, "Cette tâche a changé ailleurs. La liste a été rechargée.")

    @app.delete("/api/taches/{id_}")
    async def supprimer_tache(id_: str):
        try:
            taches.supprimer(cfg.taches, id_)
        except taches.TacheIntrouvable:
            raise HTTPException(409, "Cette tâche a changé ailleurs. La liste a été rechargée.")
        return {"ok": True}

    # ---------- projets, historique, quota ----------
    @app.get("/api/projets")
    async def lire_projets():
        return {"projets": projets.projets_avec_notes(cfg.claude_md, cfg.vault)}

    def exclus_historique() -> list:
        # conversations internes (action rapide), dossiers temporaires (tests) : pas des conversations de l'utilisateur
        return [str(cfg.donnees), str(Path.home() / ".claude" / "jobs"), str(Path(tempfile.gettempdir()).resolve()),
                "/private/var/folders", "/var/folders", "/tmp", "/private/tmp"]

    def etats_sessions() -> dict:
        """État en direct : fichiers de Claude Code, précisés par les conversations ouvertes dans ce dashboard."""
        e = sessions.etats(cfg.sessions)
        for sid, conv in list(vivantes.items()):
            if conv.ferme:
                continue
            base = e.get(sid, {"origine": "Dashboard", "arriere_plan": False, "attend": ""})
            if set(conv._accords) - conv.questions:
                code, lib = "accord", "Attend ton accord"
            elif conv.questions:
                code, lib = "attend", "Attend ta réponse"
            elif conv.occupe:
                code, lib = "travaille", "Claude travaille"
            else:
                code, lib = "ouverte", "Ouverte dans le dashboard"
            e[sid] = {**base, "statut": code, "libelle": lib, "origine": "Dashboard"}
        return e

    @app.get("/api/conversations")
    async def lister_conversations(limite: int = 30, details: bool = False):
        limite = max(1, min(limite, 300))
        proj = projets.projets_avec_notes(cfg.claude_md, cfg.vault) if details else None
        liste = await asyncio.to_thread(historique.conversations, sdk.list_sessions, exclus_historique(), limite, proj)
        etats = etats_sessions()
        for c in liste:
            c["etat"] = etats.get(c["id"])
        return {"conversations": liste}

    @app.get("/api/conversations/etats")
    async def lire_etats():
        return {"etats": etats_sessions()}

    @app.get("/api/conversations/recherche")
    async def chercher_conversations(q: str = ""):
        q = q.strip()
        if not 2 <= len(q) <= 100:
            raise HTTPException(400, "Cherche entre 2 et 100 caractères.")
        liste = await asyncio.to_thread(historique.conversations, sdk.list_sessions, exclus_historique(), 300)
        fichiers = [(c["id"], cfg.fichier_conversation(c["id"], c["cwd"])) for c in liste if c["cwd"]]
        ids, complete = await asyncio.to_thread(historique.chercher, fichiers, q)
        return {"ids": sorted(ids), "complete": complete}

    @app.get("/api/conversations/{session_id}")
    async def lire_conversation(session_id: str):
        if not _UUID.fullmatch(session_id):
            raise HTTPException(400, "Identifiant invalide.")
        info = await asyncio.to_thread(sdk.get_session_info, session_id)
        if info is None:
            raise HTTPException(404, "Conversation introuvable.")
        msgs = await asyncio.to_thread(historique.messages, sdk.get_session_messages, session_id)
        return {"id": session_id, "titre": info.custom_title or info.summary, "cwd": info.cwd, "messages": msgs}

    class Titre(BaseModel):
        titre: str

    @app.put("/api/conversations/{session_id}/titre")
    async def renommer_conversation(session_id: str, corps: Titre):
        """Comme /rename : titre écrit par Claude Code lui-même (ajout d'une ligne, rien d'effacé), visible aussi dans le terminal."""
        if not _UUID.fullmatch(session_id):
            raise HTTPException(400, "Identifiant invalide.")
        titre = " ".join(corps.titre.split())
        if not 0 < len(titre) <= 80 or not titre.isprintable():
            raise HTTPException(400, "Titre invalide (80 caractères au plus).")
        info = await asyncio.to_thread(sdk.get_session_info, session_id)
        if info is None:
            raise HTTPException(404, "Conversation introuvable.")
        await asyncio.to_thread(sdk.rename_session, session_id, titre, info.cwd)
        return {"ok": True, "titre": titre}

    @app.get("/api/conversations/{session_id}/export")
    async def exporter_conversation(session_id: str):
        """Comme /export : la conversation en Markdown, téléchargée."""
        if not _UUID.fullmatch(session_id):
            raise HTTPException(400, "Identifiant invalide.")
        info = await asyncio.to_thread(sdk.get_session_info, session_id)
        if info is None:
            raise HTTPException(404, "Conversation introuvable.")
        msgs = await asyncio.to_thread(historique.messages, sdk.get_session_messages, session_id)
        titre = info.custom_title or info.summary or "Conversation"
        nom = (re.sub(r"[^\w-]+", "-", titre, flags=re.UNICODE).strip("-")[:60] or "conversation") + ".md"
        return Response(historique.en_markdown(titre, info.cwd or "", msgs), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nom)}"})

    def noter_quota(ev: dict) -> None:
        store.set("quota", {**ev, "vu_le": int(datetime.now().timestamp())})

    def noter_commandes(ev: dict) -> None:
        if ev["type"] == "commandes":
            store.set("commandes_init", {k: ev[k] for k in ("noms", "terminal", "plugins")})
        else:  # descriptions officielles de Claude Code
            store.set("commandes_desc", {c["nom"]: str(c.get("description") or "") for c in ev["commandes"]
                                         if isinstance(c.get("nom"), str)})

    @app.get("/api/travaux")
    async def lire_travaux():
        liste = travaux.lister(cfg.travaux)
        # relier chaque travail à sa conversation (l'identifiant du travail est le début de celui de la session)
        sessions = await asyncio.to_thread(sdk.list_sessions, None, 200)
        for t in liste:
            t["session"] = next((s.session_id for s in sessions if s.session_id.startswith(t["id"])), None)
        return {"travaux": liste}

    @app.get("/api/galerie")
    async def lire_galerie():
        images = sorted(cfg.images.glob("*.*"), key=lambda f: f.stat().st_mtime, reverse=True)
        maquettes = sorted(cfg.maquettes.glob("*.html")) if cfg.maquettes.is_dir() else []
        return {"images": [{"url": f"/api/images/{f.name}", "le": int(f.stat().st_mtime)} for f in images[:200] if _IMAGE_ID.match(f.name)],
                "maquettes": [{"nom": f.stem, "url": f"/maquettes/{f.name}"} for f in maquettes]}

    if cfg.maquettes.is_dir():
        app.mount("/maquettes", StaticFiles(directory=str(cfg.maquettes)), name="maquettes")

    # ---------- connecteurs (MCP) et plugins ----------
    def dossier_de(nom_projet: str) -> Optional[str]:
        """'' → dossier personnel ; sinon le dossier d'un projet du tableau (jamais un chemin envoyé par la page)."""
        if not nom_projet:
            return str(cfg.dossier_travail)
        trouve = next((p for p in projets.projets_avec_notes(cfg.claude_md, cfg.vault) if p["nom"] == nom_projet and p["dossier"]), None)
        return trouve["dossier"] if trouve else None

    mcp_cache: dict = {}    # dossier → (instant, liste)
    mcp_verrous: dict = {}  # dossier → verrou : un seul Claude Code lancé à la fois par dossier

    @app.get("/api/connecteurs")
    async def lire_connecteurs(projet: str = ""):
        return await connecteurs_de(projet, frais=False)

    @app.post("/api/connecteurs/actualiser")
    async def actualiser_connecteurs(projet: str = ""):
        # POST : une page d'un autre site ne peut pas le déclencher (contrôle de l'origine)
        return await connecteurs_de(projet, frais=True)

    async def connecteurs_de(projet: str, frais: bool) -> dict:
        cwd = dossier_de(projet)
        if cwd is None:
            raise HTTPException(404, "Projet inconnu.")
        dossiers = [{"valeur": "", "nom": "Dossier personnel (~)"}] + [
            {"valeur": p["nom"], "nom": "Projet " + p["nom"].replace("_", " ")} for p in projets.projets_avec_notes(cfg.claude_md, cfg.vault) if p["dossier"]]
        erreurs = {}
        async with mcp_verrous.setdefault(cwd, asyncio.Lock()):
            en_cache = mcp_cache.get(cwd)
            if en_cache and (time.time() - en_cache[0] < (5 if frais else 60)):
                mcp = en_cache[1]
            else:
                try:
                    mcp = await connecteurs.etat_mcp(cwd)
                    mcp_cache[cwd] = (time.time(), mcp)
                except Exception as e:
                    mcp, erreurs["mcp"] = [], str(e) if isinstance(e, connecteurs.ConnecteurErreur) else f"Claude Code indisponible : {type(e).__name__}"
        try:
            plug = await connecteurs.plugins()
        except connecteurs.ConnecteurErreur as e:
            plug, erreurs["plugins"] = [], str(e)
        return {"dossiers": dossiers, "projet": projet, "mcp": mcp, "plugins": plug, "erreurs": erreurs}

    class ActionMcp(BaseModel):
        projet: str = ""
        nom: str
        action: str

    @app.post("/api/connecteurs/mcp")
    async def agir_mcp(a: ActionMcp):
        cwd = dossier_de(a.projet)
        if cwd is None:
            raise HTTPException(404, "Projet inconnu.")
        if not a.nom or len(a.nom) > 120:
            raise HTTPException(400, "Nom de connecteur invalide.")
        try:
            await connecteurs.agir_mcp(cwd, a.nom, a.action)
        except connecteurs.ConnecteurErreur as e:
            raise HTTPException(400, str(e))
        mcp_cache.pop(cwd, None)
        return {"ok": True}

    class BasculePlugin(BaseModel):
        id: str
        actif: bool

    @app.post("/api/connecteurs/plugins")
    async def basculer_plugin(b: BasculePlugin):
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:@-]{0,119}", b.id):  # jamais une option (« -… »)
            raise HTTPException(400, "Identifiant de plugin invalide.")
        try:
            return await connecteurs.basculer_plugin(b.id, b.actif)
        except connecteurs.ConnecteurErreur as e:
            raise HTTPException(400, str(e))

    @app.get("/api/claude-code")
    async def lire_reglages_claude():
        """Comme /status, /permissions, /hooks : lecture seule."""
        dossier = cfg.claude_md.parent
        resume = await asyncio.to_thread(reglages_claude.resumer, dossier)
        return {"version": await asyncio.to_thread(reglages_claude.version),
                "dossier": str(dossier).replace(str(Path.home()), "~", 1), **resume}

    @app.get("/api/memoire")
    async def lire_memoire(leger: bool = False):
        """leger : sans le texte complet de chaque souvenir (le widget de l'accueil n'affiche que titre et date)."""
        so = memoire.souvenirs(cfg.memoire)
        return {"souvenirs": [{k: v for k, v in s.items() if k != "texte"} for s in so] if leger else so}

    @app.get("/api/dictee")
    async def etat_dictee():
        return dictee.etat()

    @app.post("/api/dictee")
    async def dicter(request: Request):
        try:
            longueur = int(request.headers.get("content-length", "0"))
        except ValueError:
            longueur = 0
        if longueur > dictee.TAILLE_MAX:
            raise HTTPException(413, "Enregistrement trop long (6 minutes maximum).")
        donnees = await request.body()
        try:
            return {"texte": await asyncio.to_thread(dictee.transcrire, donnees)}
        except dictee.DicteeErreur as e:
            raise HTTPException(400, str(e))

    @app.get("/api/commandes")
    async def lister_commandes():
        init = store.get("commandes_init") or {}
        descr = commandes.descriptions(cfg.claude_md.parent, init.get("plugins"))
        descr_claude = {n: commandes._resume(d) for n, d in (store.get("commandes_desc") or {}).items()}
        return {"commandes": commandes.liste(init.get("noms"), init.get("terminal"), descr, descr_claude)}

    usage = {"valeur": None, "le": 0.0, "verrou": asyncio.Lock()}

    async def pourcentages_usage() -> Optional[dict]:
        """`/usage` de Claude Code, gardé QUOTA_CACHE secondes ; un seul appel à la fois."""
        async with usage["verrou"]:
            if time.time() - usage["le"] >= QUOTA_CACHE:
                try:
                    texte = await asyncio.wait_for(quota.interroger(str(cfg.interne)), 30)
                    usage["valeur"] = quota.analyser_usage(texte) if texte else None
                except Exception as e:  # quota indisponible : le widget affiche l'état seul, rien ne casse
                    print(f"quota /usage indisponible : {e!r}", flush=True)
                    usage["valeur"] = None
                usage["le"] = time.time()
            return usage["valeur"]

    @app.get("/api/quota")
    async def lire_quota():
        # /usage d'abord : valeur à jour du compte. La status line ne sert que de secours, car chaque terminal
        # y écrit le chiffre de SA dernière requête (une session inactive y remet un chiffre ancien).
        pc = await pourcentages_usage() or quota.lire(cfg.donnees / "quota.json")
        return {"quota": store.get("quota"), "pourcentages": pc}

    # ---------- images ----------
    @app.post("/api/images")
    async def recevoir_image(fichier: UploadFile = File(...)):
        donnees = await fichier.read(10 * 1024 * 1024 + 1)
        genre = type_image(donnees)
        if genre is None:
            raise HTTPException(400, "Seules les images PNG, JPEG, GIF ou WebP de 10 Mo maximum sont acceptées.")
        nom = f"{uuid.uuid4().hex}.{genre[1]}"
        (cfg.images / nom).write_bytes(donnees)
        return {"id": nom, "url": f"/api/images/{nom}"}

    @app.post("/api/pieces")
    async def recevoir_piece(fichier: UploadFile = File(...)):
        """Tout fichier autre qu'une image (30 Mo au plus) : rangé sur le Mac, Claude le lira par son chemin."""
        donnees = await fichier.read(pieces.TAILLE_MAX + 1)
        try:
            return pieces.ranger(cfg.pieces, fichier.filename or "fichier", donnees)
        except ValueError as e:
            raise HTTPException(400, str(e))

    # ---------- dossiers en plus (/add-dir), propres au dashboard ----------
    def dossiers_globaux() -> list:
        return [c for c in store.get("dossiers", []) if isinstance(c, str)]

    def dossiers_pour(conv: Conversation) -> list:
        vus, sortie = set(), []
        for c in dossiers.existants(dossiers_globaux() + conv.dossiers_conv) + [str(cfg.pieces)]:
            if c not in vus:
                vus.add(c); sortie.append(c)
        return sortie

    def vue_dossiers(chemins: list) -> list:
        return [{"chemin": c, "court": dossiers.affiche(c, Path.home()), "nom": Path(c).name or "~", "existe": os.path.isdir(c),
                 "nature": dossiers.nature(c, Path.home())} for c in chemins]

    class CheminDossier(BaseModel):
        chemin: str
        confirme: bool = False  # dossier cloud : l'utilisateur a confirmé dans la page

    @app.get("/api/dossiers")
    async def lire_dossiers():
        return {"dossiers": vue_dossiers(dossiers_globaux()), "pieces": dossiers.court(str(cfg.pieces), Path.home())}

    @app.post("/api/dossiers")
    async def ajouter_dossier(corps: CheminDossier):
        try:
            chemin = dossiers.valider(corps.chemin, Path.home(), cloud_ok=corps.confirme)
        except dossiers.ConfirmationCloud as e:
            raise HTTPException(409, str(e))  # la page demande confirmation, puis renvoie avec confirme=true
        except dossiers.DossierRefuse as e:
            raise HTTPException(400, str(e))
        liste = dossiers_globaux()
        if chemin not in liste:
            if len(liste) >= 30:
                raise HTTPException(400, "30 dossiers au plus.")
            store.set("dossiers", liste + [chemin])
        return {"dossiers": vue_dossiers(dossiers_globaux())}

    @app.post("/api/dossiers/retirer")
    async def retirer_dossier(corps: CheminDossier):
        store.set("dossiers", [c for c in dossiers_globaux() if c != corps.chemin])
        return {"dossiers": vue_dossiers(dossiers_globaux())}

    @app.get("/api/dossiers/parcourir")
    async def parcourir_dossiers(chemin: str = "~"):
        try:
            return await asyncio.to_thread(dossiers.parcourir, chemin, Path.home())
        except dossiers.DossierRefuse as e:
            raise HTTPException(400, str(e))

    @app.get("/api/images/{nom}")
    async def servir_image(nom: str):
        if not _IMAGE_ID.match(nom) or not (cfg.images / nom).is_file():
            raise HTTPException(404, "Image introuvable.")
        return FileResponse(cfg.images / nom)

    # ---------- action rapide ----------
    class Demande(BaseModel):
        texte: str
        precision: str = ""
        precedente: Optional[dict] = None

    @app.post("/api/rapide/proposer")
    async def proposer(d: Demande):
        if not d.texte.strip() or len(d.texte) > 1000 or len(d.precision) > 1000:
            raise HTTPException(400, "Demande vide ou trop longue.")
        try:
            return await rapide.proposer(d.texte, date.today(), str(cfg.interne), d.precision, d.precedente)
        except Exception as e:
            raise HTTPException(502, f"Claude n'a pas pu répondre : {type(e).__name__}.")

    class Validation(BaseModel):
        genre: str
        titre: str
        date: str = ""
        heure: str = ""
        duree_minutes: int = 60
        section: str = "Perso"
        priorite: str = "moyenne"

    @app.post("/api/rapide/valider")
    async def valider(v: Validation):
        if v.genre == "tache":
            try:
                return {"ok": True, "tache": taches.ajouter(cfg.taches, v.titre, v.section, v.priorite)}
            except ValueError as e:
                raise HTTPException(400, str(e))
        if v.genre == "agenda":
            if not store.get("agenda_ecriture_validee", False):
                raise HTTPException(409, "L'ajout à l'agenda n'a pas encore été testé avec toi. Active-le dans les réglages.")
            propre = rapide.valider({"genre": "agenda", "titre": v.titre, "dates_possibles": [v.date], "heure": v.heure,
                                     "duree_minutes": v.duree_minutes}, date.today())
            if not propre["titre"] or not propre["dates_possibles"] or not propre["heure"]:
                raise HTTPException(400, "Il manque le titre, le jour ou l'heure.")
            r = await rapide.creer_evenement({"titre": propre["titre"], "date": propre["dates_possibles"][0],
                                              "heure": propre["heure"], "duree_minutes": propre["duree_minutes"]},
                                             str(cfg.interne))
            if r["ok"]:
                agenda.vider_cache()
            return r
        raise HTTPException(400, "Genre inconnu.")

    @app.post("/api/agenda/essai")
    async def essai_agenda():
        """Essai à blanc : Claude prépare la création d'un rendez-vous, l'appel est refusé, rien n'est écrit."""
        demain = date.fromordinal(date.today().toordinal() + 1).isoformat()
        r = await rapide.creer_evenement({"titre": "Essai dashboard (à blanc)", "date": demain, "heure": "10:00",
                                          "duree_minutes": 30}, str(cfg.interne), essai_a_blanc=True)
        pret = any(d["outil"] == rapide.OUTIL_AGENDA for d in r.get("demandes", []))
        return {"pret": pret, "diagnostic": r.get("diagnostic"), "message": r["message"]}

    # ---------- conversation en direct ----------
    vivantes: dict = {}          # session_id → Conversation encore ouverte côté serveur
    taches_vivantes: set = set()  # tours en cours (référence gardée : sinon asyncio peut les oublier)

    def noter_vivante(conv: Conversation) -> None:
        if conv.session_id:  # dossiers propres à la conversation : retrouvés si on la reprend plus tard
            tous = store.get("dossiers_conv", {})
            if conv.dossiers_conv:
                tous[conv.session_id] = conv.dossiers_conv
            else:
                tous.pop(conv.session_id, None)
            store.set("dossiers_conv", dict(list(tous.items())[-200:]))
        if conv.ferme:
            if conv.session_id and vivantes.get(conv.session_id) is conv:
                del vivantes[conv.session_id]
        elif conv.session_id:
            vivantes[conv.session_id] = conv

    @app.get("/api/modeles")
    async def lister_modeles():
        """Modèles proposés par Claude Code (gardés le temps de vie du serveur)."""
        if modeles_cache["liste"] is None:
            async with modeles_cache["verrou"]:
                if modeles_cache["liste"] is None:
                    try:
                        modeles_cache["liste"] = await asyncio.wait_for(liste_modeles(str(cfg.interne)), 40)
                    except Exception as e:
                        print(f"liste des modèles indisponible : {e!r}", flush=True)
                        return {"modeles": [{"valeur": "default", "nom": "Par défaut", "description": ""}]}
        return {"modeles": modeles_cache["liste"]}

    modeles_cache = {"liste": None, "verrou": asyncio.Lock()}

    @app.websocket("/ws/conversation")
    async def ws_conversation(ws: WebSocket):
        if not requete_autorisee(ws.headers.get("host"), ws.headers.get("origin"), cfg.port):
            await ws.close(code=4403)
            return
        await ws.accept()
        session_id = ws.query_params.get("session") or None
        if session_id and not _UUID.fullmatch(session_id):
            await ws.close(code=4400)
            return
        cwd = str(cfg.dossier_travail)
        nom_projet = ws.query_params.get("projet")
        if nom_projet and not session_id:
            # seuls les dossiers des projets du tableau sont acceptés : jamais un chemin envoyé par la page
            cwd = dossier_de(nom_projet)
            if cwd is None:
                await ws.close(code=4404)
                return
        if session_id:
            info = await asyncio.to_thread(sdk.get_session_info, session_id)
            if info and info.cwd and os.path.isdir(info.cwd):
                cwd = info.cwd

        async def envoyer(ev: dict):
            try:
                await ws.send_json(ev)
            except Exception:
                pass

        # Conversation encore vivante (réponse en cours alors que la page avait été quittée) : on s'y rattache.
        conv = vivantes.get(session_id) if session_id else None
        if conv is not None and not conv.ferme:
            conv.attacher(envoyer)
            await envoyer(conv.etat_pour_page())
            for ev in list(conv.journal):  # le tour en cours, depuis le message envoyé
                await envoyer(ev)
        else:
            conv = Conversation(envoyer, cwd=cwd, session_id=session_id, surveiller_quota=noter_quota,
                                noter_commandes=noter_commandes, noter_session=noter_vivante, dossiers=dossiers_pour)
            if session_id:
                conv.dossiers_conv = [c for c in store.get("dossiers_conv", {}).get(session_id, []) if isinstance(c, str)]
            await envoyer(conv.etat_pour_page())
        await envoyer({"type": "dossiers_conv", "dossiers": vue_dossiers(conv.dossiers_conv)})
        liste_fichiers = {"t": 0.0, "chemins": []}  # suggestions « @fichier », relues toutes les 30 s au plus
        try:
            while True:
                msg = await ws.receive_json()
                genre = msg.get("type")
                if genre == "message":
                    texte = str(msg.get("texte", ""))[:TAILLE_MAX_MESSAGE]
                    images, noms = [], []
                    for nom in (msg.get("images") or [])[:10]:
                        if isinstance(nom, str) and _IMAGE_ID.match(nom) and (cfg.images / nom).is_file():
                            donnees = (cfg.images / nom).read_bytes()
                            images.append((type_image(donnees)[0], base64.b64encode(donnees).decode()))
                            noms.append(nom)
                    jointes = [(p, Path(i).name.split("-", 1)[-1]) for i in (msg.get("pieces") or [])[:10]
                               if (p := pieces.chemin(cfg.pieces, i)) is not None]
                    affiche = texte
                    texte += pieces.texte_pour_claude([str(p) for p, _ in jointes])
                    if not texte.strip() and not images:
                        continue
                    bulle = {"images": [{"id": n, "url": f"/api/images/{n}", "nom": "image"} for n in noms],
                             "pieces": [nom for _, nom in jointes], "texte": affiche}
                    # La tâche n'appartient pas à la page : elle continue si la page est quittée.
                    t = asyncio.create_task(conv.tour(texte, images, bulle))
                    taches_vivantes.add(t)
                    t.add_done_callback(taches_vivantes.discard)
                elif genre == "accord":
                    conv.repondre_accord(str(msg.get("id", "")), bool(msg.get("ok")))
                elif genre == "fichiers":
                    if time.monotonic() - liste_fichiers["t"] > 30:
                        liste_fichiers.update(t=time.monotonic(), chemins=await asyncio.to_thread(fichiers.lister, conv.dossier))
                    await envoyer({"type": "fichiers", "n": msg.get("n"),
                                   "chemins": fichiers.chercher(liste_fichiers["chemins"], str(msg.get("q", ""))[:100])})
                elif genre in ("ajouter_dossier", "retirer_dossier"):
                    try:
                        # retirer : toujours possible ; ajouter un dossier cloud : seulement après confirmation dans la page
                        chemin = dossiers.valider(str(msg.get("chemin", "")), Path.home(),
                                                  cloud_ok=genre == "retirer_dossier" or msg.get("confirme") is True)
                    except dossiers.ConfirmationCloud as e:
                        await envoyer({"type": "confirmer_dossier", "chemin": str(msg.get("chemin", ""))[:1000], "message": str(e)})
                        continue
                    except dossiers.DossierRefuse as e:
                        await envoyer({"type": "erreur_dossier", "message": str(e)})
                        continue
                    actuels = [c for c in conv.dossiers_conv if c != chemin]
                    if genre == "ajouter_dossier":
                        actuels = (actuels + [chemin])[:20]
                    await conv.regler_dossiers(actuels)
                    await envoyer({"type": "dossiers_conv", "dossiers": vue_dossiers(conv.dossiers_conv)})
                elif genre == "reponse_question":
                    conv.repondre_question(str(msg.get("id", "")), msg.get("reponses"))
                elif genre == "interrompre":
                    await conv.interrompre()
                elif genre == "regler":
                    modele, mode, effort = msg.get("modele"), msg.get("mode"), msg.get("effort")
                    if modele is not None and (not isinstance(modele, str) or not _MODELE.match(modele)):
                        await envoyer({"type": "erreur", "message": "Modèle inconnu."})
                        continue
                    try:
                        await conv.regler(modele=modele, mode=mode,
                                          effort=effort if isinstance(effort, str) or effort is None else "?")
                    except ValueError as e:
                        await envoyer({"type": "erreur", "message": str(e)})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            if conv._page is envoyer:  # une autre page a pu s'y rattacher entre-temps
                conv.detacher()
                if not conv.occupe:
                    await conv.fermer()
                # sinon : la réponse continue ; la conversation se libère seule à la fin du tour

    return app


def main():
    import uvicorn
    cfg = Config()
    uvicorn.run(creer_app(cfg), host="127.0.0.1", port=cfg.port, log_level="warning")


if __name__ == "__main__":
    main()
