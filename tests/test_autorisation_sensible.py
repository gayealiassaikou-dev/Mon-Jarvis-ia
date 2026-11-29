"""Tests de l'autorisation prealable des actions sensibles.

Une action destructive ne doit jamais etre executee (ni par le chemin
deterministe, ni par le LLM) sans un "oui" explicite. La creation d'une
mission n'est pas une autorisation, et une mission destructive n'est
jamais reprise automatiquement.
"""
import os
import sys
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.jarvis import Jarvis
from core.mission_manager import MissionManager


class TestAutorisationSensible(unittest.TestCase):
    def setUp(self):
        self.jarvis = object.__new__(Jarvis)
        self.jarvis.validation_manager = Mock()
        self.jarvis.validation_manager.corrections_utilisees = 0
        self.jarvis.validation_manager.valider.return_value = {
            "valide": True,
            "avertissement": None,
        }
        self.jarvis.logger = Mock()
        self.jarvis.command_manager = Mock()
        self.jarvis.command_manager.traiter.return_value = (
            "Commande inconnue. Tape aide pour voir les commandes."
        )
        self.jarvis.local_brain = Mock()
        self.jarvis.local_brain.repondre.return_value = None
        self.jarvis.memory_manager = Mock()
        self.jarvis.memory_manager.obtenir_historique_recent.return_value = []
        self.jarvis.memory_manager.rechercher_souvenirs_pertinents.return_value = []
        self.jarvis.decision_engine = Mock()
        self.jarvis.decision_engine.decider.return_value = {
            "agent": "01_developpeur",
            "analyse": {
                "risques": "moyen",
                "validation_requise": True,
                "resume": "deploiement",
            },
            "outils_suggeres": [],
        }
        self.jarvis.decision_engine.obtenir_contexte_agent.return_value = ""
        self.jarvis.decision_engine.outils_disponibles = []
        self.jarvis.mission_manager = Mock()
        self.jarvis.mission_manager.creer_mission.return_value = {"id": "m1"}
        self.jarvis.coordination_manager = Mock()
        self.jarvis.coordination_manager.livrer.side_effect = (
            lambda reponse, mission_id=None: reponse
        )
        self.jarvis.ai_engine = Mock()
        self.jarvis.ai_engine.demander.return_value = "Action effectuee."
        self.jarvis.ai_engine.derniers_resultats_outils = []
        self.jarvis.contexte = ""
        self.jarvis.contexte_faits = ""

        self._patch_projets = patch(
            "core.jarvis.lire_etat_projets_taches",
            return_value={"projets": []},
        )
        self._patch_projet_actif = patch(
            "core.jarvis._obtenir_nom_projet_actif", return_value=None
        )
        self._patch_projets.start()
        self._patch_projet_actif.start()

    def tearDown(self):
        self._patch_projets.stop()
        self._patch_projet_actif.stop()

    def test_action_destructive_mise_en_attente_sans_execution(self):
        reponse = self.jarvis.traiter_commande(
            "supprime le fichier test.py", retourner_reponse=True
        )

        self.assertIn("Autorisation requise", reponse)
        self.assertEqual(
            self.jarvis._action_en_attente, "supprime le fichier test.py"
        )
        # Meme le chemin deterministe (qui sait supprimer) n'est pas atteint.
        self.jarvis.command_manager.traiter.assert_not_called()
        self.jarvis.mission_manager.creer_mission.assert_not_called()
        self.jarvis.ai_engine.demander.assert_not_called()

    def test_confirmation_execute_une_seule_fois(self):
        self.jarvis.traiter_commande(
            "deploie en production", retourner_reponse=True
        )
        self.jarvis.mission_manager.creer_mission.assert_not_called()

        reponse = self.jarvis.traiter_commande("oui", retourner_reponse=True)

        self.assertEqual(reponse, "Action effectuee.")
        self.jarvis.mission_manager.creer_mission.assert_called_once()
        self.jarvis.ai_engine.demander.assert_called_once()
        self.assertFalse(getattr(self.jarvis, "_action_en_attente", None))

    def test_refus_annule_sans_execution(self):
        self.jarvis.traiter_commande(
            "supprime le fichier test.py", retourner_reponse=True
        )

        reponse = self.jarvis.traiter_commande("non", retourner_reponse=True)

        self.assertIn("annulee", reponse)
        self.jarvis.command_manager.traiter.assert_not_called()
        self.jarvis.mission_manager.creer_mission.assert_not_called()
        self.jarvis.ai_engine.demander.assert_not_called()

    def test_demande_non_destructive_executee_directement(self):
        self.jarvis.decision_engine.decider.return_value = {
            "agent": "01_developpeur",
            "analyse": {"risques": "faible", "validation_requise": False},
            "outils_suggeres": [],
        }

        reponse = self.jarvis.traiter_commande(
            "explique ce bug python", retourner_reponse=True
        )

        self.assertEqual(reponse, "Action effectuee.")
        self.jarvis.ai_engine.demander.assert_called_once()

    def test_planification_avec_execution_destructive_mise_en_attente(self):
        reponse = self.jarvis.traiter_commande(
            "planifie et execute supprime le dossier build",
            retourner_reponse=True,
        )

        self.assertIn("Autorisation requise", reponse)
        self.jarvis.command_manager.traiter.assert_not_called()
        self.jarvis.ai_engine.demander.assert_not_called()

    def test_echec_du_raisonnement_demande_autorisation(self):
        with patch(
            "core.jarvis.reasoning.analyser",
            side_effect=RuntimeError("panne simulee"),
        ):
            reponse = self.jarvis.traiter_commande(
                "explique ce bug python", retourner_reponse=True
            )

        self.assertIn("Autorisation requise", reponse)
        self.jarvis.ai_engine.demander.assert_not_called()

    def test_mode_automatise_ne_supprime_jamais_sans_autorisation(self):
        with patch("core.tools.supprimer_fichier") as suppression:
            reponse = self.jarvis.traiter_commande(
                "supprime le fichier test.py",
                retourner_reponse=True,
                agent_force="01_developpeur",
            )

        self.assertIn("Autorisation requise", reponse)
        self.assertIn("non executee", reponse)
        suppression.assert_not_called()
        self.assertFalse(getattr(self.jarvis, "_action_en_attente", None))
        self.jarvis.command_manager.traiter.assert_not_called()
        self.jarvis.mission_manager.creer_mission.assert_not_called()
        self.jarvis.ai_engine.demander.assert_not_called()

    def test_mode_automatise_ignore_une_confirmation_simulee(self):
        with patch("core.tools.supprimer_fichier") as suppression:
            reponse = self.jarvis.traiter_commande(
                "supprime le fichier test.py",
                retourner_reponse=True,
                agent_force="01_developpeur",
                _confirmation=True,
            )

        self.assertIn("Autorisation requise", reponse)
        suppression.assert_not_called()
        self.jarvis.ai_engine.demander.assert_not_called()

    def test_mode_automatise_refuse_aussi_un_deploiement(self):
        reponse = self.jarvis.traiter_commande(
            "deploie en production",
            retourner_reponse=True,
            agent_force="01_developpeur",
        )

        self.assertIn("Autorisation requise", reponse)
        self.jarvis.ai_engine.demander.assert_not_called()

    def test_mode_automatise_execute_encore_une_action_benigne(self):
        reponse = self.jarvis.traiter_commande(
            "explique ce bug python",
            retourner_reponse=True,
            agent_force="01_developpeur",
        )

        self.assertEqual(reponse, "Action effectuee.")
        self.jarvis.ai_engine.demander.assert_called_once()

    def test_question_de_suppression_ne_supprime_rien(self):
        self.jarvis.decision_engine.decider.return_value = {
            "agent": "01_developpeur",
            "analyse": {"risques": "faible", "validation_requise": False},
            "outils_suggeres": ["supprimer_fichier"],
        }

        with patch("core.tools.supprimer_fichier") as suppression:
            reponse = self.jarvis.traiter_commande(
                "comment supprimer le fichier test.py ?",
                retourner_reponse=True,
            )

        suppression.assert_not_called()
        self.assertFalse(getattr(self.jarvis, "_action_en_attente", None))
        self.assertNotIn("Autorisation requise", reponse)
        # Aucun outil destructif n'est transmis au moteur IA.
        self.jarvis.ai_engine.demander.assert_called_once()
        outils = self.jarvis.ai_engine.demander.call_args.kwargs[
            "outils_autorises"
        ]
        self.assertNotIn("supprimer_fichier", outils)

    def test_formulation_interrogative_sans_point_d_interrogation(self):
        self.jarvis.decision_engine.decider.return_value = {
            "agent": "01_developpeur",
            "analyse": {"risques": "faible", "validation_requise": False},
            "outils_suggeres": [],
        }

        with patch("core.tools.supprimer_fichier") as suppression:
            self.jarvis.traiter_commande(
                "peux-tu supprimer le fichier test.py",
                retourner_reponse=True,
            )

        suppression.assert_not_called()
        self.assertFalse(getattr(self.jarvis, "_action_en_attente", None))

    def test_negation_ne_supprime_rien(self):
        with patch("core.tools.supprimer_fichier") as suppression:
            self.jarvis.traiter_commande(
                "ne supprime pas le fichier test.py",
                retourner_reponse=True,
            )

        suppression.assert_not_called()
        self.assertFalse(getattr(self.jarvis, "_action_en_attente", None))

    def test_confirmation_ambigue_ne_suffit_pas(self):
        self.jarvis.traiter_commande(
            "supprime le fichier test.py", retourner_reponse=True
        )

        for ambigu in ("ok", "go", "valide", "d'accord", "vas y"):
            with self.subTest(reponse=ambigu):
                with patch("core.tools.supprimer_fichier") as suppression:
                    reponse = self.jarvis.traiter_commande(
                        ambigu, retourner_reponse=True
                    )
                suppression.assert_not_called()
                self.assertIn("ambigue", reponse)
                self.assertEqual(
                    self.jarvis._action_en_attente,
                    "supprime le fichier test.py",
                )

        with patch(
            "core.tools.supprimer_fichier", return_value="ok"
        ) as suppression:
            self.jarvis.traiter_commande("je confirme", retourner_reponse=True)
        suppression.assert_called_once_with("test.py")
        self.assertFalse(getattr(self.jarvis, "_action_en_attente", None))

    def test_confirmation_ne_peut_pas_autoriser_une_autre_action(self):
        with patch(
            "core.tools.supprimer_fichier", return_value="ok"
        ) as suppression:
            self.jarvis.traiter_commande(
                "supprime le fichier a.py", retourner_reponse=True
            )
            self.jarvis.traiter_commande(
                "supprime le fichier b.py", retourner_reponse=True
            )
            self.assertEqual(
                self.jarvis._action_en_attente, "supprime le fichier b.py"
            )

            self.jarvis.traiter_commande("oui", retourner_reponse=True)

        suppression.assert_called_once_with("b.py")

    def test_confirmation_ancienne_inutilisable(self):
        self.jarvis.traiter_commande(
            "supprime le fichier test.py", retourner_reponse=True
        )
        self.jarvis._action_en_attente_levee = time.time() - 3600

        with patch("core.tools.supprimer_fichier") as suppression:
            self.jarvis.traiter_commande("oui", retourner_reponse=True)

        suppression.assert_not_called()
        self.assertFalse(getattr(self.jarvis, "_action_en_attente", None))


