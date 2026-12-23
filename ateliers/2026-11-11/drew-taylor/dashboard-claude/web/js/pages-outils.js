// Pages ajoutées la nuit du 13/11 : Boîte à outils, Antisèche, Ce que je retiens.
import { api, el, depuis, markdown, markdownEnLigne, toast } from "./outils.js";
import { etatApp } from "./etat.js";

const page = (titre, sous, ...contenu) => el("div", { class: "page" },
  el("div", { class: "haut" }, el("div", {}, el("h1", {}, titre), sous ? el("p", {}, sous) : null)), ...contenu);

// ---------- logique partagée avec les widgets de l'accueil ----------
export const skillsDe = commandes => commandes.filter(c => c.genre === "skill");
export function utiliserSkill(c) { etatApp.brouillon = `/${c.nom} `; location.hash = "#/nouvelle"; }
export const estActif = t => t.etat === "working" || t.etat === "blocked";
// un travail encore actif ne s'ouvre pas : y écrire en même temps mélangerait les deux fils
export const travailOuvrable = t => !!t.session && t.etat !== "working";

// ---------- Boîte à outils : les skills en tuiles ----------
export async function pageOutils(vue) {
  const grille = el("div", { class: "grille-projets" }, el("p", { class: "vide" }, "Chargement…"));
  vue.replaceChildren(page("Boîte à outils", "Tout ce que je sais faire avec tes skills. « Utiliser » ouvre une conversation avec la commande prête : tu complètes, puis tu envoies.", grille));
  try {
    const { commandes } = await api("/api/commandes");
    const skills = skillsDe(commandes);
    grille.replaceChildren(...(skills.length ? skills.map(c => el("div", { class: "carte outil" },
      el("b", {}, "/" + c.nom), el("p", { class: "doux" }, c.description || "Sans description."),
      el("button", { class: "bouton", type: "button", onclick: () => utiliserSkill(c) }, "Utiliser")))
      : [el("p", { class: "vide" }, "Aucun skill trouvé.")]));
  } catch (e) { grille.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); }
}

// ---------- Antisèche : les gestes à connaître ----------
const GESTES = [
  ["Dans ce dashboard", [
    ["Entrée", "Envoyer le message"], ["Maj + Entrée", "Aller à la ligne"],
    ["Maj + Tab", "Dans une conversation : passer au mode suivant (Demander → Modifs auto → Plan → Auto)"],
    ["/", "En début de message : ouvrir le menu des commandes (flèches + Entrée pour choisir, Échap pour fermer)"],
    ["Micro", "Clic pour dicter, clic pour arrêter : le texte s'ajoute sans être envoyé"],
    ["@", "Citer un fichier du dossier de la conversation (flèches + Entrée pour choisir)"],
    ["Carré ou Échap (pendant une réponse)", "Interrompre Claude"], ["Échap", "Fermer un menu, une fenêtre ou une proposition"],
    ["Cmd + R", "Recharger la page (ton brouillon est gardé)"]]],
  ["Dans le terminal Claude Code", [
    ["Maj + Tab", "Changer de mode d'autorisation (le mode actif s'affiche en bas)"],
    ["Échap", "Interrompre Claude pendant qu'il travaille"],
    ["Échap deux fois", "Revenir à un message précédent pour le modifier"],
    ["! commande", "Lancer une commande du terminal sans quitter Claude (ex. ! gh auth login)"],
    ["@ fichier", "Citer un fichier dans ton message"],
    ["Ctrl + C deux fois", "Quitter Claude Code"]]],
  ["Commandes utiles", [
    ["/resume", "Reprendre une conversation précédente"], ["/permissions", "Voir et changer les autorisations"],
    ["/compact", "Résumer la conversation pour libérer de la place"], ["/statusline-aide", "Comprendre la ligne du bas"],
    ["/session-note", "Archiver la session dans Obsidian"]]],
];
export function pageAntiseche(vue) {
  vue.replaceChildren(page("Antisèche", "Les gestes à connaître, au même endroit.",
    ...GESTES.map(([titre, lignes]) => el("section", { class: "carte", style: "margin-bottom:16px" },
      el("h2", { style: "margin:0 0 8px;font-size:17px" }, titre),
      el("dl", { class: "gestes" }, lignes.flatMap(([t, d]) => [el("dt", {}, el("kbd", {}, t)), el("dd", {}, d)]))))));
}

