// Pages du menu : Historique, Projets, À faire, Agenda, Réglages.
import { api, el, ic, toast, libJour, heure, depuis } from "./outils.js";
import { etatApp } from "./etat.js";
import { ligneTache, boutonParler } from "./accueil.js";
import { selecteurTeinte, selecteurMode } from "./teintes.js";
import { reglageNotifications } from "./notifications.js";
import { boutonEpingle, ordreActuel, ordreDefaut, enregistrerOrdre, libelleRoute } from "./menu.js";

const page = (titre, sous, ...contenu) => el("div", { class: "page" },
  el("div", { class: "haut" }, el("div", {}, el("h1", {}, titre), sous ? el("p", {}, sous) : null)), ...contenu);

const court = chemin => (chemin || "").replace(/^\/Users\/[^/]+/, "~") || "~";
const sansAccents = t => (t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

// Pastille d'état d'une session (vide si fermée)
export function pastilleEtat(etat) {
  if (!etat) return null;
  return el("span", { class: "puce etat-" + etat.statut, title: etat.origine + (etat.arriere_plan ? " · arrière-plan" : "") }, el("i", { class: "point" }), etat.libelle);
}

export async function pageHistorique(vue) {
  const liste = el("div", { class: "liste-conv historique" }, el("p", { class: "vide" }, "Chargement…"));
  const champ = el("input", { class: "saisie-simple recherche", type: "search", placeholder: "Chercher un titre, un dossier, un projet…  (Entrée : chercher aussi dans les messages)",
    "aria-label": "Chercher une conversation", maxlength: "100" });
  const FILTRES = [["toutes", "Toutes"], ["ouvertes", "Ouvertes"], ["attendent", "T'attendent"]];
  let filtre = "toutes", conversations = [], dansMessages = null;  // dansMessages : ids trouvés dans le contenu
  const boutons = FILTRES.map(([v, nom]) => el("button", { type: "button", class: "puce filtre", "aria-pressed": String(v === filtre),
    onclick: () => { filtre = v; boutons.forEach(b => b.setAttribute("aria-pressed", String(b.dataset.v === v))); dessiner(); } }, nom));
  boutons.forEach((b, i) => { b.dataset.v = FILTRES[i][0]; });
  const resume = el("p", { class: "doux", "aria-live": "polite" });
  vue.replaceChildren(page("Historique", "Tes conversations Claude Code, y compris celles du terminal. L'état est mis à jour en direct.",
    el("div", { class: "barre-historique" }, champ, el("div", { class: "filtres", role: "group", "aria-label": "Filtrer" }, boutons)), resume, liste));

  function ligne(c) {
    const meta = [court(c.cwd), c.projet ? "Projet " + c.projet.replace(/_/g, " ") : "", c.branche && c.branche !== "HEAD" ? "⎇ " + c.branche : "",
      c.etat?.origine || ""].filter(Boolean).join(" · ");
    return el("div", { class: "ligne-histo", "data-id": c.id }, el("a", { href: `#/conversation/${c.id}`, class: "lien-histo" },
      el("div", { class: "txt-histo" },
        el("div", { class: "titre-histo" }, el("b", {}, c.titre), dansMessages?.has(c.id) && !correspond(c) ? el("span", { class: "puce" }, "dans les messages") : null),
        c.premier && c.premier !== c.titre ? el("span", { class: "doux premier" }, c.premier) : null,
        el("small", { class: "doux" }, meta)),
      el("div", { class: "meta-histo" }, pastilleEtat(c.etat), el("span", { class: "doux" }, depuis(c.maj)))),
      el("div", { class: "actions-histo" }, boutonEpingle("conversation", c.id, c.titre),
        el("a", { class: "mini", href: `#/cote/${etatApp.derniereConversation && etatApp.derniereConversation !== c.id ? etatApp.derniereConversation : "nouvelle"}/${c.id}`,
          title: "Ouvrir à côté d'une autre conversation", "aria-label": "Ouvrir à côté : " + c.titre }, ic("cote"))));
  }
  const correspond = c => { const q = sansAccents(champ.value.trim()); return !q || sansAccents([c.titre, c.cwd, c.projet, c.premier, c.branche].join(" ")).includes(q); };
  function dessiner() {
    const visibles = conversations.filter(c => (correspond(c) || dansMessages?.has(c.id))
      && (filtre === "toutes" || (filtre === "ouvertes" && c.etat) || (filtre === "attendent" && ["accord", "attend"].includes(c.etat?.statut))));
    const attendent = conversations.filter(c => ["accord", "attend"].includes(c.etat?.statut)).length;
    resume.textContent = `${visibles.length} conversation${visibles.length > 1 ? "s" : ""}` + (attendent ? ` · ${attendent} t'attend${attendent > 1 ? "ent" : ""}` : "");
    liste.replaceChildren(...(visibles.length ? visibles.map(ligne) : [el("p", { class: "vide" }, champ.value.trim() ? "Rien trouvé. Appuie sur Entrée pour chercher aussi dans les messages." : "Aucune conversation.")]));
  }
  champ.addEventListener("input", () => { dansMessages = null; dessiner(); });
  champ.addEventListener("keydown", async e => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    const q = champ.value.trim(); if (q.length < 2) return;
    resume.textContent = "Recherche dans les messages…";
    try {
      const r = await api(`/api/conversations/recherche?q=${encodeURIComponent(q)}`);
      dansMessages = new Set(r.ids); dessiner();
      if (!r.complete) resume.textContent += " · recherche partielle (certaines conversations trop longues ou introuvables)";
    }
    catch (err) { toast(err.message); dessiner(); }
  });
  try {
    conversations = (await api("/api/conversations?details=true&limite=150")).conversations;
    dessiner(); champ.focus();
  } catch (e) { liste.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); return; }
  // état en direct : toutes les 5 s tant que la page est affichée
  const minuteur = setInterval(async () => {
    if (!liste.isConnected) { clearInterval(minuteur); return; }
    if (document.hidden) return;
    try {
      const { etats } = await api("/api/conversations/etats");
      let change = false;
      conversations.forEach(c => { const n = etats[c.id] || null; if (JSON.stringify(n) !== JSON.stringify(c.etat)) { c.etat = n; change = true; } });
      if (change) dessiner();
    } catch { /* serveur momentanément injoignable : on réessaie au tour suivant */ }
  }, 5000);
}