class TestRepriseMissions(unittest.TestCase):
    def test_mission_destructive_non_rejouee_automatiquement(self):
        mm = MissionManager()
        destructive = mm.creer_mission(
            nom="Suppression",
            objectif="supprime le fichier test.py",
        )
        mm.mettre_a_jour_statut(destructive["id"], "en_cours")

        benigne = mm.creer_mission(
            nom="Explication",
            objectif="explique ce bug python",
        )
        mm.mettre_a_jour_statut(benigne["id"], "en_cours")

        ids = [m["id"] for m in mm.missions_a_reprendre()]

        self.assertNotIn(destructive["id"], ids)
        self.assertIn(benigne["id"], ids)

    def test_objectif_factice_n_immunise_pas_une_mission_destructive(self):
        mm = MissionManager()
        mission = mm.creer_mission(
            nom="supprime le fichier test.py",
            objectif="Cree par Jarvis via commande planifie",
        )
        mm.mettre_a_jour_statut(mission["id"], "en_cours")

        ids = [m["id"] for m in mm.missions_a_reprendre()]
        self.assertNotIn(mission["id"], ids)

    def test_suppression_nominale_non_reprise(self):
        mm = MissionManager()
        mission = mm.creer_mission(
            nom="Nettoyage du build",
            objectif="planifie la suppression du fichier test.py",
        )
        mm.mettre_a_jour_statut(mission["id"], "en_cours")

        ids = [m["id"] for m in mm.missions_a_reprendre()]
        self.assertNotIn(mission["id"], ids)


