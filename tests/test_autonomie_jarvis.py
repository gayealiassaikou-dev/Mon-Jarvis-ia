"""Tests du chemin autonome hors ligne branche dans Jarvis.

Aucune IA reelle, aucun reseau : un faux projet bugge est cree dans
l'espace de travail isole, et les preuves sont des codes de sortie et des
fichiers relus. Le refus par defaut des operations sensibles est verifie
au niveau de la chaine et au niveau de Jarvis.
"""
import os
import unittest
from unittest.mock import Mock, patch

from core import autonomie_jarvis, chemins
from core.jarvis import Jarvis

_PROJET_BUGGE = {
    "calcul.py": (
        "resultat = 7\n"
        "\n"
        "def calcul():\n"
        "    return resultatt\n"
    ),
    "verifier.py": (
        "from calcul import calcul\n"
        "\n"
        "if calcul() == 7:\n"
        "    print(\"OK\")\n"
        "else:\n"
        "    print(\"ECHEC\")\n"
    ),
}


def _creer_projet(nom="demo"):
    dossier = os.path.join(chemins.dossier_espace_travail(), nom)
    os.makedirs(dossier, exist_ok=True)
    for fichier, contenu in _PROJET_BUGGE.items():
        with open(os.path.join(dossier, fichier), "w", encoding="utf-8") as flux:
            flux.write(contenu)
    return dossier


class TestAnalyseCommande(unittest.TestCase):
    def test_formes_acceptees(self):
        for commande in (
            "autonome demo : corrige le bug",
            "mission autonome demo : corrige le bug",
            "  AUTONOME demo:corrige le bug  ",
        ):
            self.assertTrue(autonomie_jarvis.est_commande_autonome(commande))
            analyse = autonomie_jarvis.analyser_commande(commande)
            self.assertEqual(analyse["projet"], "demo")
            self.assertEqual(analyse["objectif"], "corrige le bug")

    def test_formes_refusees(self):
        for commande in (
            "",
            None,
            "corrige le bug",
            "autonome demo corrige le bug",
            "autonome : corrige le bug",
        ):
            self.assertFalse(autonomie_jarvis.est_commande_autonome(commande))


class TestExecutionHorsLigne(unittest.TestCase):
    def test_mission_complete_sans_ia(self):
        _creer_projet()

        message = autonomie_jarvis.executer_commande(
            "autonome demo : corrige le bug"
        )

        self.assertIn("terminee", message)
        self.assertIn("RAPPORT.md", message)
        rapport = os.path.join(
            chemins.dossier_espace_travail(), "demo", "RAPPORT.md"
        )
        self.assertTrue(os.path.isfile(rapport))
        with open(rapport, "r", encoding="utf-8") as flux:
            contenu = flux.read()
        self.assertIn("## Preuves", contenu)
        self.assertNotIn("Suggestion d'IA", contenu)
        # Le journal de reprise reste dans espace_travail, pas dans data/.
        self.assertTrue(
            os.path.isfile(autonomie_jarvis.chemin_journal("demo"))
        )
        self.assertTrue(
            os.path.realpath(autonomie_jarvis.chemin_journal("demo")).startswith(
                os.path.realpath(chemins.dossier_espace_travail())
            )
        )

    def test_operation_sensible_refusee_sans_execution(self):
        dossier = _creer_projet()

        message = autonomie_jarvis.executer_commande(
            "autonome demo : supprime le dossier data"
        )

        self.assertIn("refusee", message)
        self.assertFalse(os.path.isfile(os.path.join(dossier, "RAPPORT.md")))
        self.assertFalse(
            os.path.exists(autonomie_jarvis.chemin_journal("demo"))
        )

    def test_reprise_apres_interruption(self):
        _creer_projet()
        resultat = autonomie_jarvis.autonomie.executer_objectif(
            "corrige le bug",
            "demo",
            journal=autonomie_jarvis.chemin_journal("demo"),
            arret_apres="plan",
        )
        self.assertEqual(resultat["statut"], "interrompue")

        message = autonomie_jarvis.executer_commande(
            "autonome demo : reprendre"
        )

        self.assertIn("terminee", message)

    def test_reprise_sans_journal(self):
        message = autonomie_jarvis.executer_commande(
            "autonome absent : reprendre"
        )

        self.assertIn("Aucune mission a reprendre", message)

    def test_commande_invalide(self):
        message = autonomie_jarvis.executer_commande("autonome")
        self.assertIn("invalide", message)