export async function pageProjets(vue) {
  const grille = el("div", { class: "grille-projets" }, el("p", { class: "vide" }, "Chargement…"));
  vue.replaceChildren(page("Projets", "Lu dans ton CLAUDE.md et tes notes de session (lecture seule).", grille));
  try {
    const { projets } = await api("/api/projets");
    grille.replaceChildren(...(projets.length ? projets.map(p => el("div", { class: "carte" },
      el("div", { style: "display:flex;justify-content:space-between;gap:8px;align-items:center" },
        el("a", { href: `#/projet/${encodeURIComponent(p.nom)}`, class: "titre-projet" }, el("b", {}, p.nom.replace(/_/g, " "))),
        el("span", { style: "display:flex;gap:4px;align-items:center" }, el("span", { class: "puce" }, p.statut), boutonEpingle("projet", p.nom, p.nom.replace(/_/g, " ")))),
      p.detail ? el("p", { class: "doux" }, "Reste : " + p.detail) : null,
      el("p", { class: "doux" }, el("code", {}, p.emplacement)),
      p.derniere_note ? el("p", { class: "doux" }, `Dernière note : ${p.derniere_note.titre} (${p.derniere_note.date})`) : null,
      p.dossier ? el("a", { class: "bouton", href: `#/nouvelle/${encodeURIComponent(p.nom)}` }, "Nouvelle conversation dans ce projet") : null))
      : [el("p", { class: "vide" }, "Aucun projet trouvé dans le tableau « Mes projets actifs ».")]));
  } catch (e) { grille.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); }
}

