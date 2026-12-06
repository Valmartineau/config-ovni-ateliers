// Menu latéral : ordre modifiable (glisser-déposer, ou ↑/↓ dans Réglages) et zone « Épinglés ».
import { api, el, ic, toast } from "./outils.js";
import { etatApp } from "./etat.js";

const menu = () => document.getElementById("menu");
const zoneItems = () => document.getElementById("menu-items");
let routesDefaut = [];   // ordre d'origine (index.html)
const MAX_EPINGLES = 12;

// ---------- bulle du menu réduit ----------
let bulle = null;
export function brancherBulle(it) {
  const montrer = () => {
    if (!menu().classList.contains("reduit")) return;
    bulle?.remove();
    const r = it.getBoundingClientRect();
    bulle = el("div", { class: "bulle-menu", role: "tooltip" }, it.getAttribute("title") || it.querySelector(".lib")?.textContent || "");
    bulle.style.top = (r.top + r.height / 2 - 14) + "px";
    document.body.append(bulle);
  };
  const cacher = () => { bulle?.remove(); bulle = null; };
  it.addEventListener("click", cacher);  // un épinglé retiré ne laisse pas sa bulle à l'écran
  it.addEventListener("mouseenter", montrer); it.addEventListener("focus", montrer);
  it.addEventListener("mouseleave", cacher); it.addEventListener("blur", cacher);
}

// ---------- ordre ----------
export const libelleRoute = r => zoneItems().querySelector(`[data-route="${r}"] .lib`)?.textContent || r;
export function ordreActuel() { return [...zoneItems().querySelectorAll(".it[data-route]")].map(a => a.dataset.route); }
export const ordreDefaut = () => [...routesDefaut];

export function appliquerOrdre(ordre) {
  const zone = zoneItems();
  const items = new Map([...zone.querySelectorAll(".it[data-route]")].map(a => [a.dataset.route, a]));
  const voulu = (ordre || []).filter(r => items.has(r));
  [...voulu, ...routesDefaut.filter(r => !voulu.includes(r))].forEach(r => zone.append(items.get(r)));
}

export async function enregistrerOrdre(ordre) {
  const avant = ordreActuel();
  appliquerOrdre(ordre);
  try { await api("/api/reglages/menu_ordre", { methode: "PUT", corps: { valeur: ordre } }); }
  catch (e) { appliquerOrdre(avant); toast("Ordre du menu non enregistré : " + e.message); return false; }
  etatApp.reglages.menu_ordre = ordre;
  return true;
}

