"""Chaque module JavaScript de l'interface se lit sans erreur de syntaxe (JavaScriptCore, présent sur tout Mac).
Les erreurs d'exécution hors navigateur (document absent…) sont ignorées : seule la syntaxe est jugée ici."""
import subprocess
from pathlib import Path

import pytest

JSC = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")
JS = sorted((Path(__file__).resolve().parent.parent / "web/js").glob("*.js"))


@pytest.mark.skipif(not JSC.exists(), reason="JavaScriptCore absent (pas un Mac)")
@pytest.mark.parametrize("fichier", JS, ids=lambda f: f.name)
def test_syntaxe(fichier):
    sortie = subprocess.run([str(JSC), "-m", str(fichier)], capture_output=True, text=True, timeout=30, cwd=fichier.parent)
    assert "SyntaxError" not in sortie.stdout + sortie.stderr, sortie.stdout + sortie.stderr
