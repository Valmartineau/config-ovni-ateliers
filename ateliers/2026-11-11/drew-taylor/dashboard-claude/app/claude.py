"""Pont entre le dashboard et Claude Code (Claude Agent SDK, abonnement de l'utilisateur).

Un objet `Conversation` par conversation ouverte dans l'interface. Il envoie à la page
des événements simples (dict) :

    session {id}                 identifiant Claude Code (pour reprendre plus tard)
    etat {etat}                  reflechit · lit · commande · ecrit · attend · pret
    etape {genre, texte}         action réelle de Claude (« Lit plans.pdf »)
    texte {delta}                morceau de réponse, au fil de l'eau
    accord {id, texte, detail}   Claude demande l'autorisation d'utiliser un outil
    accord_fini {id, ok}
    quota {statut, reinit, genre}
    fin {cout, erreur, session}
    erreur {message}

Note : les blocs de réflexion arrivent vides (contenu non transmis par Claude Code) ;
on n'affiche donc jamais de « pensées » inventées, seulement l'état et les actions réelles.
"""
import asyncio
import shutil
import uuid
from typing import Awaitable, Callable, Optional

from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, PermissionResultAllow,
                              PermissionResultDeny, RateLimitEvent, ResultMessage, StreamEvent, SystemMessage,
                              ToolUseBlock)

from .libelles import etat as etat_outil, libelle

# Taille max d'un message de Claude Code (le SDK coupe à 1 Mo par défaut) : quand Claude lit un PDF ou une image
# jointe, le contenu repasse par ce canal. 64 Mo couvre une pièce jointe de 30 Mo encodée (≈ 40 Mo).
TAMPON_MAX = 64 * 1024 * 1024
DELAI_ACCORD = 600  # secondes avant de refuser une demande restée sans réponse
# Modes de Claude Code proposés (Maj+Tab dans le terminal). « bypassPermissions » est exclu exprès :
# il ferait tout sans jamais demander, ce qui contredit « rien sans validation ».
MODES = ("default", "acceptEdits", "plan", "auto")
# Niveau d'effort de réflexion (/effort dans le terminal). None = celui de Claude Code par défaut.
EFFORTS = ("low", "medium", "high", "xhigh", "max")

Envoyer = Callable[[dict], Awaitable[None]]


class Traducteur:
    """Messages du SDK → événements d'interface. Sans effet de bord : testable seul."""

    def __init__(self):
        self.texte_vu = False  # du texte est-il arrivé au fil de l'eau pendant ce tour ?
        self.modele = None     # modèle qui a réellement répondu (le mode Plan peut en changer)

    def traduire(self, m) -> list:
        if isinstance(m, SystemMessage) and m.subtype == "commands_changed":
            return [{"type": "commandes_desc", "commandes": [
                {"nom": c.get("name"), "description": c.get("description", "")}
                for c in m.data.get("commands") or [] if isinstance(c, dict) and c.get("name")]}]
        if isinstance(m, SystemMessage):
            if m.subtype == "init":
                return [{"type": "session", "id": m.data.get("session_id")}, {"type": "etat", "etat": "reflechit"},
                        {"type": "commandes", "noms": m.data.get("slash_commands") or [],
                         "terminal": m.data.get("terminal_slash_commands") or [],
                         "plugins": [{"name": p.get("name"), "path": p.get("path")} for p in m.data.get("plugins") or []
                                     if isinstance(p, dict)]}]
            return []
        if isinstance(m, StreamEvent):
            if getattr(m, "parent_tool_use_id", None):
                return []  # texte d'un sous-agent : pas la réponse principale
            ev = m.event or {}
            t = ev.get("type")
            if t == "content_block_start":
                bloc = ev.get("content_block") or {}
                genre = bloc.get("type")
                if genre == "thinking":
                    return [{"type": "etat", "etat": "reflechit"}]
                if genre == "text":
                    return [{"type": "etat", "etat": "ecrit"}]
                if genre == "tool_use":
                    return [{"type": "etat", "etat": etat_outil(bloc.get("name", ""))}]
            if t == "content_block_delta":
                d = ev.get("delta") or {}
                if d.get("type") == "text_delta" and d.get("text"):
                    self.texte_vu = True
                    return [{"type": "texte", "delta": d["text"]}]
            return []
        if isinstance(m, AssistantMessage):
            if getattr(m, "parent_tool_use_id", None):
                return []
            if getattr(m, "model", None) and m.model != "<synthetic>":
                self.modele = m.model
            return [{"type": "etape", "genre": "action", "texte": libelle(b.name, b.input or {})}
                    for b in m.content if isinstance(b, ToolUseBlock)]
        if isinstance(m, RateLimitEvent):
            i = m.rate_limit_info
            return [{"type": "quota", "statut": i.status, "reinit": i.resets_at, "genre": i.rate_limit_type,
                     "utilisation": i.utilization}]
        if isinstance(m, ResultMessage):
            evs = []
            # Réponse sans flux (message « synthétique » de Claude Code, ex. un skill refusé) : on l'affiche quand même.
            if not self.texte_vu and m.result:
                evs.append({"type": "texte", "delta": m.result})
            self.texte_vu = False
            modele, self.modele = self.modele, None
            return evs + [{"type": "fin", "cout": m.total_cost_usd, "erreur": bool(m.is_error), "session": m.session_id,
                           "modele": modele},
                          {"type": "etat", "etat": "pret"}]
        return []