// ---------- Travaux en cours : les sessions Claude Code en arrière-plan ----------
export async function pageTravaux(vue) {
  const zone = el("div", {}, el("p", { class: "vide" }, "Chargement…"));
  vue.replaceChildren(page("Travaux en cours", "Ce que Claude fait en arrière-plan (lecture seule). Pour répondre à un travail qui attend, utilise le terminal : claude agents.", zone));
  // texte venu de Claude : rendu Markdown en ligne (échappé d'abord), jamais du HTML brut
  const enLigne = (classe, texte) => { const n = el("span", { class: classe }); n.innerHTML = markdownEnLigne(texte); return n; };
  const ligne = t => {
    const contenu = [el("div", { class: "txt-travail" }, enLigne("titre-travail", t.detail || t.id),
      t.besoin && t.besoin !== t.detail ? enLigne("doux question-travail", "Question : " + t.besoin) : null),
      el("div", { class: "meta-travail" }, el("span", { class: "puce etat-" + t.etat }, t.libelle), el("span", { class: "doux" }, depuis(t.maj * 1000)))];
    return travailOuvrable(t) ? el("a", { class: "ligne-travail", href: `#/conversation/${t.session}`, title: t.detail || "" }, ...contenu)
      : el("div", { class: "ligne-travail", title: t.detail || "" }, ...contenu);
  };
  try {
    const { travaux } = await api("/api/travaux");
    if (!travaux.length) { zone.replaceChildren(el("p", { class: "vide" }, "Aucun travail en arrière-plan.")); return; }
    const actifs = travaux.filter(estActif), finis = travaux.filter(t => !actifs.includes(t));
    zone.replaceChildren(...[
      el("h2", { class: "titre-liste" }, `En cours (${actifs.length})`),
      actifs.length ? el("div", { class: "liste-travaux" }, actifs.map(ligne)) : el("p", { class: "vide" }, "Rien ne tourne en ce moment."),
      finis.length ? el("h2", { class: "titre-liste" }, `Terminés récemment (${finis.length})`) : null,
      finis.length ? el("div", { class: "liste-travaux" }, finis.map(ligne)) : null].filter(Boolean));
  } catch (e) { zone.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); }
}

// ---------- Galerie : images envoyées et maquettes ----------
export async function pageGalerie(vue) {
  const zone = el("div", {}, el("p", { class: "vide" }, "Chargement…"));
  vue.replaceChildren(page("Galerie", "Les images que tu m'as envoyées et les maquettes du dashboard.", zone));
  try {
    const g = await api("/api/galerie");
    const images = g.images.length ? el("div", { class: "galerie-images" }, g.images.map(i => el("button", { type: "button", "aria-label": "Agrandir l'image",
      onclick: () => { const d = document.getElementById("visionneuse"); document.getElementById("vis-img").src = i.url; d.showModal(); d.onclick = () => d.close(); } },
      el("img", { src: i.url, alt: "Image envoyée " + depuis(i.le * 1000), loading: "lazy" }))))
      : el("p", { class: "vide" }, "Aucune image envoyée pour l'instant.");
    zone.replaceChildren(el("h2", { style: "font-size:17px" }, "Images"), images,
      el("h2", { style: "font-size:17px;margin-top:24px" }, "Maquettes"),
      el("div", { class: "liste-conv" }, g.maquettes.map(m => el("a", { href: m.url, target: "_blank", rel: "noopener" }, el("b", {}, m.nom), el("span", { class: "doux" }, "ouvrir ↗")))));
  } catch (e) { zone.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); }
}