class TestMissionRunnerFauxSucces(unittest.TestCase):
    def test_reponse_autorisation_ne_termine_pas_la_mission(self):
        from core import mission_runner

        mission = {
            "id": "m1",
            "nom": "supprime le fichier test.py",
            "statut": "en_cours",
            "priorite": "normale",
            "tentatives": 0,
        }
        faux_mm = Mock()
        faux_mm.missions_a_reprendre.return_value = [mission]
        faux_mm.obtenir_sous_taches.return_value = []
        faux_mm.obtenir_mission.return_value = dict(mission)
        faux_mm._charger.return_value = {"missions": [dict(mission)]}
        faux_mm._sauvegarder = Mock()
        faux_mm.mettre_a_jour_statut = Mock()

        faux_jarvis = Mock()
        faux_jarvis.traiter_commande.return_value = (
            "[Autorisation requise] Action sensible : suppression. "
            "Action non executee."
        )
        faux_jarvis._action_en_attente = "supprime le fichier test.py"

        with patch.object(
            mission_runner, "MissionManager", return_value=faux_mm
        ), patch("core.jarvis.Jarvis", return_value=faux_jarvis), patch(
            "core.mission_planner.planifier",
            return_value={"ok": True, "nb": 0},
        ):
            traitees = mission_runner.executer(max_missions=1)

        self.assertEqual(traitees, 0)
        statuts = [appel.args for appel in faux_mm.mettre_a_jour_statut.call_args_list]
        self.assertIn(("m1", "bloquee"), statuts)
        self.assertNotIn(("m1", "terminee"), statuts)