def questions_propres(brut) -> list:
    """Questions d'AskUserQuestion réduites à ce que la page affiche (texte, titre, choix, choix multiple)."""
    sortie = []
    for q in brut if isinstance(brut, list) else []:
        if not isinstance(q, dict) or not isinstance(q.get("question"), str) or not q["question"].strip():
            continue
        options = [{"label": str(o.get("label"))[:200], "description": str(o.get("description") or "")[:500]}
                   for o in q.get("options") or [] if isinstance(o, dict) and o.get("label")]
        sortie.append({"question": q["question"][:1000], "header": str(q.get("header") or "")[:40],
                       "multiSelect": bool(q.get("multiSelect")), "options": options[:6]})
    return sortie[:4]


def reponses_valides(questions: list, reponses: dict) -> Optional[dict]:
    """Garde une réponse non vide par question connue (un choix proposé ou un texte libre « Autre »).
    Renvoie None si une question reste sans réponse : Claude attend une réponse à chaque question."""
    sortie = {}
    for q in questions:
        r = reponses.get(q["question"])
        if isinstance(r, list):
            r = ", ".join(str(x).strip() for x in r if str(x).strip())
        if not isinstance(r, str) or not r.strip():
            return None
        sortie[q["question"]] = r.strip()[:2000]
    return sortie


def contexte_resume(u) -> dict:
    """Réponse de get_context_usage → ce que la jauge affiche. Lève une erreur si la réponse est illisible."""
    total, maxi = int(u["totalTokens"]), int(u["maxTokens"])
    cats = sorted(({"nom": str(c.get("name")), "jetons": int(c.get("tokens") or 0)} for c in u.get("categories") or []
                   if isinstance(c, dict) and c.get("name") and not c.get("isDeferred")), key=lambda c: -c["jetons"])
    return {"pourcentage": round(float(u.get("percentage", 100 * total / max(maxi, 1))), 1), "total": total, "max": maxi,
            "categories": [c for c in cats if c["jetons"] > 0][:8]}


ENTETE_DOSSIERS = "\n\n[Dossiers ouverts par l'utilisateur dans le dashboard — tu peux y lire et y écrire :]\n"


