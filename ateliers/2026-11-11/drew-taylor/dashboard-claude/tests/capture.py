"""Capture d'écran d'une page du dashboard, après un script facultatif (vérification à l'œil des lots).

Usage : python tests/capture.py <#/route> <fichier.png> [script JS] [largeur]
Affiche aussi les erreurs JavaScript de la page et la valeur renvoyée par le script.
Cible : DASHBOARD_TEST_URL (ex. http://127.0.0.1:8767/ pour l'instance d'essai).
"""
import asyncio
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from navigateur import BASE, ouvrir  # noqa: E402


async def principal(route, fichier, script, largeur):
    chrome, page = await ouvrir(largeur=largeur, hauteur=1000)
    try:
        await page.aller(BASE + route)
        await page.attendre("!document.body.innerText.includes('Chargement…')", 20)
        valeur = await page.js(script) if script else None
        await asyncio.sleep(0.8)
        await page.capture(fichier)
        print(json.dumps({"valeur": valeur, "erreurs_js": page.erreurs}, ensure_ascii=False, indent=1)[:3000])
    finally:
        chrome.terminate()


if __name__ == "__main__":
    a = sys.argv[1:]
    asyncio.run(principal(a[0], a[1], a[2] if len(a) > 2 else "", int(a[3]) if len(a) > 3 else 1400))
