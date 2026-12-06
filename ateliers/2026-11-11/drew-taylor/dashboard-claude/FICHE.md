# Mon Claude — dashboard local pour Claude Code

- **Auteur** : Drew Taylor
- **Atelier** : 2026-11-11
- **Licence** : CC BY 4.0
- **État** : ça marche (utilisé au quotidien sur Mac ; non testé sous Windows ni Linux)

## Le besoin

Se servir de Claude Code au quotidien sans passer par le terminal.
Pour quelqu'un qui débute en code et veut une seule interface pour le travail et le perso :
ses conversations, ses tâches, son agenda, d'un coup d'œil.

## Ce que ça fait

- Un accueil en widgets : conversations récentes, action rapide, to-do, agenda, quota restant.
- Des conversations avec Claude Code en direct, avec choix du modèle et du mode (Demander, Modifs auto, Plan, Auto).
- Les demandes d'accord de Claude (fichiers, commandes) et ses questions à choix, affichées comme des boutons.
- Des dossiers à ouvrir à Claude (y compris Google Drive ou iCloud, après confirmation), des pièces jointes (PDF, images).
- Des notifications quand Claude a répondu ou attend une réponse.
- Tout tourne sur le Mac : le serveur n'écoute que sur la machine. Les données restent dans `~/.dashboard-claude`.

## L'interface

Une page web locale (http://127.0.0.1:8765), ou une vraie application Mac avec sa fenêtre et son icône dans le Dock.
Dictée au micro possible (transcrite sur le Mac, avec whisper-cpp).

## Pour le relancer

Il faut un Mac, un abonnement Claude Pro ou Max, Claude Code installé et connecté, Python 3.10 ou plus.

```bash
cd ateliers/2026-11-11/drew-taylor/dashboard-claude
./verifier.sh        # bilan : ce qui manque et comment le corriger
./installer.sh       # installe et démarre tout seul à l'ouverture de session
```

Application Mac : `./outils/construire-app.sh`, puis ouvrir le `.dmg` créé dans `dist/`.
Pas à pas complet : `INSTALLATION.md`.

## Ce qui a coincé

- Les pièces jointes lourdes (PDF) dépassaient la mémoire tampon prévue par défaut : il a fallu l'agrandir.
- Afficher le quota restant : Claude Code ne le donne pas directement ; le serveur lance `/usage` au plus toutes les 3 minutes.
- Mac uniquement : le démarrage automatique et l'application utilisent des outils propres à macOS.

## Ce qui a servi

- Claude Code et le Claude Agent SDK (Anthropic).
- Bibliothèques Python, installées à part via `requirements.txt`, non recopiées ici :
  FastAPI (MIT), Uvicorn (BSD-3), httpx (BSD-3), icalendar (BSD-2), python-multipart (Apache-2.0),
  recurring-ical-events (LGPL-3.0), Claude Agent SDK (MIT).
- whisper-cpp (MIT) pour la dictée, facultatif, installé à part.
- Aucun code, image ni police repris d'ailleurs dans ce dossier.