class TestCheminJarvis(unittest.TestCase):
    def setUp(self):
        self.jarvis = object.__new__(Jarvis)
        self.jarvis.validation_manager = Mock()
        self.jarvis.validation_manager.corrections_utilisees = 0
        self.jarvis.logger = Mock()
        self.jarvis.command_manager = Mock()
        self.jarvis.command_manager.traiter.return_value = (
            "Commande inconnue. Tape aide pour voir les commandes."
        )
        self.jarvis.local_brain = Mock()
        self.jarvis.local_brain.repondre.return_value = None
        self.jarvis.memory_manager = Mock()
        self.jarvis.memory_manager.obtenir_historique_recent.return_value = []
        self.jarvis.decision_engine = Mock()
        self.jarvis._action_en_attente = None
        self.jarvis._action_en_attente_levee = 0.0
        self.jarvis._action_en_attente_empreinte = ""

    def test_mission_autonome_ne_passe_pas_par_l_ia(self):
        _creer_projet()

        reponse = self.jarvis.traiter_commande(
            "autonome demo : corrige le bug", retourner_reponse=True
        )

        self.assertIn("terminee", reponse)
        self.jarvis.command_manager.traiter.assert_not_called()
        self.jarvis.decision_engine.decider.assert_not_called()
        self.jarvis.local_brain.repondre.assert_not_called()
        self.jarvis.memory_manager.ajouter_echange.assert_called_once_with(
            "autonome demo : corrige le bug", reponse
        )

    def test_commande_sensible_refusee_sans_mise_en_attente(self):
        _creer_projet()

        reponse = self.jarvis.traiter_commande(
            "autonome demo : supprime le dossier data",
            retourner_reponse=True,
        )

        self.assertIn("refusee", reponse)
        self.assertIsNone(self.jarvis._action_en_attente)
        self.jarvis.decision_engine.decider.assert_not_called()
        self.jarvis.command_manager.traiter.assert_not_called()

    def test_demande_multi_action_explicite_execute_la_nouvelle_mission(self):
        mission = {"id": "nouvelle1"}
        gestionnaire = Mock()
        gestionnaire.lister_missions.return_value = []
        gestionnaire.creer_mission.return_value = mission
        gestionnaire.obtenir_mission.return_value = {
            "sous_taches": [{"id": "st1", "resultat": "ValueError: mauvais calcul"}]
        }
        decision = {"analyse": {"resume": "creer et executer"}}
        commande = "Crée le script puis exécute, corrige et réexécute"

        with patch("core.mission_manager.MissionManager", return_value=gestionnaire), \
             patch("core.mission_brain.comprendre", return_value={}), \
             patch("core.mission_planner.planifier", return_value={"ok": True, "nb": 1}), \
             patch("core.subtask_executor.executer_mission", return_value={
                 "ok": False, "statut": "bloquee", "echec_sur": "st1"
             }) as executer:
            reponse = self.jarvis._planifier_si_demande_complexe(commande, decision)

        executer.assert_called_once_with("nouvelle1")
        self.assertIn("executee avec echec", reponse)
        self.assertIn("ValueError: mauvais calcul", reponse)

    def test_negation_ne_declenche_pas_execution_automatique(self):
        self.assertFalse(Jarvis._demande_execution_explicite(
            "Crée le script, mais ne l'exécute pas"
        ))

    def test_formulations_naturelles_de_lancement_declenchent_execution(self):
        for commande in (
            "Écris le script puis lance-le",
            "Écris le script puis relance-le",
            "Écris le script puis fais-le tourner",
            "Écris le script puis démarre-le",
        ):
            with self.subTest(commande=commande):
                self.assertTrue(Jarvis._demande_execution_explicite(commande))

    def test_demande_multi_action_sans_execution_reste_en_attente(self):
        mission = {"id": "nouvelle2"}
        gestionnaire = Mock()
        gestionnaire.lister_missions.return_value = []
        gestionnaire.creer_mission.return_value = mission
        decision = {"analyse": {"resume": "creer un fichier"}}

        with patch("core.mission_manager.MissionManager", return_value=gestionnaire), \
             patch("core.mission_brain.comprendre", return_value={}), \
             patch("core.mission_planner.planifier", return_value={"ok": True, "nb": 2}), \
             patch("core.subtask_executor.executer_mission") as executer:
            reponse = self.jarvis._planifier_si_demande_complexe(
                "Crée le fichier puis ajoute son nom au rapport", decision
            )

        executer.assert_not_called()
        self.assertIn("statut : en attente", reponse)

    def test_demande_explicite_ne_lance_pas_une_mission_existante(self):
        commande = "Crée le script puis exécute-le"
        gestionnaire = Mock()
        gestionnaire.lister_missions.return_value = [{
            "id": "ancienne1", "objectif": commande, "statut": "nouvelle"
        }]
        decision = {"analyse": {"resume": "creer et executer"}}

        with patch("core.mission_manager.MissionManager", return_value=gestionnaire), \
             patch("core.mission_brain.comprendre", return_value={}), \
             patch("core.subtask_executor.executer_mission") as executer:
            reponse = self.jarvis._planifier_si_demande_complexe(commande, decision)

        gestionnaire.creer_mission.assert_not_called()
        executer.assert_not_called()
        self.assertIn("Aucune nouvelle mission n'a été créée", reponse)

    def test_mission_bloquee_rejoue_uniquement_la_mission_identique(self):
        commande = "Écris le script puis lance-le"
        gestionnaire = Mock()
        gestionnaire.lister_missions.return_value = [{
            "id": "bloquee1", "objectif": commande, "statut": "bloquee",
            "sous_taches": [{"id": "st1", "statut": "bloquee"}],
        }]
        gestionnaire.reinitialiser_sous_tache_bloquee.return_value = True

        with patch("core.mission_manager.MissionManager", return_value=gestionnaire), \
             patch("core.mission_brain.comprendre", return_value={}), \
             patch("core.subtask_executor.executer_mission", return_value={
                 "ok": True, "etapes": 2
             }) as executer:
            reponse = self.jarvis._planifier_si_demande_complexe(commande, {})

        gestionnaire.reinitialiser_sous_tache_bloquee.assert_called_once_with("bloquee1", "st1")
        gestionnaire.mettre_a_jour_statut.assert_called_once_with("bloquee1", "en_cours")
        executer.assert_called_once_with("bloquee1")
        gestionnaire.creer_mission.assert_not_called()
        self.assertIn("reprise et executee", reponse)

    def test_erreur_python_est_restituee_dans_reponse_autonome(self):
        message = autonomie_jarvis._message_mission({
            "statut": "bloque",
            "etape": "analyse",
            "details": {"erreur": "Traceback (most recent call last):\nValueError: boom"},
        }, "demo")

        self.assertIn("Traceback (most recent call last)", message)
        self.assertIn("ValueError: boom", message)

    def test_erreur_python_reelle_est_ajoutee_a_la_reponse(self):
        resultat = {
            "outil": "executer_programme_python",
            "execute": True,
            "resultat": "ECHEC : code 1\nTraceback ...\nNameError: nom absent",
        }
        reponse = Jarvis._ajouter_erreur_execution_python(
            "Je n'ai pas pu confirmer la réussite.", [resultat]
        )

        self.assertIn("Traceback ...", reponse)
        self.assertIn("NameError: nom absent", reponse)


if __name__ == "__main__":
    unittest.main()
