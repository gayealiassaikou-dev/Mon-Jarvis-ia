"""Tests du planificateur : validation des plans, repli local, erreurs.

Aucune sous-tache de verification generique ne doit etre ajoutee : chaque
outil prouve deja son resultat. Une erreur interne de normalisation ne doit
pas etre confondue avec une erreur du LLM.
"""
import json
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import reasoning
from core.agent_permissions import PERMISSIONS_AGENTS
from core.mission_manager import MissionManager
from core.mission_planner import (
    _normaliser_plan,
    _plan_local,
    planifier,
)


class TestValidationDePlan(unittest.TestCase):
    def test_plan_invalide_est_assaini(self):
        plan = [
            # Agent inconnu et dependance vers une sous-tache future.
            {"agent": "agent_inconnu", "objectif": "corriger le bug",
             "dependances": [2]},
            # Objectif vide : retire.
            {"agent": "01_developpeur", "objectif": ""},
            # Verification concrete : conservee.
            {"agent": "08_testeur_ia", "objectif": "verifier le correctif",
             "dependances": [0]},
            # Doublon de la sous-tache 0 : retire.
            {"agent": "01_developpeur", "objectif": "corriger le bug",
             "dependances": []},
        ]

        valides = _normaliser_plan(plan, "corrige le bug")

        self.assertEqual(len(valides), 2)
        self.assertTrue(all(item["objectif"] for item in valides))
        self.assertTrue(
            all(item["agent"] in PERMISSIONS_AGENTS for item in valides)
        )
        self.assertEqual(valides[1]["dependances"], [0])
        self.assertLess(valides[1]["dependances"][0], 1)

    def test_aucune_verification_automatique_pour_une_action(self):
        plan = [{"agent": "01_developpeur", "objectif": "ecrire le module",
                 "dependances": []}]

        valides = _normaliser_plan(plan, "ecris le module")

        self.assertEqual(len(valides), 1)
        self.assertNotEqual(valides[-1]["agent"], "08_testeur_ia")

    def test_verification_generique_retiree(self):
        plan = [
            {"agent": "01_developpeur", "objectif": "ecrire le module",
             "dependances": []},
            {"agent": "08_testeur_ia",
             "objectif": (
                 "Verifier le resultat de la mission (tests ou controle "
                 "concret) et signaler tout echec."
             ),
             "dependances": [0]},
        ]

        valides = _normaliser_plan(plan, "ecris le module")

        self.assertEqual(len(valides), 1)
        self.assertEqual(valides[0]["agent"], "01_developpeur")

    def test_aucune_verification_pour_une_question(self):
        plan = [{"agent": "03_recherche", "objectif": "comparer deux sources",
                 "dependances": []}]

        valides = _normaliser_plan(plan, "compare deux sources")

        self.assertEqual(len(valides), 1)
        self.assertNotEqual(valides[-1]["agent"], "08_testeur_ia")

    def test_plan_non_liste_retourne_vide(self):
        self.assertEqual(_normaliser_plan(None), [])
        self.assertEqual(_normaliser_plan("texte"), [])


