// Conversation : bulles, étapes réelles, orbe d'état, images, autorisations — en direct par WebSocket.
import { api, el, ic, toast, markdown, heure } from "./outils.js";
import { etatApp } from "./etat.js";
import { brancherMenuCommandes } from "./commandes.js";
import { brancherMenuFichiers } from "./fichiers.js";
import { boutonMicro } from "./dictee.js";
import { lireBrouillon, garderBrouillon, effacerBrouillon } from "./brouillons.js";
import { prevenir, prevenirAccord, fermerAccord, surReponseNotif } from "./notifications.js";
import { boutonEpingle } from "./menu.js";
import { fenetreDossiersConv } from "./dossiers.js";

const ETATS = { pret: "Prêt", reflechit: "Réfléchit…", lit: "Lit…", commande: "Lance une commande…", ecrit: "Écrit…", attend: "Attend ton accord", question: "Attend ta réponse", connexion: "Connexion…", coupe: "Déconnecté" };

function blocEtapes(ouvert) {
  const titre = el("span", {}, "En cours");
  const etapes = el("div", { class: "etapes" });
  const bouton = el("button", { type: "button", "aria-expanded": String(ouvert) }, titre, ic("chev", "ic chev"));
  const p = el("div", { class: "pensee", "data-ouvert": String(ouvert) }, bouton, etapes);
  bouton.addEventListener("click", () => { const o = p.dataset.ouvert !== "true"; p.dataset.ouvert = String(o); bouton.setAttribute("aria-expanded", String(o)); });
  return { p, titre, etapes, ouvrir(o) { p.dataset.ouvert = String(o); bouton.setAttribute("aria-expanded", String(o)); } };
}

const pastilleFichier = nom => el("span", { class: "fichier-joint", title: nom }, "📄 ", nom);
function bulleMoi(texte, images, nbImagesPassees, fichiers) {
  const b = el("div", { class: "moi" });
  const vraies = (images || []).filter(i => i.genre !== "fichier");
  fichiers = [...(fichiers || []), ...(images || []).filter(i => i.genre === "fichier").map(i => i.nom)];
  if (vraies.length) b.append(el("div", { class: "images" }, vraies.map(i => el("button", { type: "button", "aria-label": "Agrandir " + i.nom, onclick: () => agrandir(i.url, i.nom) }, el("img", { src: i.url, alt: i.nom })))));
  if (fichiers.length) b.append(el("div", { class: "images" }, fichiers.map(pastilleFichier)));
  if (nbImagesPassees) b.append(el("div", { class: "images" }, el("span", { class: "compte" }, `📎 ${nbImagesPassees} image${nbImagesPassees > 1 ? "s" : ""}`)));
  if (texte) b.append(el("div", { class: "bulle-moi" }, texte));
  return b;
}

function agrandir(url, alt) {
  const d = document.getElementById("visionneuse"), img = document.getElementById("vis-img");
  img.src = url; img.alt = alt || "";
  d.showModal();
  d.onclick = () => d.close();
}

function boutonCopier(texte) {
  return el("button", { class: "copier", type: "button", "aria-label": "Copier la réponse", onclick: async e => {
    try { await navigator.clipboard.writeText(texte); e.target.textContent = "Copié ✓"; }
    catch { toast("Copie impossible."); }
    setTimeout(() => { e.target.textContent = "Copier"; }, 1500);
  } }, "Copier");
}

function tourPasse(item) {
  const corps = el("div", { class: "corps" }, el("div", { class: "nom" }, "Claude", item.texte ? boutonCopier(item.texte) : null));
  if (item.etapes.length) {
    const b = blocEtapes(false);
    b.titre.textContent = `${item.etapes.length} étape${item.etapes.length > 1 ? "s" : ""}`;
    item.etapes.forEach(e => b.etapes.append(el("div", { class: "etape " + e.type }, e.texte)));
    corps.append(b.p);
  }
  if (item.texte) { const r = el("div", { class: "reponse" }); r.innerHTML = markdown(item.texte); corps.append(r); }
  return el("div", { class: "claude" }, el("span", { class: "orbe" }, el("i")), corps);
}

