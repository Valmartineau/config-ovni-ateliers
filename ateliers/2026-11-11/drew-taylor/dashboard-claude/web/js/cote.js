// Deux conversations côte à côte : #/cote/<id ou nouvelle>/<id ou nouvelle>.
// Chaque panneau est une conversation complète (sa propre connexion) : les deux peuvent travailler en même temps.
import { el, toast } from "./outils.js";
import { pageConversation } from "./conversation.js";

const UUID = /^[0-9a-f-]{36}$/;

export async function pageCote(vue, a, b) {
  const ids = [a, b].map(x => (x && UUID.test(x) ? x : null));
  if (ids[0] && ids[0] === ids[1]) {
    toast("Cette conversation est déjà ouverte : choisis-en une autre pour l'autre panneau.");
    ids[1] = null;
  }
  const route = () => `#/cote/${ids[0] || "nouvelle"}/${ids[1] || "nouvelle"}`;
  history.replaceState(null, "", route());
  const panneaux = [el("section", { class: "panneau", "aria-label": "Conversation de gauche" }), el("section", { class: "panneau", "aria-label": "Conversation de droite" })];
  vue.replaceChildren(el("div", { class: "cote-a-cote" }, ...panneaux));
  const ouvrir = i => pageConversation(panneaux[i], ids[i], null, {
    cote: i ? "d" : "g",
    surSession: id => { ids[i] = id; history.replaceState(null, "", route()); },
    fermer: () => { location.hash = ids[1 - i] ? `#/conversation/${ids[1 - i]}` : "#/nouvelle"; },
    changer: id => {
      if (id && id === ids[1 - i]) { toast("Elle est déjà ouverte dans l'autre panneau."); return; }
      const n = [...ids]; n[i] = id;
      location.hash = `#/cote/${n[0] || "nouvelle"}/${n[1] || "nouvelle"}`;
    },
  });
  await Promise.all([ouvrir(0), ouvrir(1)]);
  panneaux[ids[1] ? 0 : 1].querySelector("textarea")?.focus();
}
