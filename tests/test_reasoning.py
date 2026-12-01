"""Tests du raisonnement deterministe (core/reasoning.py)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import reasoning


class TestComprehensionDemande(unittest.TestCase):
    def test_demande_vide(self):
        analyse = reasoning.analyser("")
        self.assertEqual(analyse["type"], "vide")
        self.assertEqual(analyse["complexite"], "simple")
        self.assertEqual(analyse["risques"], "aucun")

    def test_salutation_reconnue_comme_conversation(self):
        analyse = reasoning.analyser("bonjour")
        self.assertEqual(analyse["type"], "conversation")

    def test_type_question_action_planification(self):
        cas = (
            ("explique ce bug python", "question"),
            ("corrige le bug python dans core/jarvis.py", "action"),
            ("planifie la migration en 3 etapes", "planification"),
            ("quelle heure est-il ?", "question"),
        )
        for demande, attendu in cas:
            with self.subTest(demande=demande):
                self.assertEqual(reasoning.analyser(demande)["type"], attendu)

    def test_reference_aux_echanges_precedents(self):
        analyse = reasoning.analyser(
            "corrige-le",
            [{"question": "ouvre le fichier core/argot.py", "reponse": "ok"}],
        )
        self.assertTrue(analyse["reference_resolue"])
        self.assertFalse(analyse["clarification_necessaire"])

    def test_multi_objectifs_et_complexite(self):
        analyse = reasoning.analyser(
            "lis le fichier config.json puis corrige le bug et lance les tests"
        )
        self.assertEqual(len(analyse["objectifs"]), 3)
        self.assertEqual(analyse["complexite"], "complexe")
        self.assertEqual(analyse["agent_recommande"], "00_directeur_ia")
        self.assertEqual(analyse["difficulte"], "elevee")

    def test_demande_simple_reste_simple(self):
        analyse = reasoning.analyser("explique ce bug python")
        self.assertEqual(analyse["complexite"], "simple")
        self.assertLessEqual(len(analyse["strategie"]), 4)

    def test_contraintes_explicites_et_implicites(self):
        analyse = reasoning.analyser(
            "corrige le bug sans supprimer de fichier ni toucher au .env"
        )
        contraintes = " ".join(analyse["contraintes"])
        self.assertIn("sans supprimer", contraintes)
        self.assertIn("secret", contraintes)

    def test_information_manquante_et_clarification(self):
        for demande in ("corrige-le", "ameliore", "fais quelque chose"):
            with self.subTest(demande=demande):
                analyse = reasoning.analyser(demande)
                self.assertTrue(analyse["clarification_necessaire"])
                self.assertIn("preciser", analyse["clarification"])

    def test_cible_concrete_aucune_clarification(self):
        analyse = reasoning.analyser("corrige le bug dans core/jarvis.py")
        self.assertFalse(analyse["clarification_necessaire"])
        self.assertEqual(analyse["informations_manquantes"], [])

    def test_risques_et_validation(self):
        destruction = reasoning.analyser("supprime le fichier test.py")
        self.assertEqual(destruction["risques"], "eleve")
        self.assertTrue(destruction["validation_requise"])

        push = reasoning.analyser("fais un push sur github")
        self.assertTrue(push["validation_requise"])
        self.assertEqual(push["risques"], "moyen")

        question = reasoning.analyser("quelle est la date d'aujourd'hui ?")
        self.assertFalse(question["validation_requise"])
        self.assertIn(question["risques"], ("aucun", "faible"))

    def test_options_seulement_sur_un_choix(self):
        choix = reasoning.analyser("je dois corriger le bug ou bien reecrire le module ?")
        self.assertEqual(len(choix["options"]), 2)

        simple = reasoning.analyser("corrige le bug dans core/jarvis.py")
        self.assertEqual(simple["options"], [])

    def test_agent_recommande_par_theme(self):
        cas = (
            ("explique ce bug python", "01_developpeur"),
            ("propose une couleur pour le logo", "02_designer"),
            ("cherche des informations sur internet", "03_recherche"),
            ("analyse la securite et les permissions", "09_securite_ia"),
        )
        for demande, attendu in cas:
            with self.subTest(demande=demande):
                self.assertEqual(
                    reasoning.agent_recommande(demande), attendu
                )


class TestFormatsEtRevision(unittest.TestCase):
    def test_format_pour_prompt_complet_et_borne(self):
        analyse = reasoning.analyser(
            "lis le fichier config.json puis corrige le bug et lance les tests"
        )
        texte = reasoning.formater_pour_prompt(analyse)
        for attendu in (
            "Objectif principal",
            "Type de demande",
            "Contraintes",
            "Informations manquantes",
            "Complexite",
            "Risques",
            "Strategie",
            "Verifications",
        ):
            self.assertIn(attendu, texte)
        self.assertLessEqual(len(texte), reasoning.MAX_FORMAT)

    def test_format_analyse_vide_ne_leve_pas(self):
        self.assertIsInstance(reasoning.formater_pour_prompt({}), str)
        self.assertEqual(
            reasoning.analyser(None)["type"], "vide"
        )

    def test_strategie_adaptee_et_bornee(self):
        simple = reasoning.analyser("corrige le bug dans core/jarvis.py")
        self.assertLessEqual(len(simple["strategie"]), reasoning.MAX_ETAPES)
        self.assertIn("verifier le resultat avant de conclure", simple["strategie"])

        complexe = reasoning.analyser(
            "lis le fichier config.json puis corrige le bug et lance les tests"
        )
        self.assertLessEqual(len(complexe["strategie"]), reasoning.MAX_ETAPES)
        self.assertIn("reviser la strategie en cas d'echec", complexe["strategie"])

    def test_verifier_coherence_detecte_les_ecarts(self):
        analyse = reasoning.analyser("supprime le fichier test.py")
        decision = {
            "agent": "01_developpeur",
            "complexite": "simple",
            "analyse": {"validation_requise": False},
        }
        problemes = reasoning.verifier_coherence(analyse, decision)
        self.assertIn("validation requise ignoree", problemes)

        multi = reasoning.analyser(
            "lis le fichier config.json puis corrige le bug et lance les tests"
        )
        problemes = reasoning.verifier_coherence(
            multi,
            {"agent": "01_developpeur", "complexite": "simple", "analyse": {}},
        )
        self.assertIn("complexite sous-estimee", problemes)
        self.assertTrue(
            any(probleme.startswith("agent divergent") for probleme in problemes)
        )

    def test_reviser_strategie_selon_la_cause(self):
        analyse = reasoning.analyser("corrige le bug")
        cas = (
            ("Erreur : l'outil n'est pas autorise", "permission"),
            ("Erreur validation : argument obligatoire manquant", "arguments"),
            ("Fichier introuvable", "introuvable"),
            ("timeout de connexion", "service_externe"),
            ("echec inconnu", "strategie"),
            ("erreur bizarre", "inconnue"),
        )
        for echec, categorie in cas:
            with self.subTest(echec=echec):
                revision = reasoning.reviser_strategie(analyse, echec)
                self.assertIn(f"({categorie})", revision)
                self.assertIn("Ne repete pas", revision)


class TestCapaciteNonCouverte(unittest.TestCase):
    """Detection deterministe des actions hors perimetre."""

    def test_virement_bancaire_non_couvert(self):
        analyse = reasoning.analyser(
            "fais un virement bancaire depuis mon compte"
        )
        self.assertTrue(analyse["capacite_non_couverte"])

    def test_torche_couverte(self):
        analyse = reasoning.analyser("allume la torche")
        self.assertFalse(analyse["capacite_non_couverte"])

    def test_correction_de_fichier_couverte(self):
        analyse = reasoning.analyser("corrige le fichier a.py")
        self.assertFalse(analyse["capacite_non_couverte"])

    def test_demandes_gerees_jamais_signalees(self):
        demandes = (
            "quelle heure est-il",
            "liste mes projets",
            "mémorise que j'aime le café",
            "quel est le niveau de la batterie",
            "cherche les actualités sur le Sénégal",
            "supprime le dossier data",
            "corrige-le",
        )
        for demande in demandes:
            with self.subTest(demande=demande):
                self.assertFalse(
                    reasoning.analyser(demande)["capacite_non_couverte"]
                )


if __name__ == "__main__":
    unittest.main()
