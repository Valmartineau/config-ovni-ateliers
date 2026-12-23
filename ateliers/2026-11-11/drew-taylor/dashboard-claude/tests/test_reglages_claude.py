import json

from app.reglages_claude import resumer


def test_resume_lecture_seule_sans_secrets(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({
        "permissions": {"allow": ["Bash(git status)"], "deny": ["Bash(rm -rf *)"], "ask": [], "defaultMode": "acceptEdits"},
        "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 ~/.claude/hooks/garde.py"}]}]},
        "env": {"API_SECRET": "sk-ne-doit-pas-sortir"}, "model": "opus", "enabledPlugins": {"a@b": True, "c@d": False}}))
    (tmp_path / "settings.local.json").write_text("{ pas du json")
    avant = (tmp_path / "settings.json").read_text()
    r = resumer(tmp_path)
    assert len(r["sources"]) == 1, "un fichier illisible est ignoré, pas une erreur"
    s = r["sources"][0]
    assert s["regles"]["deny"] == ["Bash(rm -rf *)"] and s["mode"] == "Modifs auto" and s["modele"] == "opus"
    assert s["hooks"] == [{"evenement": "PreToolUse", "filtre": "Bash", "commande": "python3 ~/.claude/hooks/garde.py"}]
    assert s["plugins_actifs"] == ["a@b"] and s["variables"] == ["API_SECRET"]
    assert "sk-ne-doit-pas-sortir" not in json.dumps(r), "jamais la valeur d'une variable d'environnement"
    assert (tmp_path / "settings.json").read_text() == avant, "lecture seule"


def test_dossier_vide(tmp_path):
    assert resumer(tmp_path) == {"sources": []}
