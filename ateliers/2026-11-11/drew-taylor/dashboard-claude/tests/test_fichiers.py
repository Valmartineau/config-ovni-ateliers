import subprocess

from app.fichiers import chercher, lister


def test_lister_hors_git_ignore_caches_et_dossiers_lourds(tmp_path):
    (tmp_path / "plans").mkdir(); (tmp_path / "plans" / "socle.f3d").write_text("x")
    (tmp_path / ".cache").mkdir(); (tmp_path / ".cache" / "secret").write_text("x")
    (tmp_path / "node_modules").mkdir(); (tmp_path / "node_modules" / "lib.js").write_text("x")
    (tmp_path / "notes.md").write_text("x")
    assert sorted(lister(str(tmp_path))) == ["notes.md", "plans/socle.f3d"]


def test_lister_depot_git_respecte_gitignore(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".gitignore").write_text("data/\n")
    (tmp_path / "data").mkdir(); (tmp_path / "data" / "perso.db").write_text("x")
    (tmp_path / "app.py").write_text("x")
    assert sorted(lister(str(tmp_path))) == [".gitignore", "app.py"]


def test_chercher_nom_d_abord():
    chemins = ["docs/serveur-notes.md", "app/serveur.py", "tests/test_serveur.py", "README.md"]
    assert chercher(chemins, "serv")[:2] == ["app/serveur.py", "docs/serveur-notes.md"]
    assert chercher(chemins, "SERVEUR.PY") == ["app/serveur.py", "tests/test_serveur.py"]
    assert len(chercher(chemins, "")) == 4