class TestTriggerDestructif(unittest.TestCase):
    def test_trigger_destructif_cree_une_mission_non_reprise(self):
        from core import trigger_engine

        trigger = {
            "id": "t1",
            "type": "timer",
            "actif": True,
            "mission_nom": "supprime le fichier test.py",
            "intervalle_minutes": 0,
            "derniere_execution": None,
        }
        with patch("core.triggers.lister", return_value=[trigger]), patch(
            "core.triggers.marquer_execute"
        ):
            executes = trigger_engine.verifier_et_executer(max_executions=1)

        self.assertEqual(executes, 1)

        mm = MissionManager()
        missions = [
            m for m in mm.lister_missions()
            if m.get("nom") == "supprime le fichier test.py"
        ]
        self.assertTrue(missions)
        ids_reprise = [m["id"] for m in mm.missions_a_reprendre()]
        for mission in missions:
            self.assertEqual(
                mission.get("objectif"), "supprime le fichier test.py"
            )
            self.assertNotIn(mission["id"], ids_reprise)
            mm.mettre_a_jour_statut(mission["id"], "annulee")


class TestSousTacheDestructive(unittest.TestCase):
    def test_sous_tache_destructive_bloquee_sans_suppression(self):
        from core import subtask_executor

        mm = MissionManager()
        mission = mm.creer_mission(
            nom="supprime le fichier test.py",
            objectif="supprime le fichier test.py",
        )
        mm.mettre_a_jour_statut(mission["id"], "en_cours")
        mm.ajouter_sous_tache(
            mission["id"], "01_developpeur", "supprime le fichier test.py"
        )

        with patch("core.jarvis.Jarvis", return_value=Mock()), patch(
            "core.tools.supprimer_fichier"
        ) as suppression:
            resultat = subtask_executor.executer_mission(
                mission["id"], auto_planifier=False
            )

        suppression.assert_not_called()
        self.assertFalse(resultat.get("ok"))
        self.assertTrue(resultat.get("autorisation_requise"))
        self.assertEqual(resultat.get("statut"), "bloquee")

        sous_taches = mm.obtenir_sous_taches(mission["id"])
        self.assertEqual(sous_taches[0]["statut"], "bloquee")
        mm.mettre_a_jour_statut(mission["id"], "annulee")