// Page d'un projet : sa fiche, ses conversations, et de quoi en démarrer une.
export async function pageProjet(vue, nom) {
  const zone = el("div", {}, el("p", { class: "vide" }, "Chargement…"));
  vue.replaceChildren(zone);
  try {
    const [{ projets }, { conversations }] = await Promise.all([api("/api/projets"), api("/api/conversations?details=true&limite=300")]);
    const p = projets.find(x => x.nom === nom);
    if (!p) { zone.replaceChildren(page("Projet introuvable", `« ${nom} » n'est plus dans le tableau « Mes projets actifs ».`)); return; }
    const convs = conversations.filter(c => c.projet === nom);
    // conversations lancées ailleurs (souvent depuis ~) dont le titre ou le 1er message cite le projet
    const dossier = (p.dossier || "").split("/").filter(Boolean).pop() || "";
    const cles = [nom, nom.replace(/_/g, " "), nom.replace(/_/g, "-"), dossier.length > 3 && dossier !== ".claude" ? dossier : ""].filter(Boolean).map(sansAccents);
    const parlent = conversations.filter(c => c.projet !== nom && cles.some(k => sansAccents(c.titre + " " + (c.premier || "")).includes(k)));
    const ligneConv = c => el("a", { href: `#/conversation/${c.id}` },
      el("b", {}, c.titre), el("span", { style: "display:flex;gap:8px;align-items:center;flex:none" }, pastilleEtat(c.etat), el("span", { class: "doux" }, depuis(c.maj))));
    zone.replaceChildren(el("div", { class: "page" },
      el("div", { class: "haut" }, el("div", {}, el("h1", {}, p.nom.replace(/_/g, " ")), el("p", {}, el("span", { class: "puce" }, p.statut), " ", el("code", {}, p.emplacement))),
        el("div", { style: "display:flex;gap:8px;align-items:center" }, boutonEpingle("projet", p.nom, p.nom.replace(/_/g, " "), "bouton epingle-btn"),
          p.dossier ? el("a", { class: "bouton prim", href: `#/nouvelle/${encodeURIComponent(p.nom)}` }, "Nouvelle conversation ici") : null)),
      p.detail ? el("section", { class: "carte", style: "margin-bottom:16px" }, el("h2", { style: "margin:0 0 6px;font-size:17px" }, "Reste à faire"), el("p", {}, p.detail)) : null,
      p.derniere_note ? el("p", { class: "doux" }, `Dernière note de session : ${p.derniere_note.titre} (${p.derniere_note.date})`) : null,
      el("h2", { class: "titre-liste" }, `Conversations dans ce projet (${convs.length})`),
      convs.length ? el("div", { class: "liste-conv" }, convs.map(ligneConv))
        : el("p", { class: "vide" }, p.dossier ? "Aucune conversation lancée dans le dossier de ce projet." : "Ce projet n'a pas de dossier sur ce Mac."),
      parlent.length ? el("h2", { class: "titre-liste" }, `Conversations qui en parlent (${parlent.length})`) : null,
      parlent.length ? el("p", { class: "doux" }, "Lancées ailleurs, mais leur titre ou leur premier message cite ce projet.") : null,
      parlent.length ? el("div", { class: "liste-conv" }, parlent.slice(0, 30).map(ligneConv)) : null));
  } catch (e) { zone.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); }
}

