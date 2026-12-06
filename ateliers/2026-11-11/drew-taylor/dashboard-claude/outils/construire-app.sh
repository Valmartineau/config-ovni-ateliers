#!/bin/bash
# Construit « Mon Claude.app » (vraie fenêtre Mac) et son installeur « Mon-Claude-<version>.dmg ».
#
#   ./outils/construire-app.sh            → dist/Mon Claude.app et dist/Mon-Claude-<version>.dmg
#
# Hors ligne : n'utilise que des outils fournis avec macOS (swiftc, hdiutil, codesign).
# Embarque la version ENREGISTRÉE dans git (comme installer.sh), jamais des fichiers en cours de modification.
# Python et ses bibliothèques ne sont pas embarqués : l'app les prépare à sa première ouverture
# (~/Library/Application Support/Mon Claude). Tes données restent dans ~/.dashboard-claude.
set -euo pipefail
cd "$(dirname "$0")/.."

[ "$(uname -s)" = "Darwin" ] || { echo "À construire sur un Mac."; exit 1; }
command -v swiftc >/dev/null || { echo "swiftc introuvable : xcode-select --install"; exit 1; }
if [ -n "$(git status --porcelain -- app web installation requirements.txt verifier.sh mac)" ]; then
  echo "✘ Des changements ne sont pas enregistrés (commit). L'app embarque la version enregistrée dans git :"
  echo "  enregistre-les d'abord, sinon l'app ne les contiendrait pas."
  exit 1
fi

VERSION="$(date +%Y.%m.%d)-$(git rev-parse --short HEAD)"
DIST="dist"
APPLI="$DIST/Mon Claude.app"
rm -rf "$APPLI" "$DIST/dmg"
mkdir -p "$APPLI/Contents/MacOS" "$APPLI/Contents/Resources/dashboard"

# 1. Code du dashboard (seulement ce qui sert à le faire tourner)
git archive HEAD app web installation requirements.txt verifier.sh LICENSE | tar -x -C "$APPLI/Contents/Resources/dashboard"

# 2. Programme de la fenêtre : Apple Silicon et Intel
swiftc -swift-version 5 -O -target arm64-apple-macos13.0 -o "$DIST/MonClaude-arm64" mac/MonClaude.swift
swiftc -swift-version 5 -O -target x86_64-apple-macos13.0 -o "$DIST/MonClaude-x86_64" mac/MonClaude.swift
lipo -create -output "$APPLI/Contents/MacOS/MonClaude" "$DIST/MonClaude-arm64" "$DIST/MonClaude-x86_64"
rm -f "$DIST/MonClaude-arm64" "$DIST/MonClaude-x86_64"

# 3. Icône et description de l'app
cp installation/icone.icns "$APPLI/Contents/Resources/AppIcon.icns"
sed "s/__VERSION__/$VERSION/g" mac/Info.plist > "$APPLI/Contents/Info.plist"
plutil -lint "$APPLI/Contents/Info.plist" >/dev/null

# 4. Signature locale (sans compte développeur Apple)
codesign --force --deep --sign - "$APPLI"
codesign --verify --deep --strict "$APPLI"

# 5. Installeur DMG : l'app + un raccourci vers Applications + mode d'emploi
mkdir -p "$DIST/dmg"
cp -R "$APPLI" "$DIST/dmg/"
ln -s /Applications "$DIST/dmg/Applications"
cp mac/LISEZMOI.txt "$DIST/dmg/Lisez-moi.txt"
DMG="$DIST/Mon-Claude-$VERSION.dmg"
rm -f "$DMG"
# « Ressource occupée » arrive parfois juste après la copie (indexation Spotlight) : un second essai suffit
hdiutil create -volname "Mon Claude" -srcfolder "$DIST/dmg" -ov -format UDZO "$DMG" >/dev/null \
  || { sleep 3; hdiutil create -volname "Mon Claude" -srcfolder "$DIST/dmg" -ov -format UDZO "$DMG" >/dev/null; }
hdiutil verify "$DMG" >/dev/null
rm -rf "$DIST/dmg"
echo "✔ $APPLI"
echo "✔ $DMG ($(du -h "$DMG" | cut -f1))"