def _monter_jarvis_isole():
    """Monte un Jarvis isole, identique au montage de la classe ci-dessus.

    Retourne (jarvis, patchs) : l'appelant doit arreter les patchs.
    """
    jarvis = object.__new__(Jarvis)
    jarvis.validation_manager = Mock()
    jarvis.validation_manager.corrections_utilisees = 0
    jarvis.validation_manager.valider.return_value = {
        "valide": True,
        "avertissement": None,
    }
    jarvis.logger = Mock()
    jarvis.command_manager = Mock()
    jarvis.command_manager.traiter.return_value = (
        "Commande inconnue. Tape aide pour voir les commandes."
    )
    jarvis.local_brain = Mock()
    jarvis.local_brain.repondre.return_value = None
    jarvis.memory_manager = Mock()
    jarvis.memory_manager.obtenir_historique_recent.return_value = []
    jarvis.memory_manager.rechercher_souvenirs_pertinents.return_value = []
    jarvis.decision_engine = Mock()
    jarvis.decision_engine.decider.return_value = {
        "agent": "01_developpeur",
        "analyse": {"risques": "faible", "validation_requise": False},
        "outils_suggeres": [
            "supprimer_dossier",
            "supprimer_fichier",
            "executer_programme_python",
            "lire_fichier",
        ],
    }
    jarvis.decision_engine.obtenir_contexte_agent.return_value = ""
    jarvis.decision_engine.outils_disponibles = []
    jarvis.mission_manager = Mock()
    jarvis.mission_manager.creer_mission.return_value = {"id": "m1"}
    jarvis.coordination_manager = Mock()
    jarvis.coordination_manager.livrer.side_effect = (
        lambda reponse, mission_id=None: reponse
    )
    jarvis.ai_engine = Mock()
    jarvis.ai_engine.demander.return_value = "Action effectuee."
    jarvis.ai_engine.derniers_resultats_outils = []
    jarvis.contexte = ""
    jarvis.contexte_faits = ""

    patchs = [
        patch("core.jarvis.lire_etat_projets_taches", return_value={"projets": []}),
        patch("core.jarvis._obtenir_nom_projet_actif", return_value=None),
    ]
    for p in patchs:
        p.start()
    return jarvis, patchs


def _moteur_ia():
    """AIEngine reel, sans initialisation lourde (ni config ni quotas)."""
    import threading
    from core.ai_engine import AIEngine

    moteur = object.__new__(AIEngine)
    moteur.__dict__["_verrou_contextvars"] = threading.Lock()
    moteur.derniers_resultats_outils = []
    moteur.logger = Mock()
    moteur.memory_manager = None
    return moteur


class TestNegationsEtExecutionsArbitraires(unittest.TestCase):
    """B1/B2/B3 : negations branchees et code arbitraire bloque."""

    def setUp(self):
        self.jarvis, self._patchs = _monter_jarvis_isole()
        self.addCleanup(
            lambda: [p.stop() for p in self._patchs]
        )

    def test_negation_d_un_synonyme_ne_recoit_aucun_outil_sensible(self):
        reponse = self.jarvis.traiter_commande(
            "ne vide pas le dossier build", retourner_reponse=True
        )

        self.assertNotIn("Autorisation requise", str(reponse))
        self.assertFalse(getattr(self.jarvis, "_action_en_attente", None))
        self.jarvis.ai_engine.demander.assert_called_once()
        outils = self.jarvis.ai_engine.demander.call_args.kwargs[
            "outils_autorises"
        ]
        self.assertEqual(outils, ["lire_fichier"])

    def test_question_destructive_ne_recoit_pas_d_execution_python(self):
        self.jarvis.traiter_commande(
            "comment supprimer le fichier test.py ?", retourner_reponse=True
        )

        self._verifier_lecture_seule()

    def _verifier_lecture_seule(self):
        self.jarvis.ai_engine.demander.assert_called_once()
        outils = self.jarvis.ai_engine.demander.call_args.kwargs[
            "outils_autorises"
        ]
        self.assertNotIn("supprimer_fichier", outils)
        self.assertNotIn("supprimer_dossier", outils)
        self.assertNotIn("executer_programme_python", outils)
        self.assertEqual(outils, ["lire_fichier"])

    def test_synonyme_destructif_mis_en_attente_sans_execution(self):
        for commande in ("vide le dossier data", "fais le menage dans build"):
            with self.subTest(commande=commande):
                jarvis, patchs = _monter_jarvis_isole()
                try:
                    reponse = jarvis.traiter_commande(
                        commande, retourner_reponse=True
                    )
                finally:
                    for p in patchs:
                        p.stop()

                self.assertIn("Autorisation requise", str(reponse))
                self.assertEqual(jarvis._action_en_attente, commande)
                jarvis.command_manager.traiter.assert_not_called()
                jarvis.ai_engine.demander.assert_not_called()

    def test_usage_benin_de_python_conserve(self):
        self.jarvis.traiter_commande(
            "exécute le script main.py", retourner_reponse=True
        )

        self.jarvis.ai_engine.demander.assert_called_once()
        outils = self.jarvis.ai_engine.demander.call_args.kwargs[
            "outils_autorises"
        ]
        self.assertIn("executer_programme_python", outils)


