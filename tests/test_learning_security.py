"""Protection et recuperation locale des donnees d'apprentissage."""
import json
from unittest.mock import patch

import pytest
from core import learning


def test_erreur_de_lecture_ne_reinitialise_pas_le_fichier(tmp_path):
    chemin = tmp_path / "apprentissage.json"
    chemin.write_text("incomplet")
    with patch.object(learning, "CHEMIN", str(chemin)):
        with pytest.raises(ValueError):
            learning._charger()
    assert chemin.read_text() == "incomplet"


def test_recupere_copie_de_sauvegarde_valide(tmp_path):
    chemin = tmp_path / "apprentissage.json"
    chemin.write_text("incomplet")
    attendu = {"echecs": [{"erreur": "x"}], "solutions": []}
    (tmp_path / "apprentissage.json.bak").write_text(json.dumps(attendu))
    with patch.object(learning, "CHEMIN", str(chemin)):
        assert learning._charger() == attendu
    assert chemin.read_text() == "incomplet"


def test_sauvegarde_atomique_et_copie_de_reprise(tmp_path):
    chemin = tmp_path / "apprentissage.json"
    with patch.object(learning, "CHEMIN", str(chemin)):
        learning._sauvegarder({"echecs": [], "solutions": []})
        learning._sauvegarder({"echecs": [{"erreur": "x"}], "solutions": []})
    assert json.loads((tmp_path / "apprentissage.json.bak").read_text()) == {"echecs": [], "solutions": []}
    assert not list(tmp_path.glob(".apprentissage-*"))
