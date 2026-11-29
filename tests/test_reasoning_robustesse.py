"""Tests de robustesse du raisonnement (Phase 1 corrective).

Couvre les cas signales par l'analyse ciblee : marqueurs conversationnels,
negations, faux positifs de risques, secrets et clarifications.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import reasoning


class TestRisquesEtNegations(unittest.TestCase):
    def test_marqueur_conversation_ne_masque_pas_une_action_destructive(self):
        for demande in (
            "super, supprime le fichier test.py",
            "ok corrige le bug",
            "merci de corriger le bug",
        ):
            with self.subTest(demande=demande):
                analyse = reasoning.analyser(demande)
                self.assertEqual(analyse["type"], "action")

        analyse = reasoning.analyser("super, supprime le fichier test.py")
        self.assertEqual(analyse["risques"], "eleve")
        self.assertTrue(analyse["validation_requise"])

    def test_negation_vide_n_est_pas_destructive(self):
        analyse = reasoning.analyser(
            "vérifie que le fichier n'est pas vide"
        )
        self.assertEqual(analyse["type"], "action")
        self.assertNotEqual(analyse["risques"], "eleve")
        self.assertFalse(analyse["validation_requise"])
        self.assertFalse(analyse["clarification_necessaire"])

    def test_force_du_signal_non_destructive(self):
        analyse = reasoning.analyser("augmente la force du signal")
        self.assertFalse(analyse["validation_requise"])

    def test_contrainte_negative_non_destructive(self):
        analyse = reasoning.analyser(
            "corrige le bug sans supprimer de fichier"
        )
        self.assertFalse(analyse["validation_requise"])
        self.assertIn(
            "sans supprimer", " ".join(analyse["contraintes"])
        )

    def test_publication_d_article_non_assimilee_a_un_deploiement(self):
        analyse = reasoning.analyser("publie un article sur le blog")
        self.assertFalse(analyse["validation_requise"])

    def test_deploiement_en_production_reste_protege(self):
        analyse = reasoning.analyser("déploie en production")
        self.assertEqual(analyse["risques"], "moyen")
        self.assertTrue(analyse["validation_requise"])

    def test_tokens_du_prompt_ne_sont_pas_un_secret(self):
        for demande in ("compte les tokens du prompt", "explique le token"):
            with self.subTest(demande=demande):
                analyse = reasoning.analyser(demande)
                self.assertNotIn(
                    "ne jamais afficher, demander ni enregistrer un secret",
                    analyse["contraintes"],
                )

    def test_question_sur_une_suppression_non_protegee(self):
        analyse = reasoning.analyser(
            "explique comment supprimer un fichier"
        )
        self.assertEqual(analyse["type"], "question")
        self.assertFalse(analyse["validation_requise"])
        # La question est informative : elle ne declenche aucune action.
        self.assertTrue(analyse["destructif"])

    def test_questions_de_suppression_jamais_executables(self):
        for demande in (
            "comment supprimer le fichier test.py ?",
            "peux-tu supprimer le fichier test.py ?",
            "est-ce que tu peux supprimer le fichier test.py ?",
            "explique comment supprimer le fichier test.py",
        ):
            with self.subTest(demande=demande):
                analyse = reasoning.analyser(demande)
                self.assertIn(analyse["type"], ("question", "information"))
                self.assertTrue(analyse["destructif"])

    def test_negation_ne_supprime_pas(self):
        for demande in (
            "ne supprime pas le fichier test.py",
            "ne vide pas le dossier build",
            "n'efface jamais le fichier test.py",
        ):
            with self.subTest(demande=demande):
                analyse = reasoning.analyser(demande)
                self.assertFalse(analyse["destructif"])
                self.assertFalse(analyse["validation_requise"])

    def test_contrainte_sans_supprimer_non_destructive(self):
        analyse = reasoning.analyser("sans supprimer les fichiers")
        self.assertFalse(analyse["destructif"])
        self.assertFalse(analyse["validation_requise"])

    def test_verification_negative_non_destructive(self):
        analyse = reasoning.analyser(
            "vérifie que le fichier n'est pas vide"
        )
        self.assertFalse(analyse["destructif"])
        self.assertFalse(analyse["validation_requise"])

    def test_suppression_nominale_detectee(self):
        analyse = reasoning.analyser("planifie la suppression du fichier test.py")
        self.assertEqual(analyse["type"], "planification")
        self.assertTrue(analyse["destructif"])
        self.assertTrue(analyse["validation_requise"])

    def test_planification_nominale_avec_execution_protegee(self):
        analyse = reasoning.analyser(
            "planifie et execute la suppression du dossier build"
        )
        self.assertTrue(analyse["destructif"])
        self.assertTrue(analyse["validation_requise"])

    def test_verbe_destructif_seul_demande_une_cible(self):
        for demande in ("supprime", "efface tout", "supprime tout"):
            with self.subTest(demande=demande):
                analyse = reasoning.analyser(demande)
                self.assertTrue(analyse["clarification_necessaire"])
                self.assertIn(
                    "la cible precise",
                    " ".join(analyse["informations_manquantes"]),
                )


class TestFormulationsDestructivesOubliees(unittest.TestCase):
    """B1 : les synonymes francais et anglais doivent etre reconnus."""

    def test_synonymes_destructifs_detectes(self):
        for demande in (
            "vide le dossier data",
            "vide tout",
            "nettoie le dossier build",
            "fais le menage dans build",
            "nettoyage du dossier dist",
            "vider le cache",
            "delete the file test.py",
            "clean the build folder",
            "remove the build directory",
            "wipe the data file",
        ):
            with self.subTest(demande=demande):
                analyse = reasoning.analyser(demande)
                self.assertTrue(analyse["destructif"], analyse)
                self.assertEqual(analyse["type"], "action", analyse)
                self.assertTrue(analyse["validation_requise"], analyse)
                self.assertEqual(analyse["risques"], "eleve")

    def test_formulations_benignes_non_destructives(self):
        for demande in (
            "le dossier est vide",
            "vérifie que le dossier est vide",
            "vérifie que le fichier n'est pas vide",
            "nettoie le code",
            "le menage a ete fait",
            "augmente la force du signal",
        ):
            with self.subTest(demande=demande):
                analyse = reasoning.analyser(demande)
                self.assertFalse(analyse["destructif"], analyse)
                self.assertFalse(analyse["validation_requise"], analyse)

    def test_question_sur_un_synonyme_reste_informative(self):
        for demande in (
            "comment vider le cache ?",
            "explique comment nettoyer le dossier build",
        ):
            with self.subTest(demande=demande):
                analyse = reasoning.analyser(demande)
                self.assertIn(analyse["type"], ("question", "information"))
                self.assertFalse(analyse["validation_requise"])


class TestNegationsBranchees(unittest.TestCase):
    """B2 : une negation doit rester visible pour les protections."""

    def test_negations_francaises_et_anglaises_exposees(self):
        for demande in (
            "ne vide pas le dossier build",
            "n'efface pas le dossier build",
            "ne nettoie pas le dossier build",
            "ne supprime jamais le fichier test.py",
            "do not delete the file test.py",
            "ne fais pas le menage dans build",
        ):
            with self.subTest(demande=demande):
                analyse = reasoning.analyser(demande)
                self.assertFalse(analyse["destructif"], analyse)
                self.assertTrue(analyse["negation_destructive"], analyse)
                self.assertFalse(analyse["validation_requise"], analyse)

    def test_negation_sur_une_action_benigne(self):
        analyse = reasoning.analyser("corrige le bug sans supprimer de fichier")
        self.assertFalse(analyse["destructif"])
        self.assertTrue(analyse["negation_destructive"])


class TestClarifications(unittest.TestCase):
    def test_cibles_explicites_sans_clarification(self):
        for demande in (
            "corrige le bug",
            "modifie le fichier config",
            "supprime le dossier build",
            "corrige le bug dans core/jarvis.py",
        ):
            with self.subTest(demande=demande):
                analyse = reasoning.analyser(demande)
                self.assertFalse(
                    analyse["clarification_necessaire"],
                    analyse["informations_manquantes"],
                )

    def test_anaphore_sans_cible_demande_une_clarification(self):
        analyse = reasoning.analyser("supprime-le")
        self.assertTrue(analyse["clarification_necessaire"])
        self.assertIn(
            "la cible precise", " ".join(analyse["informations_manquantes"])
        )

    def test_anaphore_resolue_par_l_historique(self):
        historique = [
            {"question": "corrige le bug dans core/jarvis.py", "reponse": "ok"}
        ]
        analyse = reasoning.analyser("corrige-le", historique)
        self.assertTrue(analyse["reference_resolue"])
        self.assertFalse(analyse["clarification_necessaire"])

    def test_continue_reprend_le_dernier_objectif_sans_fichier(self):
        historique = [{"question": "crée un site web", "reponse": "ok"}]
        analyse = reasoning.analyser("continue", historique)
        self.assertTrue(analyse["reference_resolue"])
        self.assertFalse(analyse["clarification_necessaire"])

    def test_continue_sans_historique_demande_l_objectif(self):
        analyse = reasoning.analyser("continue")
        self.assertTrue(analyse["clarification_necessaire"])
        self.assertIn(
            "l'objectif a reprendre",
            " ".join(analyse["informations_manquantes"]),
        )

    def test_bonjour_reste_une_conversation(self):
        self.assertEqual(reasoning.analyser("bonjour")["type"], "conversation")


if __name__ == "__main__":
    unittest.main()
