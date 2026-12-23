// Menu « @fichier » (comme dans le terminal) : taper @ puis un bout de nom propose les fichiers du dossier de la conversation.
// `chercher(motif)` → Promise<liste de chemins relatifs>. Même allure et mêmes touches que le menu « / ».
import { el } from "./outils.js";

let numero = 0;
export function brancherMenuFichiers(zone, ancre, chercher) {
  const id = `menu-fichiers-${++numero}`;
  const liste = el("div", { class: "menu-commandes", role: "listbox", id, "aria-label": "Fichiers", hidden: true });
  ancre.style.position = "relative";
  ancre.append(liste);
  let choix = [], actif = 0, demande = 0;

  const fermer = () => { liste.hidden = true; zone.setAttribute("aria-expanded", "false"); };
  // le mot « @… » juste avant le curseur, ou null
  const motCle = () => {
    const m = zone.value.slice(0, zone.selectionStart).match(/(?:^|\s)@([^\s@]*)$/);
    return m ? m[1] : null;
  };
  function dessiner() {
    liste.replaceChildren(...choix.map((c, i) => el("div", {
      class: "option-commande" + (i === actif ? " actif" : ""), role: "option", id: `${id}-${i}`, "aria-selected": String(i === actif),
      onmousedown: e => { e.preventDefault(); inserer(c); } }, el("b", {}, "@" + c.split("/").pop()), el("span", {}, c))));
    liste.children[actif]?.scrollIntoView({ block: "nearest" });
  }
  function inserer(chemin) {
    const fin = zone.selectionStart, debut = zone.value.slice(0, fin).lastIndexOf("@");
    const ajout = "@" + chemin + " ";
    zone.value = zone.value.slice(0, debut) + ajout + zone.value.slice(fin);
    zone.setSelectionRange(debut + ajout.length, debut + ajout.length);
    fermer(); zone.dispatchEvent(new Event("input")); zone.focus();
  }
  async function maj() {
    const mot = motCle();
    if (mot === null) return fermer();
    const n = ++demande;
    let trouves;
    try { trouves = await chercher(mot); } catch { return fermer(); }
    if (n !== demande || motCle() !== mot) return;  // une frappe plus récente l'emporte
    choix = trouves; actif = 0;
    if (!choix.length) return fermer();
    liste.hidden = false; zone.setAttribute("aria-expanded", "true"); dessiner();
  }
  zone.addEventListener("input", maj);
  zone.addEventListener("blur", () => setTimeout(fermer, 100));
  zone.addEventListener("keydown", e => {
    if (liste.hidden) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault(); actif = (actif + (e.key === "ArrowDown" ? 1 : -1) + choix.length) % choix.length; dessiner();
    } else if ((e.key === "Enter" || e.key === "Tab") && !e.isComposing) {
      e.preventDefault(); e.stopImmediatePropagation(); inserer(choix[actif]);
    } else if (e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); fermer(); }
  }, true);
}
