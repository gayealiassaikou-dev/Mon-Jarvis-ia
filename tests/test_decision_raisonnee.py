"""Tests d'integration du raisonnement dans le moteur de decision."""
import json
import os
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.decision_engine import DecisionEngine

AGENTS = {
    "00_directeur_ia": "Directeur",
    "01_developpeur": "Developpeur",
    "03_recherche": "Recherche",
    "08_testeur_ia": "Testeur",
}


def _moteur(ai_engine=None, outils=None):
    moteur = object.__new__(DecisionEngine)
    moteur.agent_manager = Mock()
    moteur.agent_manager.agents = dict(AGENTS)
    moteur.ai_engine = ai_engine
    moteur.outils_disponibles = list(outils or [])
    return moteur


def _ai_repond(data):
    moteur = Mock()
    moteur.demander.return_value = json.dumps(data)
    return moteur


def _decision(agent="00_directeur_ia", complexite="simple",
              validation=False, outils=None, risques="faible"):
    return {
        "agent": agent,
        "complexite": complexite,
        "difficulte": "moyenne",
        "risques": risques,
        "validation_requise": validation,
        "resume": "resume",
        "outils_suggeres": list(outils or []),
    }


class TestDecisionRaisonnee(unittest.TestCase):
    def test_repli_motive_quand_le_llm_est_indisponible(self):
        moteur = _moteur(ai_engine=None)

        resultat = moteur.decider("fais un site web")

        self.assertEqual(resultat["agent"], "01_developpeur")
        self.assertTrue(resultat["decision_raisonnee"])
        self.assertEqual(resultat["raisonnement"]["type"], "action")
        self.assertIn("raison_decision", resultat)

    def test_le_repli_ne_depasse_jamais_les_permissions(self):
        moteur = _moteur(
            ai_engine=None,
            outils=["supprimer_fichier", "executer_tests_python"],
        )

        resultat = moteur.decider("supprime le fichier test.py")

        self.assertTrue(resultat["analyse"]["validation_requise"])
        self.assertEqual(resultat["analyse"]["risques"], "eleve")
        self.assertIn("supprimer_fichier", resultat["outils_suggeres"])

    def test_validation_forcee_par_le_raisonnement(self):
        moteur = _moteur(
            ai_engine=_ai_repond(_decision(validation=False))
        )

        resultat = moteur.decider("supprime le fichier test.py")

        self.assertTrue(resultat["analyse"]["validation_requise"])
        self.assertIn(
            "validation requise ignoree",
            resultat["raisonnement"]["coherence"],
        )

    def test_multi_objectifs_force_la_complexite(self):
        moteur = _moteur(
            ai_engine=_ai_repond(_decision(complexite="simple"))
        )

        resultat = moteur.decider(
            "lis le fichier config.json puis corrige le bug et lance les tests"
        )

        self.assertEqual(resultat["complexite"], "complexe")
        self.assertEqual(len(resultat["raisonnement"]["objectifs"]), 3)

    def test_analyse_injectee_dans_le_prompt(self):
        ai = _ai_repond(_decision())
        moteur = _moteur(ai_engine=ai)

        moteur.decider("fais un site web")

        prompt = ai.demander.call_args.args[0]
        self.assertIn("Analyse preliminaire deterministe", prompt)
        self.assertIn("Objectif principal", prompt)
        self.assertIn("Strategie proposee", prompt)

    def test_echec_de_l_analyse_journalise_et_replie(self):
        moteur = _moteur(ai_engine=None)

        with patch(
            "core.decision_core.reasoning.analyser",
            side_effect=RuntimeError("panne simulee"),
        ), patch("builtins.print") as journal:
            resultat = moteur.decider("fais un site web")

        self.assertTrue(resultat["decision_raisonnee"])
        messages = " ".join(str(appel) for appel in journal.call_args_list)
        self.assertIn("Analyse indisponible", messages)

    def test_agent_force_et_decision_locale_inchanges(self):
        moteur = _moteur(ai_engine=None)

        # Le routage local existant reste prioritaire.
        resultat = moteur.decider("explique ce bug python")
        self.assertEqual(resultat["agent"], "01_developpeur")
        self.assertNotIn("decision_raisonnee", resultat)


