from app import commandes


def skill(dossier, nom, description):
    (dossier / nom).mkdir(parents=True)
    (dossier / nom / "SKILL.md").write_text(f"---\nname: {nom}\ndescription: {description}\n---\n# {nom}\n", encoding="utf-8")


def test_descriptions_des_skills_utilisateur_et_des_plugins(tmp_path):
    skill(tmp_path / "claude" / "skills", "to-do", "Use quand l'utilisateur verse une idée dans sa file — capture, notation")
    skill(tmp_path / "plugin" / "skills", "brainstorming", "You MUST use this before any creative work. More text")
    d = commandes.descriptions(tmp_path / "claude", [{"name": "superpowers", "path": str(tmp_path / "plugin")}])
    assert d["to-do"] == "L'utilisateur verse une idée dans sa file", d
    assert d["superpowers:brainstorming"] == "You MUST use this before any creative work"


def test_liste_complete_et_triee(tmp_path):
    descr = {"to-do": "Noter une idée", "superpowers:brainstorming": "Avant tout travail créatif", "session-note": "Archiver"}
    noms = ["superpowers:brainstorming", "doctor", "compact", "to-do", "session-note", "config", "inconnue", "x; rm -rf /"]
    l = commandes.liste(noms, ["doctor"], descr, {"inconnue": "Fournie par Claude Code"})
    tete = [c["nom"] for c in l][:5]
    assert tete == ["session-note", "to-do", "superpowers:brainstorming", "compact", "inconnue"], \
        "skills de l'utilisateur, plugins, commandes de Claude Code, puis terminal (avec équivalent d'abord)"
    par_nom = {c["nom"]: c for c in l}
    assert "x; rm -rf /" not in par_nom, "les noms bizarres restent exclus"
    assert par_nom["compact"]["description"].startswith("Résumer")
    assert par_nom["inconnue"] == {"nom": "inconnue", "description": "Fournie par Claude Code", "genre": "commande"}
    assert par_nom["config"]["genre"] == "terminal" and par_nom["config"]["action"] == "#/reglages"
    assert par_nom["doctor"]["genre"] == "terminal" and par_nom["doctor"]["action"] is None
    assert par_nom["model"]["action"] == "modele", "les commandes du terminal sont toujours proposées"


def test_commande_sans_description_gardee():
    l = commandes.liste(["dataviz", "mystere"], [], {})
    par_nom = {c["nom"]: c for c in l}
    assert par_nom["dataviz"]["description"].startswith("Créer un graphique")
    assert par_nom["mystere"]["description"] == "Commande de Claude Code"


def test_sans_conversation_on_propose_les_skills_du_disque():
    l = commandes.liste(None, None, {"to-do": "Noter une idée"})
    assert {"nom": "to-do", "description": "Noter une idée", "genre": "skill"} in l
    assert any(c["nom"] == "compact" for c in l)
