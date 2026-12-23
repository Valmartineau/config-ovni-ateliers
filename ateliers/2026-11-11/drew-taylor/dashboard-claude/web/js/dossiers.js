// Dossiers que Claude peut lire et modifier en plus de son dossier de travail (équivalent de /add-dir).
// Page « Dossiers » (toutes les conversations, dès leur message suivant) et fenêtre d'une conversation (juste pour elle).
// Le serveur valide chaque chemin : dossier personnel seulement, ni dossier caché, ni ~/Library — sauf les dossiers
// cloud (Google Drive, iCloud…), acceptés après confirmation (ils peuvent contenir des données client).
// Dans l'app Mac : vrai sélecteur du Finder ; dans un navigateur : navigateur de dossiers intégré.
import { api, el, ic, toast } from "./outils.js";

// Navigateur de dossiers : on descend dans les sous-dossiers, on remonte, on choisit le dossier affiché.
function navigateur(surChoix, libelleChoix = "Choisir ce dossier") {
  const integre = navigateurIntegre(surChoix, libelleChoix);
  if (!window.monClaudeApp?.choisirDossier) return integre;  // navigateur web : pas de Finder
  const finder = el("button", { type: "button", class: "bouton prim" }, "Choisir dans le Finder…");
  finder.addEventListener("click", async () => { const c = await window.monClaudeApp.choisirDossier(); if (c) surChoix(c); });
  const replie = el("details", { class: "nav-replie" }, el("summary", {}, "ou parcourir ici"), integre);
  setTimeout(() => finder.focus());
  return el("div", { class: "navigateur-dossiers" }, el("div", { class: "btns", style: "justify-content:flex-start" }, finder), replie);
}

function navigateurIntegre(surChoix, libelleChoix) {
  const chemin = el("b", { class: "nav-chemin" }, "~");
  const liste = el("div", { class: "nav-liste", role: "list" });
  const haut = el("button", { type: "button", class: "bouton" }, "↑ Dossier parent");
  const choisir = el("button", { type: "button", class: "bouton prim" }, libelleChoix);
  let ici = "~", parent = null;
  async function aller(c) {
    liste.replaceChildren(el("p", { class: "doux" }, "Chargement…"));
    try {
      const r = await api(`/api/dossiers/parcourir?chemin=${encodeURIComponent(c)}`);
      ici = r.chemin; parent = r.parent;
      chemin.textContent = r.affiche || ici; haut.disabled = !parent;
      const cloud = (r.cloud || []).map(x => el("button", { type: "button", class: "nav-dossier", role: "listitem", onclick: () => aller(x.chemin) },
        el("span", { "aria-hidden": "true" }, "☁"), el("span", {}, x.nom)));
      const sous = r.dossiers.map(nom => el("button", { type: "button", class: "nav-dossier", role: "listitem",
        onclick: () => aller(`${ici}/${nom}`) }, ic("dossier"), el("span", {}, nom)));
      liste.replaceChildren(...(cloud.length || sous.length ? [...cloud, ...sous] : [el("p", { class: "doux" }, "Aucun sous-dossier.")]));
      liste.querySelector("button")?.focus();
    } catch (e) { liste.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); }
  }
  haut.addEventListener("click", () => parent && aller(parent));
  choisir.addEventListener("click", () => surChoix(ici));
  aller("~");
  return el("div", { class: "navigateur-dossiers" }, el("div", { class: "nav-tete" }, el("span", { class: "doux" }, "Dossier :"), chemin, haut), liste,
    el("div", { class: "btns" }, choisir));
}

// Ajout par la page : un dossier cloud renvoie 409 → confirmation de l'utilisateur, puis nouvel essai confirmé.
async function ajouterGlobal(chemin) {
  try { return await api("/api/dossiers", { methode: "POST", corps: { chemin } }); }
  catch (e) {
    if (e.statut !== 409) throw e;
    if (!confirm(e.message)) throw new Error("Accès non donné.");
    return api("/api/dossiers", { methode: "POST", corps: { chemin, confirme: true } });
  }
}

const ligneDossier = (d, retirer) => el("div", { class: "carte ligne-dossier" + (d.existe === false ? " absent" : "") },
  d.nature === "cloud" ? el("span", { class: "ic-cloud", title: "Dossier synchronisé avec le cloud", "aria-label": "Cloud" }, "☁") : ic("dossier"),
  el("div", { class: "txt-dossier" }, el("b", {}, d.nom), el("small", { class: "doux" }, d.court + (d.existe === false ? " — introuvable (ignoré)" : ""))),
  retirer ? el("button", { type: "button", class: "bouton", "aria-label": `Retirer ${d.court}`, onclick: () => retirer(d) }, "Retirer") : null);