// Carte « Claude te pose une question » (outil AskUserQuestion) : un choix par question, ou « Autre » en texte libre.
export function carteQuestions(ev, repondre) {
  const blocs = ev.questions.map((q, i) => {
    const nom = `q-${ev.id}-${i}`, type = q.multiSelect ? "checkbox" : "radio";
    const autre = el("input", { type: "text", class: "autre", placeholder: "Autre réponse…", "aria-label": `Autre réponse : ${q.question}` });
    const choix = q.options.map(o => el("label", { class: "option" },
      el("input", { type, name: nom, value: o.label }), el("span", {}, el("strong", {}, o.label), o.description ? el("small", {}, o.description) : null)));
    autre.addEventListener("input", () => { if (!q.multiSelect && autre.value.trim()) choix.forEach(c => { c.querySelector("input").checked = false; }); });
    choix.forEach(c => c.querySelector("input").addEventListener("change", () => { if (!q.multiSelect) autre.value = ""; }));
    const lire = () => {
      const pris = choix.map(c => c.querySelector("input")).filter(x => x.checked).map(x => x.value);
      if (autre.value.trim()) pris.push(autre.value.trim());
      return q.multiSelect ? pris : pris[0];
    };
    return { q, lire, noeud: el("fieldset", {}, el("legend", {}, q.header ? el("span", { class: "puce" }, q.header) : null, " ", q.question), choix, autre) };
  });
  const envoyer = el("button", { class: "bouton prim", type: "submit" }, "Répondre");
  const passer = el("button", { class: "bouton", type: "button" }, "Ne pas répondre");
  const carte = el("form", { class: "accord questions", "data-id": ev.id }, el("b", {}, "Claude te pose une question"), blocs.map(b => b.noeud), el("div", { class: "btns" }, envoyer, passer));
  carte.addEventListener("submit", e => {
    e.preventDefault();
    const reponses = {};
    for (const b of blocs) {
      const r = b.lire();
      if (!r || (Array.isArray(r) && !r.length)) { toast(`Réponds à : ${b.q.question}`); return; }
      reponses[b.q.question] = r;
    }
    repondre(reponses); envoyer.disabled = passer.disabled = true;
  });
  passer.addEventListener("click", () => { repondre({}); envoyer.disabled = passer.disabled = true; });
  return carte;
}

// « claude-haiku-5-5 » → « Haiku 5.5 »
const nomModele = id => { const m = /^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?$/.exec(id); return m ? `${m[1][0].toUpperCase()}${m[1].slice(1)} ${m[2]}${m[3] ? "." + m[3] : ""}` : id; };

// En-tête : « Ouvrir à côté » quand la conversation est seule ; « Changer » et « Fermer » dans la vue côte à côte.
function outilsCoteFabrique(getId, opts) {
  if (!opts.cote) {
    return el("button", { type: "button", class: "mini", title: "Ouvrir une 2e conversation à côté", "aria-label": "Ouvrir une 2e conversation à côté",
      onclick: () => { location.hash = `#/cote/${getId() || "nouvelle"}/nouvelle`; } }, ic("cote"));
  }
  const choix = el("select", { class: "puce choix-conv", "aria-label": "Changer la conversation de ce panneau" },
    el("option", { value: "" }, "Changer…"), el("option", { value: "nouvelle" }, "Nouvelle conversation"));
  api("/api/conversations?limite=40").then(({ conversations }) => choix.append(...conversations.filter(c => c.id !== getId())
    .map(c => el("option", { value: c.id }, c.titre.slice(0, 60))))).catch(() => {});
  choix.addEventListener("change", () => { const v = choix.value; choix.value = ""; if (v) opts.changer(v === "nouvelle" ? null : v); });
  return el("span", { class: "outils-cote" }, choix,
    el("button", { type: "button", class: "mini", title: "Fermer ce panneau", "aria-label": "Fermer ce panneau", onclick: () => opts.fermer() }, "✕"));
}

// Modes de Claude Code (Maj+Tab dans le terminal, et ici dans la zone de saisie).
const MODES = [["default", "Demander", "Claude demande ton accord avant chaque action sensible"],
  ["acceptEdits", "Modifs auto", "Claude modifie les fichiers sans demander ; les commandes restent soumises à ton accord"],
  ["plan", "Plan", "Claude explore et propose un plan, sans rien modifier, puis demande ton accord"],
  ["auto", "Auto", "Un contrôle automatique accepte ou refuse chaque action ; les plus risquées te sont demandées"]];

// Effort de réflexion (/effort dans le terminal)
const EFFORTS = [["default", "Effort auto"], ["low", "Effort léger"], ["medium", "Effort moyen"], ["high", "Effort élevé"],
  ["xhigh", "Effort ++"], ["max", "Effort max"]];