// ---------- Ce que je retiens : la mémoire de Claude en clair ----------
export async function pageMemoire(vue) {
  const zone = el("div", {}, el("p", { class: "vide" }, "Chargement…"));
  vue.replaceChildren(page("Ce que je retiens", "Ce que Claude garde en mémoire sur toi d'une session à l'autre (lecture seule). Pour corriger, dis-le-moi dans une conversation.", zone));
  try {
    const { souvenirs } = await api("/api/memoire");
    if (!souvenirs.length) { zone.replaceChildren(el("p", { class: "vide" }, "Aucun souvenir enregistré.")); return; }
    const rubriques = [...new Set(souvenirs.map(s => s.rubrique))];
    zone.replaceChildren(...rubriques.map(r => el("section", { style: "margin-bottom:24px" },
      el("h2", { style: "font-size:17px;margin:0 0 10px" }, r),
      souvenirs.filter(s => s.rubrique === r).map(s => {
        const corps = el("div", { class: "reponse", hidden: true });
        corps.innerHTML = markdown(s.texte);  // markdown() échappe tout le HTML d'abord
        const bouton = el("button", { type: "button", class: "souvenir-tete", "aria-expanded": "false" },
          el("b", {}, s.description || s.nom), el("span", { class: "doux" }, depuis(s.modifie * 1000)));
        bouton.addEventListener("click", () => { corps.hidden = !corps.hidden; bouton.setAttribute("aria-expanded", String(!corps.hidden)); });
        return el("div", { class: "carte souvenir" }, bouton, corps);
      }))));
  } catch (e) { zone.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); }
}

// ---------- Claude Code : version, autorisations, hooks (lecture seule ; /status, /permissions, /hooks) ----------
const GROUPES = [["allow", "Autorisé sans demander"], ["ask", "Toujours demander"], ["deny", "Interdit"]];
export async function pageClaudeCode(vue) {
  const zone = el("div", { "aria-live": "polite" }, el("p", { class: "vide" }, "Chargement…"));
  vue.replaceChildren(page("Claude Code", "Tes réglages de Claude Code, comme /status, /permissions et /hooks dans le terminal. Lecture seule : pour changer une règle, demande-le dans une conversation (/update-config), qui te demandera ton accord.", zone));
  try {
    const d = await api("/api/claude-code");
    const liste = (titre, items, vide) => el("section", { class: "carte", style: "margin-bottom:12px" }, el("h3", {}, titre),
      items.length ? el("ul", { class: "liste-regles" }, items.map(i => el("li", {}, el("code", {}, i)))) : el("p", { class: "doux" }, vide));
    zone.replaceChildren(
      el("p", {}, el("b", {}, "Version : "), d.version || "Claude Code introuvable", el("span", { class: "doux" }, ` · réglages dans ${d.dossier}`)),
      ...(d.sources.length ? d.sources.map(s => el("section", { style: "margin:24px 0" },
        el("h2", { style: "font-size:17px;margin:0 0 4px" }, `${s.fichier} — ${s.portee}`),
        el("p", { class: "doux" }, [s.mode && `Mode par défaut : ${s.mode}`, s.modele && `Modèle : ${s.modele}`, s.style && `Style : ${s.style}`,
          s.variables.length && `Variables d'environnement : ${s.variables.join(", ")} (valeurs masquées)`].filter(Boolean).join(" · ") || "Réglages par défaut."),
        ...GROUPES.map(([g, titre]) => liste(`${titre} (${s.regles[g].length})`, s.regles[g], "Aucune règle.")),
        s.dossiers_en_plus.length ? liste("Dossiers autorisés en plus", s.dossiers_en_plus, "") : null,
        el("section", { class: "carte", style: "margin-bottom:12px" }, el("h3", {}, `Hooks — automatismes (${s.hooks.length})`),
          s.hooks.length ? el("ul", { class: "liste-regles" }, s.hooks.map(h => el("li", {}, el("b", {}, h.evenement), h.filtre ? ` · ${h.filtre}` : "", " → ", el("code", {}, h.commande))))
            : el("p", { class: "doux" }, "Aucun hook.")),
        s.plugins_actifs.length ? liste("Plugins activés", s.plugins_actifs, "") : null))
        : [el("p", { class: "vide" }, "Aucun fichier de réglages trouvé : Claude Code utilise ses valeurs par défaut.")]));
  } catch (e) { zone.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); }
}