// ---------- page Dossiers ----------
export async function pageDossiers(vue) {
  const liste = el("div", { class: "liste-dossiers", "aria-live": "polite" }, el("p", { class: "vide" }, "Chargement…"));
  const zoneAjout = el("div");
  const ajouter = el("button", { type: "button", class: "bouton prim" }, "Ajouter un dossier");
  const fixes = el("div", { class: "liste-dossiers" });
  vue.replaceChildren(el("div", { class: "page" },
    el("div", { class: "haut" }, el("div", {}, el("h1", {}, "Dossiers"),
      el("p", {}, "Les dossiers que Claude peut lire et modifier en plus de son dossier de travail, dans toutes les conversations, dès leur prochain message (comme /add-dir dans le terminal). Pour un dossier juste pour une conversation : bouton Dossiers dans la conversation."))),
    el("h2", { class: "titre-section" }, "Toujours accessibles"), fixes,
    el("h2", { class: "titre-section" }, "Ajoutés par toi"), liste,
    el("div", { style: "margin-top:16px" }, ajouter), zoneAjout,
    el("p", { class: "doux", style: "margin-top:24px" }, "Refusés par sécurité : ce qui est hors de ton dossier personnel, les dossiers cachés (.ssh, .claude…) et ~/Library (trousseau, réglages). Les dossiers cloud (☁ Google Drive, iCloud…) sont acceptés après ta confirmation. Ta config de Claude Code n'est pas modifiée.")));

  function dessiner(r) {
    fixes.replaceChildren(
      ligneDossier({ nom: "Dossier de travail", court: "celui de la conversation (dossier personnel ou dossier du projet)" }),
      ligneDossier({ nom: "Pièces jointes", court: `${r.pieces} — les fichiers joints avec le trombone` }));
    liste.replaceChildren(...(r.dossiers.length ? r.dossiers.map(d => ligneDossier(d, async x => {
      try { dessiner({ ...r, ...(await api("/api/dossiers/retirer", { methode: "POST", corps: { chemin: x.chemin } })) }); toast(`${x.court} retiré.`); }
      catch (e) { toast(e.message); }
    })) : [el("p", { class: "vide" }, "Aucun dossier ajouté.")]));
  }
  ajouter.addEventListener("click", () => {
    ajouter.hidden = true;
    zoneAjout.replaceChildren(navigateur(async chemin => {
      try {
        const r = await ajouterGlobal(chemin);
        dessiner({ ...(await api("/api/dossiers")), ...r });
        toast(`${chemin} ajouté : Claude y a accès dès ton prochain message.`);
        zoneAjout.replaceChildren(); ajouter.hidden = false; ajouter.focus();
      } catch (e) { toast(e.message); }
    }, "Ajouter ce dossier"));
  });
  try { dessiner(await api("/api/dossiers")); } catch (e) { liste.replaceChildren(el("p", { class: "erreur-txt" }, e.message)); }
}

// ---------- fenêtre « Dossiers » d'une conversation ----------
// getListe() : dossiers propres à la conversation ; envoyer(genre, chemin) : « ajouter_dossier » | « retirer_dossier ».
export function fenetreDossiersConv(getListe, envoyer) {
  const d = el("dialog", { class: "fenetre-dossiers", "aria-label": "Dossiers de cette conversation" });
  const propres = el("div", { class: "liste-dossiers", "aria-live": "polite" });
  const globaux = el("p", { class: "doux" });
  const dessiner = liste => propres.replaceChildren(...(liste.length ? liste.map(x => ligneDossier(x, y => envoyer("retirer_dossier", y.chemin)))
    : [el("p", { class: "vide" }, "Aucun dossier ajouté pour cette conversation.")]));
  const surMaj = e => { dessiner(e.detail); toast("Pris en compte au prochain message."); };
  document.addEventListener("dossiers-conv", surMaj);
  d.addEventListener("close", () => { document.removeEventListener("dossiers-conv", surMaj); d.remove(); });
  api("/api/dossiers").then(r => {
    globaux.replaceChildren(`Toutes les conversations : ${r.dossiers.length ? r.dossiers.map(x => x.court).join(", ") : "aucun dossier en plus"} · `,
      el("a", { href: "#/dossiers", onclick: () => d.close() }, "Gérer"));
  }).catch(() => {});
  dessiner(getListe());
  d.append(el("h2", {}, "Dossiers de cette conversation"), globaux, propres,
    el("h3", {}, "Ajouter un dossier juste pour elle"), navigateur(chemin => envoyer("ajouter_dossier", chemin), "Ajouter ce dossier"),
    el("div", { class: "btns" }, el("button", { type: "button", class: "bouton", onclick: () => d.close() }, "Fermer")));
  document.body.append(d);
  d.showModal();
}
