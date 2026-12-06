// Cas de web/js/accord-notif.js, exécutés par JavaScriptCore (voir test_accord_notif.py).
let n = 0;
function egal(obtenu, attendu, cas) {
  const a = JSON.stringify(obtenu), b = JSON.stringify(attendu);
  if (a !== b) throw new Error(`${cas} : obtenu ${a}, attendu ${b}`);
  n++;
}
egal(estLourde("ExitPlanMode", ""), true, "plan");
egal(estLourde("Bash", "rm -rf build"), true, "rm");
egal(estLourde("Bash", "sudo rm x"), true, "sudo rm");
egal(estLourde("Bash", "a && rm b"), true, "rm enchaîné");
egal(estLourde("Bash", "git push origin main"), true, "git push");
egal(estLourde("Bash", "npm run format"), false, "npm run");
egal(estLourde("Bash", "ls -la"), false, "ls");
egal(estLourde("Edit", "/tmp/rm.txt"), false, "fichier nommé rm");
egal(estLourde("Bash", ""), false, "vide");
egal(boutonsAccord("Bash", "ls").map(b => b.action), ["refuser", "valider"], "boutons courants");
egal(boutonsAccord("ExitPlanMode", "").map(b => b.action), ["refuser", "ouvrir"], "boutons lourds");
egal(boutonsAccord("Bash", "ls").map(b => b.title), ["Refuser", "Valider"], "titres");
// Relecture : un outil de connecteur (mail, agenda, drive…) ne se valide jamais depuis la notification.
egal(estLourde("mcp__claude_ai_Gmail__send_message", ""), true, "connecteur");
egal(estLourde("Task", ""), true, "outil inconnu");
egal(estLourde("Read", "/x"), false, "lecture");
egal(estLourde("Edit", "/x"), false, "modif");
egal(estLourde("Bash", "/bin/rm -rf x"), true, "/bin/rm");
egal(estLourde("Bash", "bash -c \"rm -rf x\""), true, "rm entre guillemets");
egal(estLourde("Bash", "git -C ~/x push"), true, "git -C push");
egal(estLourde("Bash", "git reset --hard HEAD~1"), true, "reset hard");
egal(estLourde("Bash", "git clean -fdx"), true, "clean");
egal(estLourde("Bash", "find . -name a -delete"), true, "find delete");
egal(estLourde("Bash", "npm publish"), true, "npm publish");
egal(estLourde("Bash", "gh pr create --fill"), true, "gh pr create");
egal(estLourde("Bash", "git status && git log"), false, "git courant");
// Texte de la notification : ligne 1 = ce que Claude veut faire, ligne 2 = la commande ; sans « Commande : ».
egal(corpsAccord("Commande : Supprimer le fichier test", "rm   /tmp/x.txt\n&& ls"), "Supprimer le fichier test\nrm /tmp/x.txt && ls", "commande");
egal(corpsAccord("Commande : ls -la", "ls -la"), "ls -la", "pas de doublon");
egal(corpsAccord("Propose son plan et demande ton accord pour passer à l'action", ""), "Propose son plan et demande ton accord pour passer à l'action", "plan sans détail");
egal(corpsAccord("Commande : x", "a".repeat(300)).split("\n")[1].length, 100, "commande coupée à 100");
egal(corpsAccord("Commande : x", "a".repeat(300)).endsWith("…"), true, "coupure signalée");
print("OK " + n);