// ---------- Connecteurs (MCP) et plugins ----------
export async function pageConnecteurs(vue, projet = "") {
  const choix = el("select", { class: "saisie-simple", "aria-label": "Dossier de travail" }, el("option", { value: "" }, "Dossier personnel (~)"));
  const actualiser = el("button", { type: "button", class: "bouton" }, "Actualiser");
  const zone = el("div", { "aria-live": "polite" });
  vue.replaceChildren(page("Connecteurs et plugins",
    "Les outils branchés sur Claude Code. Les connecteurs s'activent dossier par dossier (comme /mcp dans le terminal) ; les plugins valent pour tous tes dossiers. Les changements s'appliquent aux nouvelles conversations.",
    el("div", { class: "ligne-form", style: "margin-bottom:20px" }, el("label", { class: "doux", style: "align-self:center" }, "Réglages valables pour :"), choix, actualiser,
      el("a", { class: "bouton", href: "#/claude-code" }, "Autorisations et hooks →")), zone));

  const occupe = (b, oui) => { b.disabled = oui; b.classList.toggle("en-cours", oui); };
  async function agirMcp(nom, action, bouton) {
    occupe(bouton, true);
    try { await api("/api/connecteurs/mcp", { methode: "POST", corps: { projet, nom, action } });
      toast(action === "reconnecter" ? `${nom} : reconnexion demandée.` : `${nom} ${action === "activer" ? "activé" : "désactivé"}.`); }
    catch (e) { toast(e.message); }
    await charger(true);
  }
  async function basculerPlugin(p, bouton) {
    occupe(bouton, true);
    try { await api("/api/connecteurs/plugins", { methode: "POST", corps: { id: p.id, actif: !p.actif } }); toast(`${p.nom} ${p.actif ? "désactivé" : "activé"}. Effet sur les nouvelles conversations.`); }
    catch (e) { toast(e.message); }
    await charger(true);
  }
  const interrupteur = (on, libelle, action) => {
    const b = el("button", { type: "button", class: "interrupteur", role: "switch", "aria-checked": String(on), "aria-label": libelle });
    b.addEventListener("click", () => action(b));
    return b;
  };
  function carteMcp(m) {
    const claudeAi = m.nom.startsWith("claude.ai ");
    const actions = el("div", { class: "actions-connecteur" },
      ["failed", "needs-auth", "pending"].includes(m.statut) ? el("button", { type: "button", class: "bouton", onclick: e => agirMcp(m.nom, "reconnecter", e.currentTarget) }, "Reconnecter") : null,
      interrupteur(m.statut !== "disabled", `${m.nom} : ${m.statut === "disabled" ? "activer" : "désactiver"}`, b => agirMcp(m.nom, m.statut === "disabled" ? "activer" : "desactiver", b)));
    return el("div", { class: "carte connecteur" + (m.statut === "disabled" ? " eteint" : "") },
      el("div", { class: "tete-connecteur" },
        el("div", { style: "min-width:0" }, el("b", {}, claudeAi ? m.nom.slice(10) : m.nom),
          el("div", { class: "doux petit" }, [claudeAi ? "claude.ai" : m.type, m.portee_libelle, m.nb_outils ? `${m.nb_outils} outil${m.nb_outils > 1 ? "s" : ""}` : ""].filter(Boolean).join(" · "))),
        el("span", { class: "puce statut-" + m.statut }, el("i", { class: "point" }), m.libelle), actions),
      m.erreur ? el("p", { class: "erreur-txt" }, m.erreur) : null,
      m.statut === "needs-auth" ? el("p", { class: "doux petit" }, "Cette connexion demande une autorisation dans le navigateur : lance /mcp dans le terminal Claude Code (une seule fois).") : null,
      m.outils.length ? el("details", { class: "outils-mcp" }, el("summary", {}, "Voir les outils"), el("div", {}, m.outils.map(o => el("code", {}, o)))) : null);
  }
  function cartePlugin(p) {
    return el("div", { class: "carte connecteur" + (p.actif ? "" : " eteint") },
      el("div", { class: "tete-connecteur" },
        el("div", { style: "min-width:0" }, el("b", {}, p.nom), el("div", { class: "doux petit" }, [p.source, p.version ? "v" + p.version : "", p.portee_libelle].filter(Boolean).join(" · "))),
        el("span", { class: "puce statut-" + (p.actif ? "connected" : "disabled") }, el("i", { class: "point" }), p.actif ? "Actif" : "Désactivé"),
        p.modifiable ? el("div", { class: "actions-connecteur" }, interrupteur(p.actif, `${p.nom} : ${p.actif ? "désactiver" : "activer"}`, b => basculerPlugin(p, b)))
          : el("span", { class: "doux petit", title: "Ce plugin se règle là où il est chargé (mod ou compte claude.ai)" }, "réglé ailleurs")));
  }
  let demande = 0;
  async function charger(frais = false) {
    const n = ++demande, pour = projet;
    if (!zone.children.length || frais) zone.replaceChildren(el("p", { class: "vide" }, "Je demande l'état à Claude Code… (quelques secondes, sans quota)"));
    actualiser.disabled = choix.disabled = true;
    try {
      const url = `/api/connecteurs${frais ? "/actualiser" : ""}?projet=${encodeURIComponent(pour)}`;
      const d = await api(url, { methode: frais ? "POST" : "GET" });
      if (n !== demande) return;  // une demande plus récente est en cours : celle-ci est périmée
      choix.replaceChildren(...d.dossiers.map(x => el("option", { value: x.valeur, selected: x.valeur === projet }, x.nom)));
      zone.replaceChildren(...[
        el("h2", { class: "titre-liste" }, `Connecteurs (MCP) · ${d.mcp.filter(m => m.statut === "connected").length} connecté${d.mcp.filter(m => m.statut === "connected").length > 1 ? "s" : ""} sur ${d.mcp.length}`),
        d.erreurs.mcp ? el("p", { class: "erreur-txt" }, d.erreurs.mcp) : null,
        el("div", { class: "liste-connecteurs" }, d.mcp.length ? d.mcp.map(carteMcp) : el("p", { class: "vide" }, "Aucun connecteur.")),
        el("h2", { class: "titre-liste" }, `Plugins · ${d.plugins.length}`),
        d.erreurs.plugins ? el("p", { class: "erreur-txt" }, d.erreurs.plugins) : null,
        el("div", { class: "liste-connecteurs" }, d.plugins.length ? d.plugins.map(cartePlugin) : el("p", { class: "vide" }, "Aucun plugin.")),
        el("p", { class: "doux petit", style: "margin-top:16px" }, "Ajouter un connecteur ou installer un plugin : demande-le à Claude dans une conversation (claude mcp add, /plugin). Rien n'est installé d'ici.")].filter(Boolean));
    } catch (e) { if (n === demande) zone.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); }
    finally { if (n === demande) actualiser.disabled = choix.disabled = false; }
  }
  choix.addEventListener("change", () => { projet = choix.value; charger(false); });
  actualiser.addEventListener("click", () => charger(true));
  await charger();
}
