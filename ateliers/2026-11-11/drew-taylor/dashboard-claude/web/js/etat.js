// État partagé entre les pages (évite les imports circulaires).
export const etatApp = {
  reglages: {},
  brouillon: "",              // texte à reprendre dans une nouvelle conversation
  conversationActive: null,   // id de la conversation affichée
  fermetures: [],             // ferment les WebSockets des conversations affichées quand on quitte la page
  derniereConversation: null, // dernière conversation ouverte seule (pour « ouvrir à côté » depuis l'historique)
  majCompteurs: () => {},
};

export function aller(hash) { location.hash = hash; }
