// Service worker de Mon Claude : notifications d'accord avec boutons (Refuser / Valider / Ouvrir).
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

// Clic sur la notification ou sur un de ses boutons : chaque fenêtre ouverte dit si elle détient la carte
// d'accord (accusé par MessageChannel). Celle qui la détient répond au serveur, par le même chemin qu'un clic.
// Aucune ne l'a (page quittée) : on mène la première fenêtre à la conversation, sans rien envoyer.
function demander(fenetre, message) {
  return new Promise(ok => {
    const canal = new MessageChannel();
    canal.port1.onmessage = e => ok(e.data === true);
    fenetre.postMessage(message, [canal.port2]);
    setTimeout(() => ok(false), 1500);  // fenêtre qui ne répond pas (onglet gelé, page sans le module)
  });
}

self.addEventListener("notificationclick", e => {
  e.notification.close();
  const { id, lien } = e.notification.data || {};
  const action = e.action || "";  // "" = clic sur le corps de la notification
  e.waitUntil((async () => {
    const fenetres = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const reponses = await Promise.all(fenetres.map(f => demander(f, { type: "accord-notif", id, action })));
    const detentrice = fenetres[reponses.indexOf(true)];
    if (detentrice) {
      if (action !== "valider" && action !== "refuser") await detentrice.focus();
      return;
    }
    if (fenetres.length) {
      fenetres[0].postMessage({ type: "accord-aller", lien, action });
      await fenetres[0].focus();
    } else await self.clients.openWindow("/" + (lien || ""));
  })());
});
