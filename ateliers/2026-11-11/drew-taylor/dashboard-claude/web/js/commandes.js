// Menu des commandes « / » : s'ouvre quand le message commence par « / », se filtre à la frappe.
import { api, el, toast } from "./outils.js";

let cache = null;
async function charger() {
  if (!cache) {
    try { cache = (await api("/api/commandes")).commandes; }
    catch { return []; }  // échec : on réessaiera à la prochaine frappe
  }
  return cache;
}

let numero = 0;  // plusieurs zones de saisie peuvent coexister (conversations côte à côte) : ids uniques
const GENRES = { skill: "skill", commande: "Claude Code", terminal: "terminal" };

// Branche le menu sur une zone de saisie. `ancre` = élément positionné au-dessus duquel le menu s'affiche.
// `surAction(action)` : commande du terminal qui a un équivalent dans le dashboard (« #/… » ou « modele »).
export function brancherMenuCommandes(zone, ancre, surAction = a => { location.hash = a; }) {
  const id = `menu-commandes-${++numero}`;
  const liste = el("div", { class: "menu-commandes", role: "listbox", id, "aria-label": "Commandes", hidden: true });
  ancre.style.position = "relative";
  ancre.append(liste);
  zone.setAttribute("aria-controls", id);
  zone.setAttribute("aria-autocomplete", "list");
  let choix = [], actif = 0;

  const fermer = () => { liste.hidden = true; zone.setAttribute("aria-expanded", "false"); zone.removeAttribute("aria-activedescendant"); };
  const motCle = () => { const m = zone.value.match(/^\/([^\s]*)$/); return m ? m[1].toLowerCase() : null; };

  function dessiner() {
    liste.replaceChildren(...choix.map((c, i) => {
      const grise = c.genre === "terminal" && !c.action;
      return el("div", {
        class: "option-commande" + (i === actif ? " actif" : "") + (grise ? " grise" : ""), role: "option", id: `${id}-${i}`,
        "aria-selected": String(i === actif), "aria-disabled": grise ? "true" : null,
        title: grise ? "Seulement dans le terminal Claude Code" : null,
        onmousedown: e => { e.preventDefault(); inserer(c); } },
        el("b", {}, "/" + c.nom), c.description ? el("span", {}, c.description) : null,
        el("small", { class: "genre-cmd" }, c.genre === "terminal" ? (c.action ? "ouvre ↗" : "terminal seulement") : GENRES[c.genre] || ""));
    }));
    if (choix.length) { zone.setAttribute("aria-activedescendant", `${id}-${actif}`); liste.children[actif]?.scrollIntoView({ block: "nearest" }); }
  }
  function inserer(c) {
    if (c.genre === "terminal") {
      if (!c.action) { toast(`/${c.nom} ne marche que dans le terminal Claude Code.`); return; }
      zone.value = ""; zone.dispatchEvent(new Event("input")); fermer();
      surAction(c.action); return;
    }
    zone.value = `/${c.nom} `;
    zone.dispatchEvent(new Event("input"));
    fermer(); zone.focus();
    zone.setSelectionRange(zone.value.length, zone.value.length);
  }
  async function maj() {
    const mot = motCle();
    if (mot === null) return fermer();
    const toutes = await charger();
    if (motCle() !== mot) return;  // le texte a changé pendant le chargement : une autre mise à jour suit
    choix = toutes.filter(c => c.nom.toLowerCase().includes(mot) || (c.description || "").toLowerCase().includes(mot))
      .sort((a, b) => (b.nom.toLowerCase().startsWith(mot)) - (a.nom.toLowerCase().startsWith(mot))).slice(0, 200);
    actif = 0;
    if (!choix.length) return fermer();
    liste.hidden = false; zone.setAttribute("aria-expanded", "true");
    dessiner();
  }
  zone.addEventListener("input", maj);
  zone.form?.addEventListener("submit", fermer);
  zone.addEventListener("blur", () => setTimeout(fermer, 100));
  // en phase de capture : passe avant le gestionnaire « Entrée = envoyer »
  zone.addEventListener("keydown", e => {
    if (liste.hidden) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault(); actif = (actif + (e.key === "ArrowDown" ? 1 : -1) + choix.length) % choix.length; dessiner();
    } else if ((e.key === "Enter" || e.key === "Tab") && !e.isComposing) {
      e.preventDefault(); e.stopImmediatePropagation(); inserer(choix[actif]);
    } else if (e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); fermer(); }
  }, true);
}