// Jauge « Contexte 25 % » (/context) ; le détail et le coût (/cost) dans l'infobulle.
const milliers = n => n >= 1000 ? `${Math.round(n / 1000)} k` : String(n);
function majJauge(jauge, ev) {
  const lignes = [];
  if (ev.pourcentage !== undefined) {
    jauge.textContent = `Contexte ${Math.round(ev.pourcentage)} %`;
    jauge.dataset.niveau = ev.pourcentage >= 80 ? "haut" : ev.pourcentage >= 60 ? "moyen" : "";
    lignes.push(`Mémoire de la conversation : ${milliers(ev.total)} / ${milliers(ev.max)} jetons`, ...ev.categories.map(c => `· ${c.nom} : ${milliers(c.jetons)}`));
    if (ev.pourcentage >= 80) lignes.push("Bientôt pleine : « /compact » la résume pour libérer de la place.");
  }
  if (typeof ev.cout === "number") lignes.push(`Coût depuis l'ouverture ici : ${ev.cout.toFixed(2)} $ (équivalent API ; ton forfait n'est pas facturé à l'usage)`);
  jauge.title = lignes.join("\n");
  jauge.setAttribute("aria-label", lignes.join(". "));
}

// opts (vue côte à côte) : cote "g"|"d", surSession(id), fermer(), changer(id|null)
export async function pageConversation(vue, sessionId, projet = null, opts = {}) {
  const idTexte = opts.cote ? `texte-${opts.cote}` : "texte";
  if (!opts.cote && sessionId) etatApp.derniereConversation = sessionId;
  const titre = el("h1", {}, sessionId ? "Conversation" : "Nouvelle conversation");
  const orbeHaut = el("span", { class: "orbe petite" }, el("i")), etatTxt = el("span", {}, ETATS.connexion);
  const filIn = el("div", { class: "fil-in" }), fil = el("main", { class: "fil", "aria-live": "polite" }, filIn);
  const texte = el("textarea", { id: idTexte, rows: "1", placeholder: "Écris à Claude… (tu peux aussi glisser ou coller des fichiers)" });
  const pj = el("div", { class: "pj", "aria-label": "Images jointes" });
  const fichier = el("input", { type: "file", multiple: true, hidden: true });
  const envoyer = el("button", { class: "rond env plein", type: "submit", "aria-label": "Envoyer" }, ic("envoyer"));
  const form = el("form", { class: "composer" }, pj, el("div", { class: "ligne-saisie" },
    el("label", { class: "rond", title: "Joindre des fichiers (images, PDF, CSV, Word, CAO…)" }, ic("trombone"), el("span", { class: "sr" }, "Joindre des fichiers"), fichier),
    el("label", { class: "sr", for: idTexte }, "Ton message"), texte,
    boutonMicro(texte), envoyer));
  const outilsCote = () => outilsCoteFabrique(() => sessionId, opts);
  const choixModele = el("select", { class: "puce reglage-conv", "aria-label": "Modèle de Claude", title: "Modèle de Claude pour cette conversation" },
    el("option", { value: "default" }, "Modèle par défaut"));
  const choixMode = el("select", { class: "puce reglage-conv", "aria-label": "Mode de Claude", title: "Mode (Maj+Tab dans la zone de saisie pour passer au suivant)" },
    MODES.map(([v, nom, aide]) => el("option", { value: v, title: aide }, nom)));
  const choixEffort = el("select", { class: "puce reglage-conv", "aria-label": "Effort de réflexion", title: "Effort de réflexion (/effort) : appliqué au message suivant" },
    EFFORTS.map(([v, nom]) => el("option", { value: v }, nom)));
  const jauge = el("span", { class: "puce jauge-ctx", role: "status", title: "Remplissage de la mémoire de la conversation (/context), après la première réponse" }, "Contexte —");
  // /rename et /export : seulement pour une conversation qui existe déjà côté Claude Code
  const boutonRenommer = el("button", { type: "button", class: "mini", title: "Renommer la conversation (/rename)", "aria-label": "Renommer la conversation",
    hidden: !sessionId, onclick: () => renommer() }, ic("crayon"));
  let dossiersConv = [];  // dossiers ajoutés juste pour cette conversation (envoyés par le serveur)
  const boutonDossiers = el("button", { type: "button", class: "mini", title: "Dossiers auxquels Claude a accès (/add-dir)", "aria-label": "Dossiers auxquels Claude a accès",
    onclick: () => fenetreDossiersConv(() => dossiersConv, (genre, chemin) => {
      if (ws?.readyState !== WebSocket.OPEN) return toast("Pas encore connecté au serveur, réessaie dans un instant.");
      ws.send(JSON.stringify({ type: genre, chemin }));
    }) }, ic("dossier"));
  const boutonExporter = el("button", { type: "button", class: "mini", title: "Exporter en Markdown (/export)", "aria-label": "Exporter la conversation en Markdown",
    hidden: !sessionId, onclick: () => { if (sessionId) location.href = `/api/conversations/${sessionId}/export`; } }, ic("export"));
  async function renommer() {
    if (!sessionId) return toast("Envoie un premier message avant de renommer.");
    const nouveau = prompt("Nouveau titre de la conversation :", titre.textContent);
    if (nouveau === null || !nouveau.trim()) return;
    try {
      const r = await api(`/api/conversations/${sessionId}/titre`, { methode: "PUT", corps: { titre: nouveau } });
      titre.textContent = r.titre; toast("Conversation renommée.");
    } catch (e) { toast(e.message); }
  }
  const conteneur = el("div", { class: "conv" },
    el("header", {}, titre, boutonRenommer, boutonExporter, boutonDossiers, boutonEpingle("conversation", () => sessionId, () => titre.textContent), el("span", { class: "puce", title: "Dossier de travail de Claude" }, "…"), choixModele, choixMode, choixEffort, jauge,
      el("div", { class: "etat-conv", "aria-live": "polite" }, orbeHaut, etatTxt), outilsCote()),
    fil, el("div", { class: "bas-conv" }, form, el("p", { class: "aide-conv" }, "Entrée pour envoyer · Maj+Entrée pour aller à la ligne · « / » pour les commandes · « @ » pour un fichier · Maj+Tab pour changer de mode · Échap pour interrompre")));
  vue.replaceChildren(conteneur);
  const puce = conteneur.querySelector(".puce");
  const enBas = () => { fil.scrollTop = fil.scrollHeight; };

  // Fermeture enregistrée AVANT le premier chargement : une page quittée pendant le chargement ne garde rien d'ouvert.
  let ws = null, quittee = false;
  etatApp.fermetures.push(() => { quittee = true; const w = ws; ws = null; try { w?.close(); } catch { /* déjà fermée */ } });
  // Réponse depuis une notification : seule la page qui détient la carte répond, par ses propres boutons.
  etatApp.fermetures.push(surReponseNotif(({ id, action }) => {
    const carte = filIn.querySelector(`.accord[data-id="${CSS.escape(id || "")}"]`);
    if (!carte) return false;
    const [oui, non] = carte.querySelectorAll(".btns button");
    const ouverte = !carte.classList.contains("fait") && oui && !oui.disabled;
    if (action === "valider" || action === "refuser") {
      if (!ouverte) toast("Cette demande est déjà close.");
      // Connexion coupée : un envoi serait perdu sans bruit ; on garde les boutons et on prévient.
      else if (ws?.readyState !== WebSocket.OPEN) toast("Connexion coupée : réponds dans la conversation quand elle revient.");
      else (action === "valider" ? oui : non).click();
    }
    return true;
  }));

  // ---------- historique ----------
  if (sessionId) {
    try {
      const c = await api(`/api/conversations/${sessionId}`);
      titre.textContent = c.titre || "Conversation";
      puce.textContent = (c.cwd || "").replace(/^\/Users\/[^/]+/, "~") || "~";
      c.messages.forEach(m => {
        const n = m.role === "moi" ? bulleMoi(m.texte, null, m.images, m.pieces) : tourPasse(m);
        if (m.role === "moi") n.dataset.texte = (m.texte || "").trim();
        filIn.append(n);
      });
      enBas();
    } catch (e) { filIn.append(el("div", { class: "erreur-conv" }, e.message)); }
  } else puce.textContent = "~";

  // ---------- état ----------
  let occupe = false, tour = null, jointes = [];  // jointes : {id, url, nom}
  const etat = e => {
    orbeHaut.className = "orbe petite " + (e === "pret" || e === "connexion" || e === "coupe" ? "" : e);
    etatTxt.textContent = ETATS[e] || e;
    if (tour) { tour.orbe.className = "orbe " + (e === "pret" ? "" : e); if (e !== "pret") tour.sous.textContent = (ETATS[e] || "").toLowerCase(); }
  };
  const majEnvoyer = () => {
    envoyer.replaceChildren(ic(occupe ? "stop" : "envoyer"));
    envoyer.setAttribute("aria-label", occupe ? "Interrompre" : "Envoyer");
    envoyer.disabled = !occupe && !texte.value.trim() && !jointes.length;
  };

  // ---------- WebSocket ----------
  let dejaEcrit = false;
  // Suggestions « @fichier » : question/réponse sur la connexion de la conversation (le serveur connaît son dossier).
  const attentesFichiers = new Map(); let numFichiers = 0;
  const chercherFichiers = q => new Promise((ok, ko) => {
    if (ws?.readyState !== WebSocket.OPEN) return ko(new Error("non connecté"));
    const n = ++numFichiers; attentesFichiers.set(n, ok);
    setTimeout(() => { if (attentesFichiers.delete(n)) ko(new Error("délai")); }, 5000);
    ws.send(JSON.stringify({ type: "fichiers", q, n }));
  });
  function connecter() {
    if (quittee) return;  // la page a été quittée pendant le chargement
    const params = new URLSearchParams();
    if (sessionId) params.set("session", sessionId); else if (projet) params.set("projet", projet);
    const ici = new WebSocket(`ws://${location.host}/ws/conversation${params.size ? "?" + params : ""}`);
    ws = ici; etat("connexion");
    ici.addEventListener("open", () => { if (ws === ici) etat("pret"); });
    ici.addEventListener("close", () => {
      if (ws !== ici || !conteneur.isConnected) return;  // fermeture voulue (changement de dossier, page quittée)
      etat("coupe"); occupe = false; tour = null; majEnvoyer();
      filIn.append(el("div", { class: "erreur-conv" }, "La connexion avec le serveur est coupée. ", el("button", { class: "bouton", type: "button", onclick: () => location.reload() }, "Reconnecter")));
    });
    ici.addEventListener("message", m => {
      if (ws !== ici) return; let ev; try { ev = JSON.parse(m.data); } catch { return; }
      if (ev.type === "fichiers") { attentesFichiers.get(ev.n)?.(ev.chemins || []); attentesFichiers.delete(ev.n); return; }
      recevoir(ev);
    });
  }
  // ---------- modèle et mode ----------
  const regler = corps => { if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "regler", ...corps })); };
  const afficherReglages = (modele, mode, effort) => {
    if (effort) choixEffort.value = effort;
    if (modele && ![...choixModele.options].some(o => o.value === modele)) choixModele.append(el("option", { value: modele }, modele));
    if (modele) choixModele.value = modele;
    if (mode) { choixMode.value = mode; choixMode.dataset.mode = mode; }
  };
  choixModele.addEventListener("change", () => regler({ modele: choixModele.value }));
  choixMode.addEventListener("change", () => regler({ mode: choixMode.value }));
  choixEffort.addEventListener("change", () => regler({ effort: choixEffort.value }));
  api("/api/modeles").then(({ modeles }) => {
    const actuel = choixModele.value;
    choixModele.replaceChildren(...modeles.map(m => el("option", { value: m.valeur, title: m.description }, m.nom)));
    afficherReglages(actuel, null);
  }).catch(() => { /* liste indisponible : « par défaut » reste proposé */ });
  let enReprise = false;  // la page revient sur une réponse encore en cours


  // Nouvelle conversation : choix du dossier où Claude travaille (avant le premier message)
  if (!sessionId) {
    try {
      const { projets } = await api("/api/projets");
      const choix = el("select", { class: "puce choix-dossier", "aria-label": "Dossier de travail de Claude", style: "border:0;font:inherit;font-size:var(--t11)" },
        el("option", { value: "" }, "Dossier personnel (~)"),
        projets.filter(p => p.dossier).map(p => el("option", { value: p.nom, selected: p.nom === projet }, `Projet ${p.nom.replace(/_/g, " ")}`)));
      choix.addEventListener("change", () => {
        if (dejaEcrit) return;
        projet = choix.value || null;
        const ancien = ws; ws = null; ancien?.close(); connecter();
      });
      puce.replaceWith(choix);
    } catch { /* sans projets : dossier personnel */ }
  }
  connecter();

  function nouveauTour() {
    const orbe = el("span", { class: "orbe reflechit" }, el("i")), sous = el("small", {}, "réfléchit…");
    const b = blocEtapes(true);
    const reponse = el("div", { class: "reponse curseur" });
    const nom = el("div", { class: "nom" }, "Claude ", sous);
    const corps = el("div", { class: "corps" }, nom, b.p, reponse);
    filIn.append(el("div", { class: "claude" }, orbe, corps));
    return { orbe, sous, nom, b, corps, reponse, brut: "", nb: 0, debut: Date.now(), rendu: 0 };
  }
  function rendreReponse() {
    if (!tour || tour.rendu) return;
    tour.rendu = requestAnimationFrame(() => { if (!tour) return; tour.reponse.innerHTML = markdown(tour.brut); tour.rendu = 0; enBas(); });
  }
  function ajouterEtape(type, txt) {
    tour.b.etapes.append(el("div", { class: "etape " + type }, txt)); tour.nb++;
    tour.b.titre.textContent = `En cours · ${tour.nb} étape${tour.nb > 1 ? "s" : ""}`;
  }
  function recevoir(ev) {
    if (ev.type === "reprise") { afficherReglages(ev.modele, ev.mode, ev.effort); enReprise = !!ev.occupe; return; }
    if (ev.type === "reglages_conv") { afficherReglages(ev.modele, ev.mode, ev.effort); return; }
    if (ev.type === "contexte") { majJauge(jauge, ev); return; }
    if (ev.type === "dossiers_conv") {
      dossiersConv = ev.dossiers || [];
      boutonDossiers.dataset.nombre = dossiersConv.length || "";
      document.dispatchEvent(new CustomEvent("dossiers-conv", { detail: dossiersConv }));
      return;
    }
    if (ev.type === "erreur_dossier") { toast(ev.message); return; }
    if (ev.type === "confirmer_dossier") {  // dossier cloud : rien n'est ouvert sans ton accord
      if (confirm(ev.message)) ws?.send(JSON.stringify({ type: "ajouter_dossier", chemin: ev.chemin, confirme: true }));
      else toast("Accès non donné.");
      return;
    }
    if (ev.type === "moi") {  // rejoué : le message de la réponse en cours
      if (enReprise) {
        // l'historique contient déjà le début de ce tour : on le remplace par la version en direct
        const deja = [...filIn.children].reverse().find(n => n.dataset.texte !== undefined && n.dataset.texte === (ev.texte || "").trim());
        if (deja) { while (deja.nextSibling) deja.nextSibling.remove(); deja.remove(); }
        enReprise = false;
      }
      filIn.append(bulleMoi(ev.texte, ev.images, 0, ev.pieces)); dejaEcrit = true;
      occupe = true; tour = nouveauTour(); majEnvoyer(); enBas(); return;
    }
    if (ev.type === "session" && ev.id && ev.id !== sessionId) {  // nouvelle conversation, ou copie d'une conversation occupée ailleurs
      // Filet de sécurité : la zone « nouvelle conversation » ne doit garder aucun message déjà envoyé
      // (vu une fois en essai sans pouvoir le reproduire ensuite ; cause exacte non trouvée).
      if (!sessionId && !texte.value.trim() && !jointes.length) effacerBrouillon(zoneBrouillon());
      sessionId = ev.id; boutonRenommer.hidden = boutonExporter.hidden = false;
      if (opts.surSession) opts.surSession(ev.id);
      else { etatApp.conversationActive = ev.id; etatApp.derniereConversation = ev.id; history.replaceState(null, "", `#/conversation/${ev.id}`); }
      return;
    }
    if (!tour && ["etat", "etape", "texte", "accord", "question"].includes(ev.type) && occupe) tour = nouveauTour();
    if (!tour && ["etape", "texte", "accord", "question"].includes(ev.type)) return;  // événement hors tour : ignoré
    switch (ev.type) {
      case "etat": etat(ev.etat); break;
      case "etape":
        if (tour.brut.trim()) { ajouterEtape("pense", tour.brut.trim()); tour.brut = ""; tour.reponse.replaceChildren(); }
        ajouterEtape("action", ev.texte); enBas(); break;
      case "texte": tour.brut += ev.delta; rendreReponse(); break;
      case "accord": {
        const oui = el("button", { class: "bouton prim", type: "button" }, "Autoriser"), non = el("button", { class: "bouton", type: "button" }, "Refuser");
        const carte = el("div", { class: "accord", "data-id": ev.id }, el("b", {}, "Claude demande ton accord"), el("div", {}, ev.texte),
          ev.detail ? el("pre", {}, el("code", {}, ev.detail)) : null, el("div", { class: "btns" }, oui, non));
        const repondre = ok => { ws?.send(JSON.stringify({ type: "accord", id: ev.id, ok })); oui.disabled = non.disabled = true; };
        oui.addEventListener("click", () => repondre(true)); non.addEventListener("click", () => repondre(false));
        tour.corps.insertBefore(carte, tour.reponse); enBas(); oui.focus();
        prevenirAccord({ id: ev.id, outil: ev.outil, texte: ev.texte, detail: ev.detail, lien: location.hash }); break;
      }
      case "question": {
        const carte = carteQuestions(ev, reponses => ws?.send(JSON.stringify({ type: "reponse_question", id: ev.id, reponses })));
        tour.corps.insertBefore(carte, tour.reponse); enBas();
        carte.querySelector("input")?.focus();
        prevenir("Claude te pose une question", ev.questions.map(q => q.question).join(" · "), location.hash); break;
      }
      case "question_finie": {
        const carte = filIn.querySelector(`.questions[data-id="${CSS.escape(ev.id)}"]`);
        if (carte) {
          carte.classList.add("fait");
          carte.querySelector("b").textContent = ev.reponses ? "✓ Tu as répondu" : "✕ Sans réponse";
          if (ev.reponses) carte.append(el("ul", { class: "resume" }, Object.entries(ev.reponses).map(([q, r]) => el("li", {}, `${q} → ${r}`))));
        }
        break;
      }
      case "accord_fini": {
        fermerAccord(ev.id);
        const carte = filIn.querySelector(`.accord[data-id="${CSS.escape(ev.id)}"]`);
        if (carte) { carte.classList.add("fait"); carte.querySelector("b").textContent = ev.ok ? "✓ Autorisé par toi" : "✕ Refusé"; }
        break;
      }
      case "fin":
        if (tour) {
          cancelAnimationFrame(tour.rendu); tour.rendu = 0;
          tour.reponse.innerHTML = markdown(tour.brut); tour.reponse.classList.remove("curseur");
          const s = Math.max(1, Math.round((Date.now() - tour.debut) / 1000));
          if (tour.nb) { tour.b.titre.textContent = `A travaillé ${s} s · ${tour.nb} étape${tour.nb > 1 ? "s" : ""}`; tour.b.ouvrir(false); }
          else tour.b.p.remove();
          // modèle qui a vraiment répondu (ex. le mode Plan de Claude Code passe de Haiku à Sonnet)
          tour.sous.textContent = heure(new Date()) + (ev.modele ? " · " + nomModele(ev.modele) : "");
          if (tour.brut.trim()) tour.nom.append(boutonCopier(tour.brut));
          if (ev.erreur) tour.corps.append(el("div", { class: "erreur-conv" }, "Claude s'est arrêté sur une erreur."));
          prevenir(ev.erreur ? "Claude s'est arrêté sur une erreur" : "Claude a répondu", `${titre.textContent} · ${tour.brut}`, location.hash);
        }
        tour = null; occupe = false; etat("pret"); majEnvoyer(); enBas(); break;
      case "info":
        filIn.insertBefore(el("div", { class: "info-conv", role: "status" }, ev.message), filIn.lastElementChild); enBas(); break;
      case "erreur":
        filIn.append(el("div", { class: "erreur-conv", role: "alert" }, ev.message));
        if (tour) tour.reponse.classList.remove("curseur");
        tour = null; occupe = false; majEnvoyer(); enBas(); break;
    }
  }

  // ---------- saisie & images ----------
  const ajuster = () => { texte.style.height = "auto"; texte.style.height = Math.min(texte.scrollHeight, 200) + "px"; majEnvoyer(); };
  // Images (PNG, JPEG, GIF, WebP) : Claude les voit. Tout autre fichier : rangé sur le Mac, Claude le lit par son chemin.
  const IMAGES_VUES = ["image/png", "image/jpeg", "image/gif", "image/webp"];
  async function joindre(fichiers) {
    for (const f of fichiers) {
      if (jointes.length >= 10) { toast("10 fichiers au plus par message."); break; }
      if (f.size > 30 * 1024 * 1024) { toast(`${f.name} : trop gros (30 Mo maximum).`); continue; }
      const image = IMAGES_VUES.includes(f.type) && f.size <= 10 * 1024 * 1024;
      const fd = new FormData(); fd.append("fichier", f, f.name);
      try {
        const r = await api(image ? "/api/images" : "/api/pieces", { methode: "POST", brut: fd });
        jointes.push(image ? { id: r.id, url: r.url, nom: f.name } : { genre: "fichier", id: r.id, nom: r.nom });
      } catch (e) { toast(`${f.name} : ${e.message}`); }
    }
    dessinerPJ(); majEnvoyer();
  }
  const zoneBrouillon = () => sessionId ? `conv:${sessionId}` : (projet ? `nouvelle:${projet}` : "nouvelle");
  const sauver = () => garderBrouillon(zoneBrouillon(), texte.value, jointes);
  function dessinerPJ() {
    pj.replaceChildren(...jointes.map((j, i) => el("div", { class: "vignette" + (j.genre === "fichier" ? " vignette-fichier" : "") },
      j.genre === "fichier" ? pastilleFichier(j.nom) : el("img", { src: j.url, alt: j.nom }),
      el("button", { type: "button", "aria-label": "Retirer " + j.nom, onclick: () => { jointes.splice(i, 1); dessinerPJ(); majEnvoyer(); } }, "✕"))));
    sauver();
  }
  fichier.addEventListener("change", () => { joindre([...fichier.files]); fichier.value = ""; });
  texte.addEventListener("paste", e => { const f = [...(e.clipboardData?.files || [])]; if (f.length) { e.preventDefault(); joindre(f); } });
  ["dragenter", "dragover"].forEach(t => form.addEventListener(t, e => { e.preventDefault(); form.classList.add("survol"); }));
  ["dragleave", "drop"].forEach(t => form.addEventListener(t, e => { e.preventDefault(); form.classList.remove("survol"); }));
  form.addEventListener("drop", e => joindre([...(e.dataTransfer?.files || [])]));
  texte.addEventListener("input", () => { ajuster(); sauver(); });
  texte.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
    if (e.key === "Escape" && occupe && ws?.readyState === WebSocket.OPEN) {  // comme dans Claude Code : interrompre
      e.preventDefault(); ws.send(JSON.stringify({ type: "interrompre" })); toast("Interruption demandée.");
    }
    if (e.key === "Tab" && e.shiftKey) {  // comme dans Claude Code : passer au mode suivant
      e.preventDefault();
      const i = MODES.findIndex(([v]) => v === choixMode.value);
      const suivant = MODES[(i + 1) % MODES.length][0];
      afficherReglages(null, suivant); regler({ mode: suivant });
      toast(`Mode : ${MODES.find(([v]) => v === suivant)[1]}`);
    }
  });

  form.addEventListener("submit", e => {
    e.preventDefault();
    if (!ws || ws.readyState !== WebSocket.OPEN) { toast("Pas encore connecté au serveur, réessaie dans un instant."); return; }
    if (occupe) { ws.send(JSON.stringify({ type: "interrompre" })); return; }
    const msg = texte.value.trim();
    if (!msg && !jointes.length) return;
    dejaEcrit = true; conteneur.querySelector("select.choix-dossier")?.setAttribute("disabled", "");
    filIn.append(bulleMoi(msg, jointes));
    ws.send(JSON.stringify({ type: "message", texte: msg, images: jointes.filter(j => j.genre !== "fichier").map(j => j.id),
      pieces: jointes.filter(j => j.genre === "fichier").map(j => j.id) }));
    if (titre.textContent === "Nouvelle conversation" && msg) titre.textContent = msg.slice(0, 60);
    // Vider le champ AVANT dessinerPJ(), qui sauvegarde le brouillon : sinon le message envoyé y revenait.
    texte.value = ""; jointes = []; dessinerPJ(); effacerBrouillon(zoneBrouillon());
    occupe = true; tour = nouveauTour(); ajuster(); enBas();
  });

  if (etatApp.brouillon) { texte.value = etatApp.brouillon; etatApp.brouillon = ""; sauver(); }
  else {
    const b = lireBrouillon(zoneBrouillon());
    if (b.texte || b.images.length) { texte.value = b.texte; jointes = b.images; dessinerPJ(); }
  }
  brancherMenuFichiers(texte, form, chercherFichiers);
  brancherMenuCommandes(texte, form, a => {
    const ouvrir = sel => { sel.focus(); try { sel.showPicker(); } catch { /* navigateur sans showPicker */ } };
    if (a === "modele") ouvrir(choixModele);
    else if (a === "effort") ouvrir(choixEffort);
    else if (a === "renommer") renommer();
    else if (a === "dossiers") boutonDossiers.click();
    else if (a === "exporter") { if (sessionId) location.href = `/api/conversations/${sessionId}/export`; else toast("Rien à exporter pour l'instant."); }
    else if (a === "cout") toast(jauge.title.includes("Coût") ? jauge.title.split("\n").pop() : "Le coût s'affiche après la première réponse.");
    else location.hash = a;
  });
  ajuster(); texte.focus();
}
