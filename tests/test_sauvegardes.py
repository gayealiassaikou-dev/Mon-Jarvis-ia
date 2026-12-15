"""Sauvegarde automatique avant modification d'un fichier par Jarvis."""
from pathlib import Path
from unittest.mock import patch

from core import sauvegardes
from core.tools_fichiers import ecrire_fichier


def _sauvegardes():
    return Path.cwd() / "espace_travail" / ".sauvegardes"


def test_creation_ne_cree_pas_de_sauvegarde():
    resultat = ecrire_fichier("espace_travail/note.txt", "v1")

    assert resultat.startswith("Fichier")
    assert not _sauvegardes().exists()


def test_modification_sauvegarde_l_ancienne_version():
    ecrire_fichier("espace_travail/note.txt", "version 1")
    ecrire_fichier("espace_travail/note.txt", "version 2")

    copies = list(_sauvegardes().rglob("note.txt"))

    assert len(copies) == 1
    assert copies[0].read_text(encoding="utf-8") == "version 1"
    assert (Path.cwd() / "espace_travail" / "note.txt").read_text(
        encoding="utf-8"
    ) == "version 2"


def test_deux_modifications_donnent_deux_sauvegardes():
    ecrire_fichier("espace_travail/note.txt", "v1")
    ecrire_fichier("espace_travail/note.txt", "v2")
    ecrire_fichier("espace_travail/note.txt", "v3")

    copies = sorted(
        (p.read_text(encoding="utf-8") for p in _sauvegardes().rglob("note.txt"))
    )

    assert copies == ["v1", "v2"]


def test_le_dossier_de_sauvegarde_n_est_pas_sauvegarde_a_son_tour():
    chemin = "espace_travail/.sauvegardes/20260101-000000/x.txt"
    (Path.cwd() / "espace_travail" / ".sauvegardes" / "20260101-000000").mkdir(
        parents=True, exist_ok=True
    )
    ecrire_fichier(chemin, "v1")
    ecrire_fichier(chemin, "v2")

    assert len(list(_sauvegardes().rglob("x.txt"))) == 1


def test_sauvegarder_avant_ecriture_retourne_le_chemin():
    racine = str(Path.cwd())
    fichier = Path.cwd() / "espace_travail" / "cible.txt"
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_text("ancien", encoding="utf-8")

    copie = sauvegardes.sauvegarder_avant_ecriture(str(fichier), racine)

    assert copie is not None
    assert Path(copie).read_text(encoding="utf-8") == "ancien"
    assert sauvegardes.est_une_sauvegarde(copie, racine) is True


def test_sauvegarder_un_fichier_absent_ne_fait_rien():
    racine = str(Path.cwd())

    assert sauvegardes.sauvegarder_avant_ecriture(
        str(Path.cwd() / "espace_travail" / "absent.txt"), racine
    ) is None


def test_lister_sauvegardes():
    ecrire_fichier("espace_travail/note.txt", "v1")
    ecrire_fichier("espace_travail/note.txt", "v2")

    liste = sauvegardes.lister_sauvegardes(str(Path.cwd()))

    assert len(liste) == 1
    assert (Path.cwd() / "espace_travail" / ".sauvegardes" / liste[0]).is_dir()


def test_ecriture_refusee_ne_cree_pas_de_sauvegarde():
    resultat = ecrire_fichier("../hors.txt", "contenu")

    assert resultat.startswith("Erreur")
    assert not _sauvegardes().exists()


def test_echec_de_sauvegarde_annule_la_modification():
    cible = Path.cwd() / "espace_travail" / "note.txt"
    cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text("version originale", encoding="utf-8")
    with patch.object(sauvegardes, "sauvegarder_avant_ecriture", return_value=None):
        resultat = ecrire_fichier("espace_travail/note.txt", "nouveau contenu")
    assert resultat.startswith("Erreur")
    assert cible.read_text(encoding="utf-8") == "version originale"