DECISION_COMPLEXE = {
    "agent": "00_directeur_ia",
    "complexite": "complexe",
    "analyse": {
        "difficulte": "elevee",
        "risques": "faible",
        "validation_requise": False,
        "resume": "lire config puis corriger et tester",
    },
    "outils_suggeres": [],
    "raisonnement": {
        "objectifs": [
            "lis le fichier config.json",
            "corrige le bug",
            "lance les tests",
        ],
        "clarification_necessaire": False,
        "clarification": None,
    },
}

DEMANDE_COMPLEXE = (
    "lis le fichier config.json puis corrige le bug et lance les tests"
)


class TestPlanificationSansMotPlanifie(unittest.TestCase):
    """Une demande complexe est planifiee sans le mot "planifie" (manque 1)."""

    def _jarvis(self, decision):
        from core.jarvis import Jarvis

        jarvis = Jarvis()
        jarvis.decision_engine = Mock()
        jarvis.decision_engine.decider.return_value = decision
        return jarvis

    def test_demande_complexe_avec_lancement_execute_la_mission(self):
        from core.mission_manager import MissionManager

        jarvis = self._jarvis(DECISION_COMPLEXE)
        with patch.object(
            jarvis.command_manager, "traiter", return_value="Commande inconnue"
        ), patch("core.deterministic_actions.tenter", return_value=None), patch.object(
            jarvis.local_brain, "repondre", return_value=None
        ), patch(
            "core.mission_planner._appeler_llm",
            side_effect=RuntimeError("hors ligne"),
        ), patch(
            "core.subtask_executor.executer_mission",
            return_value={"ok": True, "etapes": 3, "statut": "terminee"},
        ):
            reponse = jarvis.traiter_commande(
                DEMANDE_COMPLEXE, retourner_reponse=True
            )

        self.assertIn("executee", reponse)
        self.assertNotIn("planifie ", DEMANDE_COMPLEXE.casefold())

        missions = MissionManager().lister_missions()
        self.assertEqual(len(missions), 1)
        sous_taches = MissionManager().obtenir_sous_taches(missions[0]["id"])
        self.assertGreaterEqual(len(sous_taches), 2)

    def test_demande_simple_n_est_pas_planifiee(self):
        from core.jarvis import Jarvis

        decision_simple = {
            "agent": "01_developpeur",
            "complexite": "simple",
            "analyse": {
                "difficulte": "faible",
                "risques": "faible",
                "validation_requise": False,
                "resume": "explique une API",
            },
            "outils_suggeres": [],
            "raisonnement": {
                "objectifs": ["explique ce qu'est une API"],
                "clarification_necessaire": False,
            },
        }

        self.assertFalse(Jarvis._demande_complexe_a_planifier(decision_simple))
        self.assertEqual(
            Jarvis._demande_complexe_a_planifier(DECISION_COMPLEXE), True
        )

    def test_planificateur_en_panne_ne_plante_pas(self):
        jarvis = self._jarvis(DECISION_COMPLEXE)
        with patch.object(
            jarvis.command_manager, "traiter", return_value="Commande inconnue"
        ), patch("core.deterministic_actions.tenter", return_value=None), patch.object(
            jarvis.local_brain, "repondre", return_value=None
        ), patch(
            "core.mission_planner.planifier",
            side_effect=RuntimeError("planificateur casse"),
        ):
            reponse = jarvis.traiter_commande(
                DEMANDE_COMPLEXE, retourner_reponse=True
            )

        self.assertIn("Erreur planification", reponse)
        self.assertIn("RuntimeError", reponse)


if __name__ == "__main__":
    unittest.main()
