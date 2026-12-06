import pytest
from app import taches

EXEMPLE = """# Tâches
Une note libre que l'utilisateur a écrite à la main.

## Pro
- [ ] Commander les plaques de liège !haute
- [x] Choisir l'ambiance
## Perso
- [ ] Rappeler le menuisier !basse
"""


@pytest.fixture
def fichier(tmp_path):
    f = tmp_path / "taches.md"
    f.write_text(EXEMPLE, encoding="utf-8")
    return f


def test_lit_sections_priorites_et_etat(fichier):
    t = taches.lire(fichier)["taches"]
    assert [(x["section"], x["texte"], x["priorite"], x["fait"]) for x in t] == [
        ("Pro", "Commander les plaques de liège", "haute", False),
        ("Pro", "Choisir l'ambiance", "moyenne", True),
        ("Perso", "Rappeler le menuisier", "basse", False),
    ], "les trois tâches doivent être lues avec section, priorité et état"


def test_fichier_absent_donne_une_liste_vide(tmp_path):
    assert taches.lire(tmp_path / "absent.md")["taches"] == []


def test_ajout_dans_la_bonne_section_sans_perdre_les_lignes_libres(fichier):
    nouvelle = taches.ajouter(fichier, "Préparer l'atelier", "Pro", "haute")
    texte = fichier.read_text(encoding="utf-8")
    assert "Une note libre que l'utilisateur a écrite à la main." in texte, "une ligne libre a été perdue"
    assert "- [ ] Préparer l'atelier !haute\n## Perso" in texte, "la tâche doit aller à la fin de la section Pro"
    assert nouvelle["texte"] == "Préparer l'atelier" and nouvelle["section"] == "Pro"


def test_ajout_cree_le_fichier_et_la_section(tmp_path):
    f = tmp_path / "sous" / "taches.md"
    taches.ajouter(f, "Coiffeur", "Perso")
    assert [x["texte"] for x in taches.lire(f)["taches"]] == ["Coiffeur"]


def test_ajout_refuse_vide_trop_long_et_section_inconnue(fichier):
    for args in (("   ", "Pro"), ("x" * 301, "Pro"), ("ok", "Vacances")):
        with pytest.raises(ValueError):
            taches.ajouter(fichier, *args)
    with pytest.raises(ValueError):
        taches.ajouter(fichier, "ok", "Pro", "urgente")


def test_basculer_coche_puis_decoche_et_garde_le_meme_id(fichier):
    t = taches.lire(fichier)["taches"][0]
    cochee = taches.basculer(fichier, t["id"])
    assert cochee["fait"] is True and cochee["id"] == t["id"], "l'id doit rester stable quand on coche"
    assert taches.basculer(fichier, t["id"])["fait"] is False


def test_modification_a_la_main_entre_deux_actions_est_respectee(fichier):
    t = taches.lire(fichier)["taches"][2]
    # L'utilisateur ajoute une ligne à la main pendant que le dashboard est ouvert
    fichier.write_text(fichier.read_text(encoding="utf-8") + "- [ ] Ajoutée à la main\n", encoding="utf-8")
    taches.basculer(fichier, t["id"])
    texte = fichier.read_text(encoding="utf-8")
    assert "- [ ] Ajoutée à la main" in texte, "la ligne ajoutée à la main a été écrasée"
    assert "- [x] Rappeler le menuisier !basse" in texte


def test_tache_disparue_signalee(fichier):
    t = taches.lire(fichier)["taches"][0]
    fichier.write_text("# Tâches\n## Pro\n", encoding="utf-8")
    with pytest.raises(taches.TacheIntrouvable):
        taches.basculer(fichier, t["id"])


def test_supprimer_ne_retire_que_la_ligne_visee(fichier):
    t = taches.lire(fichier)["taches"][1]
    taches.supprimer(fichier, t["id"])
    restantes = [x["texte"] for x in taches.lire(fichier)["taches"]]
    assert restantes == ["Commander les plaques de liège", "Rappeler le menuisier"]


def test_fiches_ice_lues_en_lecture_seule(fichier, tmp_path):
    ice = tmp_path / "todo.md"
    ice.write_text("## File\n### [ICE 60] Brancher le NAS  — ajouté 2026-11-12\n**Objectif** : …\n", encoding="utf-8")
    assert taches.lire(fichier, ice)["ice"] == [{"score": 60, "titre": "Brancher le NAS"}]


