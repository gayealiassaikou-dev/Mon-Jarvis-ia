import unittest
from core.ai_engine import AIEngine


class TestVerificationResultats(unittest.TestCase):
    def test_resultat_sans_preuve_est_inconnu(self):
        moteur = AIEngine()
        resultat = moteur._normaliser_resultat_outil(
            "outil_test", {}, "termine", disponible=True, autorise=True,
            arguments_valides=True, execute=True,
            verification={"verifie": None, "details": "preuve absente"},
        )
        self.assertEqual(resultat["statut"], "verification_inconnue")
        self.assertIsNone(resultat["verification"]["verifie"])

    def test_action_non_executee_est_un_echec(self):
        moteur = AIEngine()
        resultat = moteur._normaliser_resultat_outil(
            "outil_test", {}, "Erreur", disponible=True, autorise=True,
            arguments_valides=True, execute=False,
            verification={"verifie": None},
        )
        self.assertEqual(resultat["statut"], "echec_execution")

    def test_outil_sans_verification_specifique_non_confirme(self):
        moteur = AIEngine()
        verification = moteur._verifier_resultat_outil(
            "outil_inconnu", {}, "Action réussie"
        )
        self.assertIsNone(verification["verifie"])


    def test_lecture_retourne_none_non_verifie(self):
        moteur = AIEngine()
        verification = moteur._verifier_resultat_outil(
            "lire_fichier", {"chemin": "exemple.txt"}, None
        )
        self.assertFalse(verification["verifie"])


if __name__ == "__main__":
    unittest.main()