// Réglage : ordre du menu, au clavier (le glisser-déposer marche aussi directement dans le menu)
function reglageMenu() {
  const liste = el("ol", { class: "ordre-menu" });
  const dessiner = () => {
    const ordre = ordreActuel();
    liste.replaceChildren(...ordre.map((r, i) => el("li", {}, el("span", {}, libelleRoute(r)),
      el("span", { class: "fleches" },
        el("button", { type: "button", class: "mini", "aria-label": `Monter ${libelleRoute(r)}`, disabled: i === 0, onclick: () => deplacer(i, -1) }, "↑"),
        el("button", { type: "button", class: "mini", "aria-label": `Descendre ${libelleRoute(r)}`, disabled: i === ordre.length - 1, onclick: () => deplacer(i, 1) }, "↓")))));
  };
  const deplacer = async (i, d) => {
    const o = ordreActuel(); [o[i], o[i + d]] = [o[i + d], o[i]];
    await enregistrerOrdre(o); dessiner();
    const [haut, bas] = liste.children[i + d]?.querySelectorAll("button") || [];
    ((d < 0 ? haut : bas)?.disabled ? (d < 0 ? bas : haut) : (d < 0 ? haut : bas))?.focus();
  };
  dessiner();
  return el("section", { class: "carte reglage" }, el("h2", {}, "Ordre du menu"),
    el("p", { class: "doux" }, "Glisse une entrée du menu pour la déplacer, ou utilise les flèches ici."), liste,
    el("button", { type: "button", class: "bouton", onclick: async () => { await enregistrerOrdre(ordreDefaut()); dessiner(); toast("Ordre d'origine rétabli."); } }, "Rétablir l'ordre d'origine"));
}

const ORDRE_PRIO = { haute: 0, moyenne: 1, basse: 2 };
const options = (liste, valeur) => liste.map(([v, nom]) => el("option", { value: v, selected: v === valeur }, nom));
const SECTIONS = [["Pro", "Pro"], ["Perso", "Perso"]];
const PRIOS = [["haute", "Haute"], ["moyenne", "Moyenne"], ["basse", "Basse"]];