def test_modifier_texte_priorite_echeance_sans_toucher_le_reste(fichier):
    t = taches.lire(fichier)["taches"][0]
    m = taches.modifier(fichier, t["id"], texte="Commander le liège", priorite="basse", echeance="2026-11-20")
    assert (m["texte"], m["priorite"], m["echeance"], m["section"]) == ("Commander le liège", "basse", "2026-11-20", "Pro")
    contenu = fichier.read_text(encoding="utf-8")
    assert "- [ ] Commander le liège @2026-11-20 !basse" in contenu
    assert "Une note libre que l'utilisateur a écrite à la main." in contenu, "les lignes inconnues restent"
    m2 = taches.modifier(fichier, m["id"], echeance="")
    assert m2["echeance"] == "" and "@2026" not in fichier.read_text(encoding="utf-8")


def test_changer_de_section_garde_l_etat_fait(fichier):
    t = taches.lire(fichier)["taches"][1]  # « Choisir l'ambiance », cochée, en Pro
    m = taches.modifier(fichier, t["id"], section="Perso")
    assert m["section"] == "Perso" and m["fait"] is True
    assert [x["texte"] for x in taches.lire(fichier)["taches"] if x["section"] == "Perso"] == ["Rappeler le menuisier", "Choisir l'ambiance"]


def test_modifier_refuse_les_valeurs_invalides(fichier):
    t = taches.lire(fichier)["taches"][0]
    for k in ({"texte": "  "}, {"section": "Ailleurs"}, {"priorite": "urgente"}, {"echeance": "demain"}):
        with pytest.raises(ValueError):
            taches.modifier(fichier, t["id"], **k)
    with pytest.raises(taches.TacheIntrouvable):
        taches.modifier(fichier, "inconnu", texte="x")


def test_texte_qui_ressemble_a_une_priorite_reste_intact(fichier):
    a = taches.ajouter(fichier, "Lire le chapitre !haute", "Perso", "moyenne")
    assert a["texte"].startswith("Lire le chapitre !haute") and a["priorite"] == "moyenne"



def test_titre_de_section_avec_espaces_finaux(tmp_path):
    f = tmp_path / "t.md"
    f.write_text("# Tâches\n## Pro  \n- [ ] Une\n## Perso\n", encoding="utf-8")
    taches.ajouter(f, "Deux", "Pro")
    assert f.read_text(encoding="utf-8").count("## Pro") == 1, "pas de seconde section Pro"
    assert [t["texte"] for t in taches.lire(f)["taches"]] == ["Une", "Deux"]


def test_deplacer_ne_modifie_pas_le_texte(tmp_path):
    f = tmp_path / "t.md"
    f.write_text("## Pro\n## Perso\n- [ ] Envoyer !haute @2026-11-20\n", encoding="utf-8")
    t = taches.lire(f)["taches"][0]
    assert (t["texte"], t["echeance"]) == ("Envoyer !haute", "2026-11-20")
    m = taches.modifier(f, t["id"], section="Pro")
    assert m["texte"] == "Envoyer !haute" and "Envoyer !haute @2026-11-20" in f.read_text(encoding="utf-8")


def test_echeance_au_format_strict(fichier):
    t = taches.lire(fichier)["taches"][0]
    for mauvais in ("20261120", "2026-W47-5", "2026-02-30"):
        with pytest.raises(ValueError):
            taches.modifier(fichier, t["id"], echeance=mauvais)


def test_lien_symbolique_preserve(tmp_path):
    vrai = tmp_path / "vault" / "taches.md"
    vrai.parent.mkdir()
    vrai.write_text("## Pro\n## Perso\n", encoding="utf-8")
    vrai.chmod(0o644)
    lien = tmp_path / "taches.md"
    lien.symlink_to(vrai)
    taches.ajouter(lien, "Via le lien", "Pro")
    assert lien.is_symlink(), "le lien n'est pas remplacé par un fichier"
    assert "Via le lien" in vrai.read_text(encoding="utf-8")
    assert vrai.stat().st_mode & 0o777 == 0o644, "droits conservés"