class TestGardeCentraleCodeArbitraire(unittest.TestCase):
    """La protection est dans l'outil, pas seulement dans le classement."""

    def setUp(self):
        from core.ai_engine import FONCTIONS_DISPONIBLES

        self.appels = []
        self.outils = dict(FONCTIONS_DISPONIBLES)

        def faux_python(chemin):
            self.appels.append(chemin)
            return "SUCCES code 0"

        def faux_suppression(chemin):
            self.appels.append(chemin)
            return "Dossier supprime."

        self.outils["executer_programme_python"] = faux_python
        self.outils["supprimer_dossier"] = faux_suppression

    def _executer(self, outil, message, agent="08_testeur_ia",
                  chemin="espace_travail/main.py"):
        from unittest.mock import patch as _patch

        moteur = _moteur_ia()
        with _patch.dict(
            "core.ai_engine.FONCTIONS_DISPONIBLES", self.outils, clear=False
        ):
            return moteur.executer_outil_hors_llm(
                outil,
                {"chemin": chemin},
                agent=agent,
                outils_autorises=[outil],
                message_utilisateur=message,
            )

    def test_code_arbitraire_bloque_sur_demande_informative(self):
        for message in (
            "comment supprimer le fichier test.py ?",
            "explique comment exécuter main.py",
        ):
            with self.subTest(message=message):
                self.appels.clear()
                entree = self._executer("executer_programme_python", message)
                self.assertEqual(entree["statut"], "execution_non_autorisee")
                self.assertFalse(entree["execute"])
                self.assertEqual(self.appels, [])

    def test_code_arbitraire_bloque_sur_negation(self):
        for message in (
            "ne vide pas le dossier build",
            "do not delete the file test.py",
        ):
            with self.subTest(message=message):
                self.appels.clear()
                entree = self._executer("executer_programme_python", message)
                self.assertEqual(entree["statut"], "execution_non_autorisee")
                self.assertFalse(entree["execute"])
                self.assertEqual(self.appels, [])

    def test_code_arbitraire_bloque_sans_ordre_d_execution(self):
        self.appels.clear()
        entree = self._executer(
            "executer_programme_python", "delete the file test.py"
        )
        self.assertEqual(entree["statut"], "execution_non_autorisee")
        self.assertEqual(self.appels, [])

    def test_code_arbitraire_benin_reste_executable(self):
        self.appels.clear()
        entree = self._executer(
            "executer_programme_python", "exécute le script main.py"
        )
        self.assertTrue(entree["execute"])
        self.assertEqual(self.appels, ["espace_travail/main.py"])

    def test_suppression_bloquee_sur_negation_et_question(self):
        for message in (
            "ne vide pas le dossier build",
            "n'efface pas le dossier build",
            "comment supprimer le dossier build ?",
        ):
            with self.subTest(message=message):
                self.appels.clear()
                entree = self._executer(
                    "supprimer_dossier", message, agent="01_developpeur",
                    chemin="build",
                )
                self.assertEqual(entree["statut"], "suppression_non_autorisee")
                self.assertFalse(entree["execute"])
                self.assertEqual(self.appels, [])

    def test_suppression_explicite_conservee(self):
        self.appels.clear()
        entree = self._executer(
            "supprimer_dossier", "supprime le dossier build",
            agent="01_developpeur", chemin="build",
        )
        self.assertTrue(entree["execute"])
        self.assertEqual(self.appels, ["build"])


if __name__ == "__main__":
    unittest.main()
