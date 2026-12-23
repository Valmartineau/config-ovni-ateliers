// Page Agenda : vues Jour, Semaine, Mois et Liste, navigation, détail d'un rendez-vous (lecture seule).
import { api, el, ic, heure, lire, ecrire, auj } from "./outils.js";

const VUES = [["jour", "Jour", "j"], ["semaine", "Semaine", "s"], ["mois", "Mois", "m"], ["liste", "Liste", "l"]];
const HAUTEUR_HEURE = 48;     // px par heure dans les grilles Jour et Semaine
const JOURS_COURTS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."];

const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const minuit = d => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const ajouter = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
const lundi = d => ajouter(minuit(d), -((d.getDay() + 6) % 7));
const memeJour = (a, b) => a.toDateString() === b.toDateString();
const majuscule = t => t ? t[0].toUpperCase() + t.slice(1) : t;
const duree = (d, f) => { const m = Math.round((f - d) / 60000); return m >= 60 ? `${Math.floor(m / 60)} h${m % 60 ? " " + String(m % 60).padStart(2, "0") : ""}` : `${m} min`; };

// Couleur stable par titre (l'agenda iCal ne transmet pas de couleur) : 6 teintes douces
const TEINTES = ["#5b8def", "#e0a03a", "#5fb37a", "#c76bd8", "#e06a5f", "#3fb3b3"];
const couleur = titre => { let h = 0; for (const c of titre || "") h = (h * 31 + c.charCodeAt(0)) >>> 0; return TEINTES[h % TEINTES.length]; };

function fenetre(vue, ref) {
  if (vue === "jour") return { debut: minuit(ref), jours: 1 };
  if (vue === "semaine") return { debut: lundi(ref), jours: 7 };
  if (vue === "mois") return { debut: lundi(new Date(ref.getFullYear(), ref.getMonth(), 1)), jours: 42 };
  return { debut: minuit(ref), jours: 30 };
}

