// Boutons d'une notification « Claude attend ton accord ».
// Refuser est toujours possible ; Valider seulement pour une action courante, connue et sûre.
// Tout le reste (plan, connecteurs mail/agenda/drive, outil inconnu, commande destructrice ou qui publie)
// propose « Ouvrir » : la notification coupe le texte, on ne valide pas à l'aveugle.

// Liste blanche : outils dont la notification montre assez (fichier ou commande) pour décider.
const SURS = new Set(["Read", "Grep", "Glob", "Edit", "MultiEdit", "Write", "NotebookEdit", "WebFetch", "WebSearch", "Bash"]);

// ponytail: motifs courts. Plafond : une commande détournée (variable, script appelé) passe pour courante.
// Chemin d'upgrade : classer la gravité côté serveur (app/libelles.py) et l'envoyer avec l'accord.
const AVANT = String.raw`(^|[\s;&|(\`"'/\\])`;
const LOURD = [
  new RegExp(AVANT + String.raw`rm\s`),                    // rm, /bin/rm, "rm …", \rm
  /\bgit\b[^;&|]*\b(push|clean)\b/,                         // git push, git -C x push, git clean
  /\bgit\b[^;&|]*\breset\b[^;&|]*--hard\b/,
  /\bfind\b[^;&|]*-delete\b/,
  /\b(npm|yarn|pnpm)\s+publish\b/,
  /\bgh\s+(pr|release|repo|issue)\s+(create|delete|merge|edit)\b/,
];

export function estLourde(outil, detail) {
  if (!SURS.has(outil)) return true;
  return outil === "Bash" && LOURD.some(re => re.test(detail || ""));
}

export function boutonsAccord(outil, detail) {
  return [{ action: "refuser", title: "Refuser" },
    estLourde(outil, detail) ? { action: "ouvrir", title: "Ouvrir" } : { action: "valider", title: "Valider" }];
}

// Texte de la notification : ligne 1 = ce que Claude veut faire, ligne 2 = la commande ou le fichier.
// Le préfixe « Commande : » est retiré (la notification dit déjà qu'il s'agit d'un accord).
const couper = (t, max) => t.length > max ? t.slice(0, max - 1) + "…" : t;
export function corpsAccord(texte, detail) {
  const quoi = (texte || "").replace(/^Commande : /, "").replace(/\s+/g, " ").trim();
  const cmd = (detail || "").replace(/\s+/g, " ").trim();
  return [couper(quoi, 80), cmd && cmd !== quoi ? couper(cmd, 100) : ""].filter(Boolean).join("\n");
}
