"""Verifie le routeur sur une configuration de test isolee.

Remplace l'ancien script qui instanciait ``AIEngine`` avec la configuration
reelle et lancait un appel reseau des l'import du module. Aucune requete
reseau n'est effectuee : les fournisseurs sont simules et l'ordre de passage
est verifie.
"""
import json
import unittest
from unittest import mock

import core.ai_engine as moteur

CONFIGURATION_TEST = {
    "providers": [
        {
            "nom": "groq",
            "priorite": 1,
            "statut": "actif",
            "api_key_env": "GROQ_API_KEY_TEST",
            "url": "http://faux.invalid/groq",
            "model": "modele-test-groq",
            "type": "openai_compatible",
        },
        {
            "nom": "mistral",
            "priorite": 2,
            "statut": "actif",
            "api_key_env": "MISTRAL_API_KEY_TEST",
            "url": "http://faux.invalid/mistral",
            "model": "modele-test-mistral",
            "type": "openai_compatible",
        },
    ]
}


def construire_moteur_isole():
    """Instancie AIEngine sur la configuration de test, sans config reelle."""
    ouverture = mock.mock_open(read_data=json.dumps(CONFIGURATION_TEST))
    with mock.patch.object(moteur, "open", ouverture, create=True):
        return moteur.AIEngine()


class TestRouteurConfigurationIsolee(unittest.TestCase):
    def setUp(self):
        self.moteur = construire_moteur_isole()
        self.appels = []

    def simuler(self, nom, reponse=None, erreur=None):
        def faux(message, contexte="", historique=None, **kwargs):
            self.appels.append(nom)
            if erreur is not None:
                raise Exception(erreur)
            return reponse

        patcher = mock.patch.object(self.moteur, "_demander_" + nom, faux)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_utilise_uniquement_la_configuration_de_test(self):
        self.assertEqual(self.moteur.router.fournisseurs, ["groq", "mistral"])
        self.assertEqual(
            self.moteur.providers["groq"]["url"], "http://faux.invalid/groq"
        )

    def test_reponse_du_premier_fournisseur(self):
        self.simuler("groq", reponse="reponse test")
        self.simuler("mistral", reponse="ne doit pas servir")
        self.assertEqual(self.moteur.router.demander("bonjour"), "reponse test")
        self.assertEqual(self.appels, ["groq"])

    def test_bascule_vers_le_second_si_le_premier_echoue(self):
        self.simuler("groq", erreur="panne simulee")
        self.simuler("mistral", reponse="reponse de secours")
        self.assertEqual(
            self.moteur.router.demander("bonjour"), "reponse de secours"
        )
        self.assertEqual(self.appels, ["groq", "mistral"])

    def test_tous_indisponibles_sans_reseau(self):
        self.simuler("groq", erreur="panne simulee")
        self.simuler("mistral", erreur="panne simulee")
        reponse = self.moteur.router.demander("bonjour")
        self.assertTrue(reponse.startswith("Toutes les IA sont indisponibles"))


if __name__ == "__main__":
    unittest.main()