function titreFenetre(vue, ref, debut) {
  if (vue === "jour") return majuscule(ref.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" }));
  if (vue === "mois") return majuscule(ref.toLocaleDateString("fr-FR", { month: "long", year: "numeric" }));
  if (vue === "semaine") {
    const fin = ajouter(debut, 6);
    return `Semaine du ${debut.getDate()}${debut.getMonth() !== fin.getMonth() ? " " + debut.toLocaleDateString("fr-FR", { month: "long" }) : ""} au ${fin.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })}`;
  }
  return `30 jours à partir du ${debut.toLocaleDateString("fr-FR", { day: "numeric", month: "long" })}`;
}

// ---------- détail d'un rendez-vous ----------
function detail(e) {
  const d = new Date(e.debut), f = new Date(e.fin);
  const quand = e.journee ? majuscule(d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" })) + " · journée entière"
    : `${majuscule(d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }))} · ${heure(d)} – ${heure(f)} (${duree(d, f)})`;
  const fermer = el("button", { type: "button", class: "mini", "aria-label": "Fermer" }, "✕");
  const boite = el("dialog", { class: "detail-rdv", "aria-label": e.titre },
    el("div", { class: "tete-rdv" }, el("i", { style: `background:${couleur(e.titre)}` }), el("h2", {}, e.titre), fermer),
    el("p", { class: "doux" }, quand),
    e.lieu ? el("p", {}, "📍 ", el("a", { href: "https://maps.apple.com/?q=" + encodeURIComponent(e.lieu), target: "_blank", rel: "noopener noreferrer" }, e.lieu)) : null,
    e.description ? el("p", { class: "description-rdv" }, e.description) : null);
  fermer.addEventListener("click", () => boite.close());
  boite.addEventListener("click", ev => { if (ev.target === boite) boite.close(); });
  boite.addEventListener("close", () => boite.remove());
  document.body.append(boite);
  boite.showModal();
}

const pastille = (e, extra = "") => el("button", { type: "button", class: "ev " + extra, style: `--c:${couleur(e.titre)}`,
  title: `${e.journee ? "Journée" : heure(new Date(e.debut)) + " – " + heure(new Date(e.fin))} · ${e.titre}${e.lieu ? " · " + e.lieu : ""}`,
  onclick: () => detail(e) },
  e.journee ? null : el("span", { class: "h" }, heure(new Date(e.debut))), el("span", { class: "t" }, e.titre));

// ---------- grille horaire (Jour / Semaine) ----------
// Événements qui se chevauchent : côte à côte (colonnes attribuées dans chaque groupe qui se recouvre).
function placer(evs) {
  const tries = [...evs].sort((a, b) => a.d - b.d || b.f - a.f);
  let groupe = [], finGroupe = 0;
  const fermer = () => { const n = Math.max(...groupe.map(x => x.col)) + 1; groupe.forEach(x => { x.n = n; }); groupe = []; };
  for (const e of tries) {
    if (groupe.length && e.d >= finGroupe) fermer();
    const prises = new Set(groupe.filter(x => x.f > e.d).map(x => x.col));
    e.col = 0; while (prises.has(e.col)) e.col++;
    groupe.push(e); finGroupe = Math.max(finGroupe, e.f);
  }
  if (groupe.length) fermer();
  return tries;
}

function grilleHoraire(jours, evenements) {
  const maintenant = auj();
  const entetes = el("div", { class: "ag-entetes", style: `grid-template-columns:56px repeat(${jours.length},1fr)` }, el("div"),
    jours.map(j => el("div", { class: "ag-entete" + (memeJour(j, maintenant) ? " auj" : "") },
      el("span", {}, JOURS_COURTS[(j.getDay() + 6) % 7]), el("b", {}, String(j.getDate())))));
  const journee = el("div", { class: "ag-journee", style: `grid-template-columns:56px repeat(${jours.length},1fr)` }, el("div", { class: "doux" }, "journée"),
    jours.map(j => el("div", {}, evenements.filter(e => e.journee && memeJour(new Date(e.debut), j)).map(e => pastille(e, "plein")))));
  const heures = el("div", { class: "ag-heures" }, Array.from({ length: 24 }, (_, h) => el("div", { style: `height:${HAUTEUR_HEURE}px` }, h ? `${String(h).padStart(2, "0")}:00` : "")));
  const colonnes = jours.map(j => {
    const debutJour = minuit(j), finJour = ajouter(debutJour, 1);
    const col = el("div", { class: "ag-col" + (memeJour(j, maintenant) ? " auj" : "") });
    const evs = evenements.filter(e => !e.journee && new Date(e.debut) < finJour && new Date(e.fin) > debutJour)
      .map(e => ({ e, d: Math.max(new Date(e.debut), debutJour), f: Math.min(Math.max(new Date(e.fin), new Date(e.debut).getTime() + 15 * 60000), finJour) }));
    placer(evs).forEach(x => {
      // heure d'horloge, pas temps écoulé depuis minuit : juste aussi les jours de changement d'heure
      const deb = new Date(x.d), minutes = (+deb === +debutJour ? 0 : deb.getHours() * 60 + deb.getMinutes());
      const haut = minutes / 60 * HAUTEUR_HEURE, h = Math.max((x.f - x.d) / 36e5 * HAUTEUR_HEURE, 18);
      const b = pastille(x.e, "bloc" + (new Date(x.e.fin) < maintenant ? " passe" : ""));
      b.style.cssText += `;top:${haut}px;height:${h - 2}px;left:calc(${(100 / x.n) * x.col}% + 2px);width:calc(${100 / x.n}% - 4px)`;
      if (h > 34 && x.e.lieu) b.append(el("span", { class: "l" }, x.e.lieu));
      col.append(b);
    });
    if (memeJour(j, maintenant)) {
      const m = maintenant.getHours() * 60 + maintenant.getMinutes();
      col.append(el("div", { class: "ag-maintenant", style: `top:${m / 60 * HAUTEUR_HEURE}px`, "aria-hidden": "true" }));
    }
    return col;
  });
  const corps = el("div", { class: "ag-corps" }, el("div", { class: "ag-grille", style: `grid-template-columns:56px repeat(${jours.length},1fr);height:${24 * HAUTEUR_HEURE}px` }, heures, colonnes));
  // ouvrir sur la journée utile (7 h, ou une heure avant l'heure actuelle si on regarde aujourd'hui)
  requestAnimationFrame(() => { corps.scrollTop = (jours.some(j => memeJour(j, maintenant)) ? Math.min(Math.max(maintenant.getHours() - 1, 7), 16) : 7) * HAUTEUR_HEURE; });
  return el("div", { class: "ag-horaire" }, entetes, journee, corps);
}

// ---------- mois ----------
function grilleMois(ref, debut, evenements, allerAuJour) {
  const maintenant = auj();
  const cases = Array.from({ length: 42 }, (_, i) => {
    const j = ajouter(debut, i);
    const evs = evenements.filter(e => memeJour(new Date(e.debut), j));
    const hors = j.getMonth() !== ref.getMonth();
    return el("div", { class: "ag-case" + (hors ? " hors" : "") + (memeJour(j, maintenant) ? " auj" : "") },
      el("button", { type: "button", class: "num", "aria-label": "Voir le " + j.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }), onclick: () => allerAuJour(j) }, String(j.getDate())),
      evs.slice(0, 3).map(e => pastille(e, e.journee ? "plein" : "")),
      evs.length > 3 ? el("button", { type: "button", class: "plus", onclick: () => allerAuJour(j) }, `+ ${evs.length - 3} autre${evs.length > 4 ? "s" : ""}`) : null);
  });
  return el("div", { class: "ag-mois" }, JOURS_COURTS.map(n => el("div", { class: "ag-jour-sem" }, n)), cases);
}