class TestRepliLocalEtIntegration(unittest.TestCase):
    def test_plan_local_respecte_l_ordre_et_les_agents(self):
        objectif = "lis le fichier config.json puis corrige le bug"
        mission = {"nom": "test", "objectif": objectif}
        analyse = reasoning.analyser(objectif)

        valides = _plan_local(mission, analyse)

        self.assertGreaterEqual(len(valides), 2)
        self.assertTrue(
            all(item["agent"] in PERMISSIONS_AGENTS for item in valides)
        )
        for index, item in enumerate(valides):
            for dependance in item["dependances"]:
                self.assertLess(dependance, index)
        self.assertFalse(
            any(
                "verifier le resultat de la mission"
                in item["objectif"].casefold()
                for item in valides
            )
        )

    def test_planifier_sans_llm_utilise_le_repli_local(self):
        mm = MissionManager()
        mission = mm.creer_mission(
            nom="Corriger le bug",
            objectif=(
                "corrige le bug dans core/jarvis.py et lance les tests"
            ),
        )
        mm.mettre_a_jour_statut(mission["id"], "en_cours")

        with patch(
            "core.mission_planner._appeler_llm",
            side_effect=RuntimeError("hors ligne"),
        ):
            resultat = planifier(mission["id"])

        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["source"], "local")
        self.assertGreaterEqual(resultat["nb"], 2)

        sous_taches = mm.obtenir_sous_taches(mission["id"])
        self.assertEqual(len(sous_taches), resultat["nb"])
        ids = [sous_tache["id"] for sous_tache in sous_taches]
        for sous_tache in sous_taches:
            for dependance in sous_tache["dependances"]:
                self.assertIn(dependance, ids)
                self.assertLess(
                    ids.index(dependance), ids.index(sous_tache["id"])
                )

    def test_planifier_avec_llm_utilise_le_plan(self):
        mm = MissionManager()
        mission = mm.creer_mission(
            nom="Corriger le bug",
            objectif="corrige le bug dans core/jarvis.py",
        )
        mm.mettre_a_jour_statut(mission["id"], "en_cours")
        plan = {
            "sous_taches": [
                {"agent": "01_developpeur", "objectif": "corriger le bug",
                 "dependances": []},
                {"agent": "01_developpeur", "objectif": "ecrire un rapport",
                 "dependances": [0]},
            ]
        }

        with patch(
            "core.mission_planner._appeler_llm",
            return_value=json.dumps(plan),
        ):
            resultat = planifier(mission["id"])

        self.assertTrue(resultat["ok"])
        self.assertEqual(resultat["source"], "llm")
        self.assertEqual(resultat["nb"], 2)

    def test_erreur_interne_de_normalisation_non_masquee(self):
        mm = MissionManager()
        mission = mm.creer_mission(
            nom="Corriger le bug",
            objectif="corrige le bug dans core/jarvis.py",
        )
        mm.mettre_a_jour_statut(mission["id"], "en_cours")

        with patch(
            "core.mission_planner._appeler_llm",
            return_value='{"sous_taches": [{"agent": "01_developpeur", '
                         '"objectif": "corriger"}]}',
        ), patch(
            "core.mission_planner._normaliser_plan",
            side_effect=RuntimeError("bug interne"),
        ):
            resultat = planifier(mission["id"])

        self.assertFalse(resultat["ok"])
        self.assertIn("normalisation interne", resultat["erreur"])
        self.assertNotIn("source", resultat)

    def test_echec_de_creation_non_silencieux(self):
        mm = MissionManager()
        mission = mm.creer_mission(
            nom="Corriger le bug",
            objectif="corrige le bug dans core/jarvis.py",
        )
        mm.mettre_a_jour_statut(mission["id"], "en_cours")

        with patch(
            "core.mission_planner._appeler_llm",
            side_effect=RuntimeError("hors ligne"),
        ), patch.object(
            MissionManager,
            "ajouter_sous_tache",
            side_effect=ValueError("refus test"),
        ):
            resultat = planifier(mission["id"])

        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["nb"], 0)
        self.assertFalse(resultat["partiel"])
        self.assertIn("creation de sous-tache echouee", resultat["erreur"])
        self.assertTrue(resultat["echecs"])

    def test_echec_partiel_signale(self):
        mm = MissionManager()
        mission = mm.creer_mission(
            nom="Corriger le bug",
            objectif="lis le fichier config.json puis corrige le bug",
        )
        mm.mettre_a_jour_statut(mission["id"], "en_cours")

        with patch(
            "core.mission_planner._appeler_llm",
            side_effect=RuntimeError("hors ligne"),
        ), patch.object(
            MissionManager,
            "ajouter_sous_tache",
            side_effect=[{"id": "s1"}, ValueError("deuxieme refus")],
        ):
            resultat = planifier(mission["id"])

        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["nb"], 1)
        self.assertTrue(resultat["partiel"])
        self.assertIn("creation de sous-tache echouee", resultat["erreur"])


if __name__ == "__main__":
    unittest.main()