export async function pageTaches(vue) {
  const zones = el("div");
  const champ = el("input", { class: "saisie-simple", placeholder: "Nouvelle tâche…", maxlength: "300", "aria-label": "Nouvelle tâche", style: "flex:1;min-width:220px" });
  const section = el("select", { class: "saisie-simple", "aria-label": "Section" }, options(SECTIONS, "Perso"));
  const prio = el("select", { class: "saisie-simple", "aria-label": "Priorité" }, options(PRIOS, "moyenne"));
  const echeance = el("input", { class: "saisie-simple", type: "date", "aria-label": "Échéance (facultative)", title: "Échéance (facultative)" });
  const form = el("form", { class: "ligne-form", style: "margin-bottom:16px;flex-wrap:wrap" }, champ, section, prio, echeance, el("button", { class: "bouton prim", type: "submit" }, "Ajouter"));
  const filtre = el("input", { class: "saisie-simple", type: "search", placeholder: "Filtrer les tâches…", "aria-label": "Filtrer les tâches", style: "flex:1" });
  vue.replaceChildren(page("À faire", "Fichier ~/todo/taches.md — tu peux aussi le modifier à la main. Le bouton bulle ouvre une conversation à partir d'une tâche.",
    form, el("div", { class: "ligne-form", style: "margin-bottom:20px" }, filtre), zones));
  let donnees = null;
  const enEdition = new Set(), focusFait = new Set();

  function editeur(x) {
    const t = el("input", { class: "saisie-simple", value: x.texte, maxlength: "300", "aria-label": "Texte de la tâche", style: "flex:1;min-width:200px" });
    const s = el("select", { class: "saisie-simple", "aria-label": "Section" }, options(SECTIONS, x.section));
    const p = el("select", { class: "saisie-simple", "aria-label": "Priorité" }, options(PRIOS, x.priorite));
    const d = el("input", { class: "saisie-simple", type: "date", value: x.echeance || "", "aria-label": "Échéance" });
    const f = el("form", { class: "ligne-form edition-tache" }, t, s, p, d, el("button", { class: "bouton prim", type: "submit" }, "Enregistrer"),
      el("button", { class: "bouton", type: "button", onclick: () => { enEdition.delete(x.id); dessiner(); } }, "Annuler"));
    f.addEventListener("submit", async e => {
      e.preventDefault();
      try { await api(`/api/taches/${x.id}`, { methode: "PUT", corps: { texte: t.value, section: s.value, priorite: p.value, echeance: d.value } }); }
      catch (err) {
        toast(err.message);
        if (err.statut !== 409) return;  // erreur de saisie : l'éditeur reste ouvert avec ce que tu as tapé
        toast("Ta modification n'a pas été enregistrée : la tâche avait changé ailleurs. Copie ton texte si besoin."); return;
      }
      enEdition.delete(x.id); recharger();
    });
    f.addEventListener("keydown", e => { if (e.key === "Escape") { enEdition.delete(x.id); dessiner(); } });
    if (!focusFait.has(x.id)) { focusFait.add(x.id); setTimeout(() => t.focus(), 0); }  // pas de vol du focus à chaque redessin
    return f;
  }
  function ligne(x) {
    if (enEdition.has(x.id)) return editeur(x);
    const l = ligneTache(x, recharger);
    l.append(
      el("button", { class: "mini", type: "button", title: "Modifier", "aria-label": "Modifier " + x.texte, onclick: () => { enEdition.add(x.id); focusFait.delete(x.id); dessiner(); } }, "✎"),
      el("button", { class: "mini", type: "button", title: "Supprimer", "aria-label": "Supprimer " + x.texte, onclick: async () => {
        if (!confirm(`Supprimer « ${x.texte} » ?`)) return;
        try { await api(`/api/taches/${x.id}`, { methode: "DELETE" }); } catch (e) { toast(e.message); }
        recharger(); } }, "✕"));
    l.querySelector(".txt").addEventListener("dblclick", () => { enEdition.add(x.id); focusFait.delete(x.id); dessiner(); });
    return l;
  }
  const tri = (a, b) => ORDRE_PRIO[a.priorite] - ORDRE_PRIO[b.priorite] || (a.echeance || "9999").localeCompare(b.echeance || "9999");
  function dessiner() {
    if (!donnees) return;
    const q = sansAccents(filtre.value.trim());
    const garde = x => !q || sansAccents(x.texte).includes(q);
    const blocs = ["Pro", "Perso"].map(s => {
      const toutes = donnees.taches.filter(x => x.section === s && garde(x));
      const ouvertes = toutes.filter(x => !x.fait).sort(tri), faites = toutes.filter(x => x.fait);
      return el("div", { class: "carte", style: "margin-bottom:16px" }, el("h2", { style: "margin:0 0 8px;font-size:17px" }, `${s} `, el("span", { class: "doux" }, String(ouvertes.length))),
        ouvertes.length ? ouvertes.map(ligne) : el("p", { class: "vide" }, q ? "Rien ne correspond." : "Rien ici."),
        faites.length ? el("details", { class: "faites" }, el("summary", {}, `Terminées (${faites.length})`), faites.map(ligne)) : null);
    });
    const ice = donnees.ice.filter(i => garde({ texte: i.titre }));
    if (ice.length) blocs.push(el("div", { class: "carte" }, el("h2", { style: "margin:0 0 8px;font-size:17px" }, "File ICE (skill /to-do, lecture seule)"),
      ice.map(i => el("div", { class: "tache" }, el("span", { class: "puce" }, "ICE " + i.score), el("span", { class: "txt", title: i.titre }, i.titre),
        boutonParler({ texte: i.titre, score: i.score })))));
    zones.replaceChildren(...blocs);
  }
  async function recharger() {
    try { donnees = await api("/api/taches"); etatApp.majCompteurs(donnees); dessiner(); }
    catch (e) { zones.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); }
  }
  filtre.addEventListener("input", dessiner);
  form.addEventListener("submit", async e => {
    e.preventDefault();
    if (!champ.value.trim()) return;
    try { await api("/api/taches", { methode: "POST", corps: { texte: champ.value, section: section.value, priorite: prio.value, echeance: echeance.value } }); champ.value = ""; echeance.value = ""; }
    catch (err) { toast(err.message); }
    recharger();
  });
  await recharger();
}

