"""Regressions offline pour les preuves de cristallisation."""
import json
from unittest.mock import patch

import pytest
from core import crystallization


def test_refuse_succes_contradictoire(tmp_path):
    chemin = tmp_path / "cristallisation.json"
    with patch.object(crystallization, "CHEMIN", str(chemin)):
        assert crystallization.enregistrer_sequence("creer rapport", [
            {"outil": "ecrire_fichier", "arguments": {"chemin": "a"},
             "statut": "echec_execution", "execute": True,
             "verification": {"verifie": False}}
        ]) is None
        assert not chemin.exists()


def test_requiert_execution_statut_et_verification_coherents(tmp_path):
    chemin = tmp_path / "cristallisation.json"
    entree = {"outil": "lire_fichier", "arguments": {"chemin": "a"},
              "statut": "succes", "execute": True,
              "verification": {"verifie": True}}
    with patch.object(crystallization, "CHEMIN", str(chemin)):
        assert crystallization.enregistrer_sequence("lire rapport", [entree])
        assert json.loads(chemin.read_text())["sequences"]


def test_donnees_corrompues_ne_sont_pas_reinitialisees(tmp_path):
    chemin = tmp_path / "cristallisation.json"
    chemin.write_text("corrompu")
    with patch.object(crystallization, "CHEMIN", str(chemin)):
        with pytest.raises(ValueError):
            crystallization._charger()
    assert chemin.read_text() == "corrompu"