// ---------- liste ----------
function liste(evenements) {
  const parJour = new Map();
  evenements.forEach(e => { const d = new Date(e.debut), k = d.toDateString(); if (!parJour.has(k)) parJour.set(k, [d, []]); parJour.get(k)[1].push(e); });
  if (!parJour.size) return el("p", { class: "vide" }, "Rien de prévu sur cette période.");
  return el("div", { class: "ag-liste" }, [...parJour.values()].map(([d, evs]) => el("div", { class: "carte", style: "margin-bottom:12px" },
    el("h2", { style: "margin:0 0 8px;font-size:17px" + (memeJour(d, auj()) ? ";color:var(--ambre)" : "") }, majuscule(d.toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }))),
    evs.map(e => { const a = new Date(e.debut), f = new Date(e.fin);
      return el("button", { type: "button", class: "rdv ligne-rdv", onclick: () => detail(e) },
        el("span", { class: "h" }, e.journee ? "Jour" : heure(a)), el("i", { style: `background:${couleur(e.titre)}` }),
        el("div", {}, el("b", {}, e.titre), el("small", {}, [e.journee ? "" : `${heure(a)} – ${heure(f)} · ${duree(a, f)}`, e.lieu].filter(Boolean).join(" · ")))); }))));
}

// ---------- page ----------
export async function pageAgenda(vue) {
  let mode = lire("agenda_vue", "semaine"), ref = auj();
  if (!VUES.some(([v]) => v === mode)) mode = "semaine";
  const titre = el("h1", { class: "ag-titre" });
  const zone = el("div", { class: "ag-zone" }, el("p", { class: "vide" }, "Chargement…"));
  const boutonsVue = VUES.map(([v, nom, touche]) => el("button", { type: "button", class: "puce filtre", "aria-pressed": String(v === mode), title: `${nom} (touche ${touche.toUpperCase()})`,
    onclick: () => { mode = v; ecrire("agenda_vue", v); dessiner(); } }, nom));
  const deplacer = n => { ref = mode === "jour" ? ajouter(ref, n) : mode === "semaine" ? ajouter(ref, 7 * n) : mode === "mois" ? new Date(ref.getFullYear(), ref.getMonth() + n, 1) : ajouter(ref, 30 * n); dessiner(); };
  const barre = el("div", { class: "ag-barre" },
    el("div", { class: "ag-nav" },
      el("button", { type: "button", class: "mini", "aria-label": "Période précédente", title: "Précédent (←)", onclick: () => deplacer(-1) }, ic("chev", "ic retourne")),
      el("button", { type: "button", class: "bouton", onclick: () => { ref = auj(); dessiner(); }, title: "Aujourd'hui (T)" }, "Aujourd'hui"),
      el("button", { type: "button", class: "mini", "aria-label": "Période suivante", title: "Suivant (→)", onclick: () => deplacer(1) }, ic("chev"))),
    titre, el("div", { class: "filtres", role: "group", "aria-label": "Vue" }, boutonsVue));
  const conteneur = el("div", { class: "page page-agenda" }, barre, zone,
    el("p", { class: "doux aide-agenda" }, "Lu dans ton Google Agenda (mis à jour toutes les 10 min). ← → pour naviguer, T pour aujourd'hui, J S M L pour changer de vue."));
  vue.replaceChildren(conteneur);

  let demande = 0;
  async function dessiner() {
    const n = ++demande;
    boutonsVue.forEach((b, i) => b.setAttribute("aria-pressed", String(VUES[i][0] === mode)));
    const { debut, jours } = fenetre(mode, ref);
    titre.textContent = titreFenetre(mode, ref, debut);
    let a;
    try { a = await api(`/api/agenda?debut=${iso(debut)}&jours=${jours}`); }
    catch (e) { if (n === demande) zone.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); return; }
    if (n !== demande) return;  // une navigation plus récente a eu lieu
    if (!a.configure) { zone.replaceChildren(el("p", { class: "doux" }, "Agenda non configuré. "), el("a", { class: "bouton", href: "#/reglages" }, "Ouvrir les réglages")); return; }
    if (a.erreur) { zone.replaceChildren(el("p", { class: "erreur-txt" }, a.erreur)); return; }
    const evs = a.evenements;
    if (mode === "jour") zone.replaceChildren(grilleHoraire([debut], evs));
    else if (mode === "semaine") zone.replaceChildren(grilleHoraire(Array.from({ length: 7 }, (_, i) => ajouter(debut, i)), evs));
    else if (mode === "mois") zone.replaceChildren(grilleMois(ref, debut, evs, j => { ref = j; mode = "jour"; dessiner(); }));
    else zone.replaceChildren(liste(evs));
  }
  const clavier = e => {
    if (!conteneur.isConnected) { document.removeEventListener("keydown", clavier); return; }
    if ((e.target instanceof Element && e.target.closest("input, textarea, select, dialog")) || e.metaKey || e.ctrlKey || e.altKey) return;
    const vueTouche = VUES.find(([, , t]) => t === e.key.toLowerCase());
    if (e.key === "ArrowLeft") deplacer(-1);
    else if (e.key === "ArrowRight") deplacer(1);
    else if (e.key.toLowerCase() === "t") { ref = auj(); dessiner(); }
    else if (vueTouche) { mode = vueTouche[0]; ecrire("agenda_vue", mode); dessiner(); }
    else return;
    e.preventDefault();
  };
  document.addEventListener("keydown", clavier);
  await dessiner();
}