def annonce_dossiers(dossiers: list) -> str:
    """Note jointe au message : --add-dir donne l'accès, mais ne dit pas à Claude QUELS dossiers lui sont ouverts
    (bug du 22/11 : il cherchait le dossier dans ses réglages sans le trouver). Masquée dans l'historique."""
    return ENTETE_DOSSIERS + "\n".join(f"- {d}" for d in dossiers) if dossiers else ""


def message_utilisateur(texte: str, images: list) -> dict:
    """Message au format du flux d'entrée de Claude Code. images = [(type MIME, base64)]."""
    contenu = [{"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}} for mime, b64 in images]
    if texte:
        contenu.append({"type": "text", "text": texte})
    return {"type": "user", "message": {"role": "user", "content": contenu}, "parent_tool_use_id": None}


class Conversation:
    """Une conversation vit indépendamment de la page : quitter la page ne coupe pas la réponse en cours.

    La page s'y « attache » (attacher) et s'en « détache » (detacher). Pendant un tour, chaque événement est
    aussi gardé dans un journal, rejoué à la page qui revient en cours de route.
    """

    def __init__(self, envoyer: Optional[Envoyer], cwd: str, session_id: Optional[str] = None,
                 surveiller_quota: Optional[Callable[[dict], None]] = None,
                 noter_commandes: Optional[Callable[[dict], None]] = None,
                 noter_session: Optional[Callable[["Conversation"], None]] = None,
                 dossiers: Optional[Callable[["Conversation"], list]] = None):
        self._page: Optional[Envoyer] = envoyer
        self._noter_session = noter_session
        self._dossiers = dossiers          # dossiers en plus (/add-dir) : page Dossiers + ceux de cette conversation
        self.dossiers_conv: list = []      # ajoutés juste pour cette conversation
        self._dossiers_annonces: Optional[list] = None  # dossiers déjà annoncés au Claude Code en cours
        self.journal: list = []      # événements du tour en cours (pour une page qui revient)
        self.modele: Optional[str] = None   # None = modèle par défaut de Claude Code
        self.mode = "default"
        self.effort: Optional[str] = None
        self._reconnecter = False     # réglage qui ne s'applique qu'au lancement de Claude Code (effort)
        self._cout_avant = 0.0        # coût des connexions précédentes (le total de Claude Code repart de 0 à chaque connexion)
        self._cout_connexion = 0.0
        self._commandes = noter_commandes
        self._cwd = cwd
        self.session_id = session_id
        self._quota = surveiller_quota
        self._client: Optional[ClaudeSDKClient] = None
        self._accords: dict = {}
        self.questions: set = set()  # ids des questions à choix en attente (partagent _accords pour la fermeture)
        self._traducteur = Traducteur()
        self.occupe = False
        self.ferme = False
        self._copie = False          # reprendre dans une copie (la conversation tourne ailleurs)
        self._stderr: list = []      # dernières lignes d'erreur de Claude Code, pour des messages lisibles

    def _options(self) -> ClaudeAgentOptions:
        return ClaudeAgentOptions(cwd=self._cwd, cli_path=shutil.which("claude"), include_partial_messages=True,
                                  setting_sources=["user", "project", "local"], can_use_tool=self._autorisation,
                                  resume=self.session_id, fork_session=self._copie,
                                  model=self.modele, permission_mode=self.mode, effort=self.effort,
                                  add_dirs=self._dossiers(self) if self._dossiers else [],
                                  stderr=self._noter_stderr, max_buffer_size=TAMPON_MAX,
                                  env={"MCP_CONNECTION_NONBLOCKING": "false"})  # connecteurs Google prêts dès le 1er message

    # ---------- page attachée ----------
    async def _envoyer(self, ev: dict) -> None:
        if self.occupe:
            self.journal.append(ev)
        page = self._page
        if page is not None:
            await page(ev)

    def attacher(self, envoyer: Envoyer) -> None:
        self._page = envoyer

    def detacher(self) -> None:
        self._page = None

    @property
    def dossier(self) -> str:
        """Dossier de travail de Claude pour cette conversation."""
        return self._cwd

    @property
    def attachee(self) -> bool:
        return self._page is not None

    def etat_pour_page(self) -> dict:
        return {"type": "reprise", "occupe": self.occupe, **self._reglages()}

    def _reglages(self) -> dict:
        return {"modele": self.modele or "default", "mode": self.mode, "effort": self.effort or "default"}

    @property
    def cout(self) -> float:
        """Coût de la conversation depuis son ouverture ici (équivalent API, comme /cost dans le terminal)."""
        return round(self._cout_avant + self._cout_connexion, 4)

    # ---------- modèle et mode ----------
    async def regler(self, modele: Optional[str] = None, mode: Optional[str] = None, effort: Optional[str] = None) -> None:
        """Change le modèle, le mode et/ou l'effort. Modèle et mode s'appliquent tout de suite ;
        l'effort au message suivant (Claude Code est relancé sur la même conversation)."""
        if effort is not None:
            if effort != "default" and effort not in EFFORTS:
                raise ValueError("Effort inconnu.")
            nouveau = None if effort == "default" else effort
            if nouveau != self.effort:
                self.effort = nouveau
                self._reconnecter = self._client is not None
        if mode is not None:
            if mode not in MODES:
                raise ValueError("Mode inconnu.")
            self.mode = mode
            if self._client is not None:
                await self._client.set_permission_mode(mode)
        if modele is not None:
            self.modele = None if modele == "default" else modele
            if self._client is not None:
                await self._client.set_model(self.modele)
        await self._envoyer({"type": "reglages_conv", **self._reglages()})

    async def regler_dossiers(self, dossiers: list) -> None:
        """Dossiers propres à cette conversation ; appliqués au message suivant (Claude Code relancé, même conversation)."""
        if dossiers != self.dossiers_conv:
            self.dossiers_conv = list(dossiers)
            self._reconnecter = self._client is not None
            if self._noter_session:
                self._noter_session(self)

    def _noter_stderr(self, ligne: str) -> None:
        if ligne.strip():
            self._stderr = (self._stderr + [ligne.strip()])[-20:]

    def _cause(self) -> str:
        """Dernière ligne d'erreur utile de Claude Code (plutôt que « Check stderr output »)."""
        return next((l for l in reversed(self._stderr) if l.lower().startswith("error")), self._stderr[-1] if self._stderr else "")

    async def _autorisation(self, nom: str, entree: dict, _ctx):
        if nom == "AskUserQuestion":
            return await self._question(entree or {})
        id_ = uuid.uuid4().hex[:10]
        futur = asyncio.get_running_loop().create_future()
        self._accords[id_] = futur
        detail = (entree or {}).get("command") or (entree or {}).get("file_path") or (entree or {}).get("plan") or ""
        await self._envoyer({"type": "accord", "id": id_, "outil": nom, "texte": libelle(nom, entree or {}),
                             "detail": str(detail)[:4000 if nom == "ExitPlanMode" else 500]})
        await self._envoyer({"type": "etat", "etat": "attend"})
        try:
            ok = await asyncio.wait_for(futur, DELAI_ACCORD)
        except asyncio.TimeoutError:
            ok = False
        finally:
            self._accords.pop(id_, None)
        if ok and nom == "ExitPlanMode":
            # Plan accepté : Claude Code sort du mode Plan ; on l'affiche (« Demander » est son mode de sortie).
            self.mode = "default"
            await self._envoyer({"type": "reglages_conv", **self._reglages()})
        await self._envoyer({"type": "accord_fini", "id": id_, "ok": ok})
        await self._envoyer({"type": "etat", "etat": etat_outil(nom) if ok else "reflechit"})
        if ok:
            return PermissionResultAllow()
        return PermissionResultDeny(message="L'utilisateur a refusé cette action depuis le dashboard.")

    async def _question(self, entree: dict):
        """Claude pose des questions à choix (outil AskUserQuestion) : carte de réponses, pas Autoriser/Refuser.

        Les réponses repartent dans l'entrée de l'outil, champ `answers` {texte de la question: libellé choisi}
        (plusieurs choix séparés par « , » ; « Autre » = texte libre), comme le fait le terminal.
        """
        questions = questions_propres(entree.get("questions"))
        if not questions:
            return PermissionResultDeny(message="Questions illisibles.")
        id_ = uuid.uuid4().hex[:10]
        futur = asyncio.get_running_loop().create_future()
        self._accords[id_] = futur
        self.questions.add(id_)
        await self._envoyer({"type": "question", "id": id_, "questions": questions})
        await self._envoyer({"type": "etat", "etat": "question"})
        try:
            reponses = await asyncio.wait_for(futur, DELAI_ACCORD)
        except asyncio.TimeoutError:
            reponses = None
        finally:
            self._accords.pop(id_, None)
            self.questions.discard(id_)
        reponses = reponses_valides(questions, reponses) if isinstance(reponses, dict) else None
        await self._envoyer({"type": "question_finie", "id": id_, "reponses": reponses})
        await self._envoyer({"type": "etat", "etat": "reflechit"})
        if not reponses:
            return PermissionResultDeny(message="L'utilisateur n'a pas répondu aux questions depuis le dashboard.")
        return PermissionResultAllow(updated_input={**entree, "answers": reponses})

    def repondre_question(self, id_: str, reponses: dict) -> bool:
        futur = self._accords.get(id_)
        if futur is None or futur.done():
            return False
        futur.set_result(reponses if isinstance(reponses, dict) else None)
        return True

    def repondre_accord(self, id_: str, ok: bool) -> bool:
        futur = self._accords.get(id_)
        if futur is None or futur.done():
            return False
        futur.set_result(bool(ok))
        return True

    async def tour(self, texte: str, images: Optional[list] = None, bulle: Optional[dict] = None) -> None:
        """bulle : ce que la page affiche du message (texte, images) — rejoué si la page revient en cours de route."""
        if self.occupe:
            await self._envoyer({"type": "erreur", "message": "Claude répond déjà. Attends la fin ou interromps."})
            return
        self.occupe = True
        b = bulle or {}
        self.journal = [{"type": "moi", "texte": b.get("texte", texte), "images": b.get("images", []), "pieces": b.get("pieces", [])}]
        try:
            for essai in (1, 2):
                self._stderr = []
                try:
                    await self._un_tour(texte, images)
                    break
                except Exception as e:
                    await self._fermer_client()
                    tourne_ailleurs = "running in the background" in " ".join(self._stderr)
                    if essai == 1 and tourne_ailleurs and self.session_id and not self._copie:
                        # La conversation tourne encore dans un terminal : on ne la vole pas, on continue dans une copie.
                        self._copie = True
                        await self._envoyer({"type": "info", "message": "Cette conversation tourne encore en arrière-plan "
                                             "(dans le terminal). Je continue ici dans une copie : l'original n'est pas touché."})
                        continue
                    cause = self._cause() or f"{type(e).__name__}: {e}"
                    await self._envoyer({"type": "erreur", "message": f"Claude Code a rencontré un problème : {cause}"[:500]})
                    await self._envoyer({"type": "etat", "etat": "pret"})
                    break
        finally:
            self.occupe = False
            self.journal = []
            if self._page is None:
                await self.fermer()  # personne ne regarde : la réponse est enregistrée par Claude Code, on libère

    async def _un_tour(self, texte: str, images: Optional[list]) -> None:
        if self._client is not None and self._dossiers and self._dossiers(self) != self._dossiers_annonces:
            self._reconnecter = True  # dossiers changés (page Dossiers ou conversation) : appliqués dès ce message
        if self._reconnecter:
            self._reconnecter = False
            await self._fermer_client()  # reprend la même conversation (resume) avec les nouveaux réglages
        if self._client is None:
            options = self._options()
            self._client = ClaudeSDKClient(options=options)
            await self._client.connect()
            # nouveau Claude Code : lui dire quels dossiers il a en plus (une fois par lancement)
            if list(options.add_dirs or []) != self._dossiers_annonces:
                texte = texte + annonce_dossiers(list(options.add_dirs or []))
                self._dossiers_annonces = list(options.add_dirs or [])
        if images:
            msg = message_utilisateur(texte, images)

            async def flux():
                yield msg
            await self._client.query(flux())
        else:
            await self._client.query(texte)
        notif_tache = False
        async for m in self._client.receive_messages():
            if type(m).__name__ == "TaskNotificationMessage":
                notif_tache = True  # tâche de fond héritée (ex. copie d'une session de terminal)
                continue
            if isinstance(m, ResultMessage) and notif_tache and m.num_turns == 0 and not m.is_error:
                # ce « résultat » clôt la notification de tâche, pas notre message : on attend la vraie réponse
                notif_tache = False
                continue
            for ev in self._traducteur.traduire(m):
                if ev["type"] == "session" and ev.get("id"):
                    self.session_id = ev["id"]
                    self._copie = False  # la copie a maintenant son propre identifiant : on la reprend normalement
                    if self._noter_session:
                        self._noter_session(self)
                if ev["type"] == "quota" and self._quota:
                    self._quota(ev)
                if ev["type"] in ("commandes", "commandes_desc"):
                    if self._commandes:
                        self._commandes(ev)
                    continue  # information pour le serveur, pas pour la page
                await self._envoyer(ev)
            if isinstance(m, ResultMessage):
                if m.total_cost_usd is not None:
                    self._cout_connexion = float(m.total_cost_usd)
                await self._envoyer(await self._contexte())
                break  # fin de la réponse à ce message

    async def _contexte(self) -> dict:
        """Remplissage de la mémoire de la conversation (comme /context dans le terminal) et coût cumulé."""
        ev = {"type": "contexte", "cout": self.cout}
        try:
            u = await asyncio.wait_for(self._client.get_context_usage(), 5)  # court : le message suivant attend la fin de ceci
            ev.update(contexte_resume(u))
        except Exception:
            pass  # indisponible : seul le coût est envoyé
        return ev

    async def interrompre(self) -> None:
        if self._client is not None and self.occupe:
            await self._client.interrupt()

    async def _fermer_client(self) -> None:
        c, self._client = self._client, None
        self._dossiers_annonces = None  # le prochain Claude Code devra être prévenu à nouveau
        self._cout_avant, self._cout_connexion = self._cout_avant + self._cout_connexion, 0.0
        if c is not None:
            try:
                await c.disconnect()
            except Exception:
                pass

    async def fermer(self) -> None:
        self.ferme = True
        for futur in list(self._accords.values()):
            if not futur.done():
                futur.set_result(False)  # conversation libérée : on refuse proprement
        await self._fermer_client()
        if self._noter_session:
            self._noter_session(self)


async def liste_modeles(cwd: str) -> list:
    """Modèles que Claude Code propose à ce compte (comme le sélecteur /model du terminal)."""
    client = ClaudeSDKClient(options=ClaudeAgentOptions(cwd=cwd, cli_path=shutil.which("claude"), setting_sources=[],
                                                        extra_args={"no-session-persistence": None}))
    await client.connect()
    try:
        info = await client.get_server_info() or {}
    finally:
        await client.disconnect()
    sortie = []
    for m in info.get("models") or []:
        if isinstance(m, dict) and isinstance(m.get("value"), str):
            nom = "Par défaut" if m["value"] == "default" else str(m.get("displayName") or m["value"])
            sortie.append({"valeur": m["value"], "nom": nom, "description": str(m.get("description") or "")})
    return sortie or [{"valeur": "default", "nom": "Par défaut", "description": ""}]