export async function pageReglages(vue) {
  const r = etatApp.reglages;
  const lien = el("input", { class: "saisie-simple", type: "url", placeholder: "https://calendar.google.com/calendar/ical/…/basic.ics", "aria-label": "Adresse secrète iCal" });
  const etatLien = el("p", { class: "doux" }, r.ical_configure ? "✓ Agenda configuré. Le lien est gardé sur ton Mac seulement." : "Agenda non configuré.");
  const formLien = el("form", { class: "ligne-form" }, lien, el("button", { class: "bouton prim", type: "submit" }, "Enregistrer"),
    r.ical_configure ? el("button", { class: "bouton", type: "button", onclick: async () => {
      if (!confirm("Oublier le lien de l'agenda ?")) return;
      await api("/api/agenda/lien", { methode: "DELETE" }); r.ical_configure = false; pageReglages(vue); } }, "Oublier") : null);
  formLien.addEventListener("submit", async e => {
    e.preventDefault(); etatLien.textContent = "Vérification…";
    try { const x = await api("/api/agenda/lien", { methode: "PUT", corps: { url: lien.value } }); r.ical_configure = true; lien.value = "";
      etatLien.textContent = `✓ Agenda configuré : ${x.nombre} événement(s) sur 3 jours.`; }
    catch (err) { etatLien.textContent = err.message; }
  });
  const ecriture = el("input", { type: "checkbox", id: "ecriture", checked: !!r.agenda_ecriture_validee });
  ecriture.addEventListener("change", async () => {
    try { await api("/api/reglages/agenda_ecriture_validee", { methode: "PUT", corps: { valeur: ecriture.checked } }); r.agenda_ecriture_validee = ecriture.checked; toast(ecriture.checked ? "Ajout à l'agenda activé." : "Ajout à l'agenda désactivé."); }
    catch (e) { toast(e.message); ecriture.checked = !ecriture.checked; }
  });
  const prenom = el("input", { class: "saisie-simple", type: "text", maxlength: "30", value: r.prenom || "", placeholder: "Ex. Alex", "aria-label": "Ton prénom", autocomplete: "given-name" });
  const formPrenom = el("form", { class: "ligne-form" }, prenom, el("button", { class: "bouton prim", type: "submit" }, "Enregistrer"));
  formPrenom.addEventListener("submit", async e => {
    e.preventDefault();
    try { await api("/api/reglages/prenom", { methode: "PUT", corps: { valeur: prenom.value } }); r.prenom = prenom.value.trim(); toast(r.prenom ? `Bonjour ${r.prenom} !` : "Prénom effacé."); }
    catch (err) { toast(err.message); }
  });
  vue.replaceChildren(page("Réglages", null,
    el("section", { class: "carte reglage" }, el("h2", {}, "Ton prénom"), el("p", { class: "doux" }, "Affiché dans la salutation de l'accueil."), formPrenom),
    el("section", { class: "carte reglage" }, el("h2", {}, "Apparence"), el("p", { class: "doux" }, "Auto suit le mode clair ou sombre de ton Mac."), el("div", { class: "actions" }, selecteurMode(), selecteurTeinte())),
    reglageNotifications(),
    reglageMenu(),
    el("section", { class: "carte reglage" }, el("h2", {}, "Agenda (lecture)"),
      el("p", { class: "doux" }, "Google Agenda → ⚙ Paramètres → clique sur ton agenda à gauche → « Adresse secrète au format iCal ». Copie-la ici."),
      formLien, etatLien),
    el("section", { class: "carte reglage" }, el("h2", {}, "Agenda (ajout de rendez-vous)"),
      el("p", { class: "doux" }, "L'action rapide peut créer un rendez-vous par ton connecteur Google Agenda, toujours après ton clic sur « Ajouter ». Cette fonction n'a pas encore été testée avec toi : fais un premier essai ensemble, puis active-la."),
      el("label", { style: "display:flex;gap:8px;align-items:center" }, ecriture, "J'ai testé l'ajout avec Claude : activer l'ajout direct à l'agenda")),
    el("section", { class: "carte reglage" }, el("h2", {}, "Où sont mes données ?"),
      el("p", { class: "doux" }, "Réglages et images : ~/.dashboard-claude · Tâches : ~/todo/taches.md · Conversations : celles de Claude Code (~/.claude/projects). Rien ne sort de ton Mac, à part tes échanges avec Claude et la lecture de ton agenda Google."))));
}
