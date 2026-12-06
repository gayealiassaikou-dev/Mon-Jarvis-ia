"""Tests cibles du correctif planificateur (0 appel LLM)."""
import os
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import reasoning
from core.deterministic_actions import tenter
from core.jarvis import Jarvis


class TestFixPlanificateur(unittest.TestCase):
    def test_demande_fichier_simple_reste_simple(self):
        req = (
            'Écris le fichier espace_travail/mini_test/bonjour.py avec '
            'exactement ce contenu : print("Bonjour Sam Sarr") puis '
            'print(2+3). Ne fais rien d\'autre.'
        )
        analyse = reasoning.analyser(req)
        self.assertEqual(len(analyse["objectifs"]), 1)
        self.assertEqual(analyse["complexite"], "simple")
        self.assertFalse(
            Jarvis._demande_complexe_a_planifier(
                {
                    "complexite": analyse["complexite"],
                    "raisonnement": {"objectifs": analyse["objectifs"]},
                }
            )
        )

    def test_deterministe_ecrit_fichier_avec_contenu_colon(self):
        chemin = "espace_travail/_test_fix_planificateur.py"
        req = (
            'Écris le fichier ' + chemin +
            ' avec exactement ce contenu : print("Bonjour Sam Sarr") puis '
            'print(2+3). Ne fais rien d\'autre.'
        )
        r = tenter(
            req,
            agent="01_developpeur",
            outils_autorises=["ecrire_fichier"],
        )
        self.assertTrue(r and r["ok"])
        self.assertEqual(
            r["contenu"], 'print("Bonjour Sam Sarr") puis print(2+3)'
        )
        with open(chemin, encoding="utf-8") as f:
            self.assertEqual(f.read(), r["contenu"])
        os.remove(chemin)
        parent = os.path.dirname(chemin)
        if os.path.isdir(parent) and not os.listdir(parent):
            os.rmdir(parent)

    def test_jarvis_ne_cree_pas_de_mission_pendant_sous_tache(self):
        from core.mission_manager import MissionManager

        jarvis = Jarvis()
        jarvis._execution_sous_tache = True
        jarvis.mission_manager = Mock()
        jarvis.mission_manager.creer_mission.return_value = {"id": "m_test"}
        jarvis.command_manager = Mock()
        jarvis.command_manager.traiter.return_value = "Commande inconnue"
        jarvis.local_brain = Mock()
        jarvis.local_brain.repondre.return_value = None
        jarvis.memory_manager = Mock()
        jarvis.memory_manager.obtenir_historique_recent.return_value = []
        jarvis.memory_manager.rechercher_souvenirs_pertinents.return_value = []
        jarvis.decision_engine = Mock()
        jarvis.decision_engine.decider.return_value = {
            "agent": "01_developpeur",
            "complexite": "simple",
            "analyse": {
                "risques": "faible",
                "validation_requise": True,
                "resume": "ecriture",
            },
            "outils_suggeres": ["ecrire_fichier"],
            "raisonnement": {
                "objectifs": ["ecris le fichier"],
                "clarification_necessaire": False,
            },
        }
        jarvis.decision_engine.obtenir_contexte_agent.return_value = ""
        jarvis.decision_engine.outils_disponibles = []
        jarvis.coordination_manager = Mock()
        jarvis.ai_engine = Mock()
        jarvis.ai_engine.demander.return_value = "Action effectuee."
        jarvis.ai_engine.derniers_resultats_outils = []
        jarvis.validation_manager = Mock()
        jarvis.validation_manager.corrections_utilisees = 0
        jarvis.validation_manager.valider.return_value = {
            "valide": True, "avertissement": None
        }
        jarvis.contexte = ""
        jarvis.contexte_faits = ""
        jarvis.logger = Mock()

        with patch("core.jarvis.lire_etat_projets_taches", return_value={"projets": []}), \
             patch("core.jarvis._obtenir_nom_projet_actif", return_value=None), \
             patch("core.deterministic_actions.tenter", return_value=None):
            reponse = jarvis.traiter_commande(
                "ecris le fichier espace_travail/x.txt avec le contenu OK",
                retourner_reponse=True,
            )

        jarvis.mission_manager.creer_mission.assert_not_called()


if __name__ == "__main__":
    unittest.main()