function brancherGlisser() {
  const zone = zoneItems();
  let tire = null;
  zone.querySelectorAll(".it[data-route]").forEach(it => {
    it.draggable = true;
    it.addEventListener("dragstart", e => { tire = it; it.classList.add("tire"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/x-route", it.dataset.route); });
    it.addEventListener("dragend", () => { tire?.classList.remove("tire"); tire = null; zone.querySelectorAll(".depot-avant,.depot-apres").forEach(x => x.classList.remove("depot-avant", "depot-apres")); });
    it.addEventListener("dragover", e => {
      if (!tire || tire === it) return;
      e.preventDefault();
      const r = it.getBoundingClientRect(), avant = e.clientY < r.top + r.height / 2;
      it.classList.toggle("depot-avant", avant); it.classList.toggle("depot-apres", !avant);
    });
    it.addEventListener("dragleave", () => it.classList.remove("depot-avant", "depot-apres"));
    it.addEventListener("drop", e => {
      if (!tire || tire === it) return;
      e.preventDefault();
      const avant = it.classList.contains("depot-avant");
      it.classList.remove("depot-avant", "depot-apres");
      it.parentNode.insertBefore(tire, avant ? it : it.nextSibling);
      const voulu = ordreActuel();
      enregistrerOrdre(voulu).then(ok => { if (ok) toast("Ordre du menu enregistré."); });
    });
  });
}

// ---------- épingles ----------
const epingles = () => etatApp.reglages.epingles || [];
export const estEpingle = (genre, id) => epingles().some(p => p.genre === genre && p.id === id);
export const lienEpingle = p => p.genre === "projet" ? `#/projet/${encodeURIComponent(p.id)}` : `#/conversation/${p.id}`;

async function enregistrerEpingles(liste) {
  const avant = epingles();
  etatApp.reglages.epingles = liste; dessinerEpingles();
  try { await api("/api/reglages/epingles", { methode: "PUT", corps: { valeur: liste } }); }
  catch (e) { etatApp.reglages.epingles = avant; dessinerEpingles(); toast("Épingle non enregistrée : " + e.message); return false; }
  document.dispatchEvent(new CustomEvent("epingles"));
  return true;
}

export async function basculerEpingle(genre, id, titre) {
  if (estEpingle(genre, id)) return enregistrerEpingles(epingles().filter(p => !(p.genre === genre && p.id === id)));
  if (epingles().length >= MAX_EPINGLES) { toast(`${MAX_EPINGLES} épingles au plus : retire-en une d'abord.`); return false; }
  return enregistrerEpingles([...epingles(), { genre, id, titre: String(titre || id).replace(/\s+/g, " ").trim().slice(0, 80) || String(id).slice(0, 80) }]);
}

// Bouton 📌 réutilisable ; `titre` peut être une fonction (titre connu plus tard).
export function boutonEpingle(genre, id, titre, classe = "mini epingle-btn") {
  const b = el("button", { type: "button", class: classe });
  const maj = () => {
    if (b.dataset.pose && !b.isConnected) { document.removeEventListener("epingles", maj); return; }  // bouton disparu
    const on = estEpingle(genre, typeof id === "function" ? id() : id);
    const texte = on ? (classe.includes("bouton") ? "Épinglé" : "Désépingler") : "Épingler";
    b.replaceChildren(ic("epingle"), el("span", { class: classe.includes("bouton") ? "" : "sr" }, texte));
    b.setAttribute("aria-pressed", String(on)); b.title = on ? "Retirer du menu" : "Épingler dans le menu";
  };
  b.addEventListener("click", async e => {
    e.preventDefault(); e.stopPropagation();
    const i = typeof id === "function" ? id() : id;
    if (!i) { toast("Envoie d'abord un message : la conversation n'existe pas encore."); return; }
    await basculerEpingle(genre, i, typeof titre === "function" ? titre() : titre); maj();
  });
  document.addEventListener("epingles", maj);
  maj();
  requestAnimationFrame(() => { b.dataset.pose = "1"; });  // après insertion dans la page
  return b;
}

export function dessinerEpingles() {
  const zone = document.getElementById("zone-epingles");
  const liste = epingles();
  zone.replaceChildren(...(liste.length ? [el("div", { class: "section-menu" }, "Épinglés"), ...liste.map(p => {
    const a = el("a", { class: "it epingle", href: lienEpingle(p), title: p.titre },
      el("span", { class: "pas" }, ic(p.genre === "projet" ? "projets" : "bulle")), el("span", { class: "lib" }, p.titre),
      el("button", { type: "button", class: "desepingler", "aria-label": "Désépingler " + p.titre, title: "Désépingler",
        onclick: e => { e.preventDefault(); e.stopPropagation(); basculerEpingle(p.genre, p.id); } }, "✕"));
    brancherBulle(a);
    return a;
  })] : []));
  surligner();
}

// élément du menu correspondant à la page affichée
export function surligner() {
  const h = location.hash || "#/accueil";
  document.querySelectorAll("#zone-epingles .it").forEach(a => {
    const on = a.getAttribute("href") === h; a.classList.toggle("on", on);
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
}

export function initMenu(reglages) {
  routesDefaut = ordreActuel();
  menu().querySelectorAll(".it").forEach(brancherBulle);
  appliquerOrdre(reglages.menu_ordre);
  brancherGlisser();
  dessinerEpingles();
}
