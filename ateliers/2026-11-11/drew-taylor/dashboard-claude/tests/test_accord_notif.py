"""Choix des boutons d'une notification d'accord (JavaScript) testé avec JavaScriptCore, présent sur tout Mac."""
import re
import subprocess
from pathlib import Path

import pytest

JSC = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")
RACINE = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(not JSC.exists(), reason="JavaScriptCore absent (pas un Mac)")
def test_boutons_selon_la_gravite(tmp_path):
    source = (RACINE / "web/js/accord-notif.js").read_text(encoding="utf-8")
    source = re.sub(r"^export ", "", source, flags=re.M)
    script = tmp_path / "accord.js"
    script.write_text(source + "\n" + (RACINE / "tests/accord_notif_cas.js").read_text(encoding="utf-8"), encoding="utf-8")
    sortie = subprocess.run([str(JSC), str(script)], capture_output=True, text=True, timeout=30)
    assert sortie.stdout.strip().endswith("OK 30"), sortie.stdout + sortie.stderr
