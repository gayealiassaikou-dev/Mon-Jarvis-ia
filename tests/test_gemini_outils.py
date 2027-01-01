"""Tests hors ligne du chemin Gemini : les outils doivent etre reellement appeles.

Aucun appel reseau : ``requests.post`` est remplace par une fausse reponse
Gemini. Aucune cle API n'est necessaire.
"""
import copy
import unittest
from unittest.mock import patch

import core.ai_engine as moteur
import core.ai_providers as providers


class FausseReponse:
    """Reponse HTTP minimale compatible avec le code de ai_providers."""

    def __init__(self, data, status_code=200):
        self._data = data
        self.status_code = status_code
        self.text = ""

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self._data


def reponse_gemini_texte(texte):
    return FausseReponse({
        "candidates": [{"content": {"role": "model", "parts": [{"text": texte}]}}]
    })


def reponse_gemini_appel(nom, arguments):
    return FausseReponse({
        "candidates": [{
            "content": {
                "role": "model",
                "parts": [{"functionCall": {"name": nom, "args": arguments}}],
            }
        }]
    })


class TestGeminiOutils(unittest.TestCase):
    def setUp(self):
        self.moteur = moteur.AIEngine()
        self.payloads = []
        # Les fournisseurs sont simules : des cles factices suffisent,
        # aucune valeur reelle n'est utilisee et aucun appel ne part.
        self.moteur.gemini_key = "cle-gemini-de-test"
        self.moteur.api_key = "cle-groq-de-test"
        self.moteur.mistral_key = "cle-mistral-de-test"
        self.moteur.openrouter_key = "cle-openrouter-de-test"
        self.moteur.nvidia_key = "cle-nvidia-de-test"

    def faux_post(self, reponses):
        """Retourne un faux requests.post et memorise les payloads envoyes."""
        file_reponses = list(reponses)

        def post(url, headers=None, json=None, timeout=None, **kwargs):
            self.payloads.append(copy.deepcopy(json))
            if not file_reponses:
                raise AssertionError("appel HTTP inattendu")
            return file_reponses.pop(0)

        return post

    def test_sans_outil_autorise_aucune_declaration_vide(self):
        """Sans outil autorise, la requete ne doit pas declarer d'outils.

        Gemini refuse une liste ``functionDeclarations`` vide : le fournisseur
        prioritaire tombait donc en erreur a chaque demande sans outil
        (etape de decision incluse).
        """
        faux = self.faux_post([reponse_gemini_texte("bonjour")])
        with patch.object(providers.requests, "post", faux):
            texte = self.moteur.demander("bonjour", outils_autorises=[])

        self.assertEqual(texte, "bonjour")
        self.assertEqual(len(self.payloads), 1)
        self.assertNotIn("tools", self.payloads[0])
        self.assertNotIn("toolConfig", self.payloads[0])

    def test_mode_action_texte_sans_outil_est_refuse(self):
        """En mode action, un texte sans appel d'outil n'est pas une reponse.

        Le bavardage de Gemini n'est pas rendu a l'utilisateur : le routeur
        essaie le fournisseur suivant, qui repond ici normalement.
        """
        faux = self.faux_post([reponse_gemini_texte("je vais lister le dossier")])
        appels_outil = []
        fournisseurs_appeles = []

        def repli(nom):
            def faux_fournisseur(message, contexte="", historique=None, **kwargs):
                fournisseurs_appeles.append(nom)
                return "reponse de secours"
            return faux_fournisseur

        with patch.object(providers.requests, "post", faux), \
                patch.object(self.moteur, "_executer_outil",
                             side_effect=lambda nom, args: appels_outil.append(nom) or "ok"):
            for nom in ("groq", "mistral", "openrouter", "nvidia"):
                patcher = patch.object(self.moteur, "_demander_" + nom, repli(nom))
                patcher.start()
                self.addCleanup(patcher.stop)

            reponse = self.moteur.demander(
                "liste le dossier",
                outils_autorises=["lister_fichiers"],
                mode_action=True,
            )

        self.assertEqual(reponse, "reponse de secours")
        self.assertNotIn("je vais lister le dossier", str(reponse))
        self.assertEqual(appels_outil, [])
        self.assertIn("groq", fournisseurs_appeles)
        self.assertEqual(self.payloads[0]["toolConfig"]["functionCallingConfig"]["mode"], "ANY")

    def test_appel_d_outil_puis_reponse_finale(self):
        """Un functionCall Gemini execute l'outil et la reponse finale est rendue."""
        faux = self.faux_post([
            reponse_gemini_appel("lister_fichiers", {"dossier": "."}),
            reponse_gemini_texte("Voici la liste."),
        ])
        appels_outil = []

        with patch.object(providers.requests, "post", faux), \
                patch.object(self.moteur, "_executer_outil",
                             side_effect=lambda nom, args: appels_outil.append((nom, args)) or "fichiers"):
            texte = self.moteur.demander(
                "liste le dossier",
                outils_autorises=["lister_fichiers"],
                mode_action=True,
            )

        self.assertEqual(texte, "Voici la liste.")
        self.assertEqual(appels_outil, [("lister_fichiers", {"dossier": "."})])
        # Le premier tour impose l'outil, le second laisse le modele repondre.
        self.assertEqual(self.payloads[0]["toolConfig"]["functionCallingConfig"]["mode"], "ANY")
        self.assertEqual(self.payloads[1]["toolConfig"]["functionCallingConfig"]["mode"], "AUTO")

    def test_appel_ecrire_fichier_imprime_est_recupere_sans_eval(self):
        texte_appel = 'ecrire_fichier("espace_travail/gemini_recupere.txt", "ok")'
        faux = self.faux_post([
            reponse_gemini_texte(texte_appel),
            reponse_gemini_texte("Fichier écrit."),
        ])
        appels = []
        self.moteur.outils_autorises = ["ecrire_fichier"]
        self.moteur.mode_action = True
        with patch.object(providers.requests, "post", faux), \
                patch.object(self.moteur, "_executer_outil",
                             side_effect=lambda nom, args: appels.append((nom, args)) or "ok"):
            texte = self.moteur._demander_gemini("ecris le fichier")
        self.assertEqual(texte, "Fichier écrit.")
        self.assertEqual(appels, [("ecrire_fichier", {
            "chemin": "espace_travail/gemini_recupere.txt", "contenu": "ok"
        })])

    def test_texte_libre_avec_code_est_refuse_sans_execution(self):
        texte = 'ecrire_fichier("x", open("/etc/passwd").read())'
        faux = self.faux_post([reponse_gemini_texte(texte)])
        appels = []
        self.moteur.outils_autorises = ["ecrire_fichier"]
        self.moteur.mode_action = True
        with patch.object(providers.requests, "post", faux), \
                patch.object(self.moteur, "_executer_outil",
                             side_effect=lambda *args: appels.append(args)):
            with self.assertRaisesRegex(Exception, "au lieu d'appeler un outil"):
                self.moteur._demander_gemini("ecris le fichier")
        self.assertEqual(appels, [])

    def test_reponse_gemini_vide_est_remontee_comme_echec(self):
        faux = FausseReponse({
            "candidates": [{
                "content": {"role": "model", "parts": []}
            }]
        })
        with patch.object(providers.requests, "post", self.faux_post([faux])):
            with self.assertRaisesRegex(Exception, "Gemini a renvoye une reponse vide"):
                self.moteur._demander_gemini("bonjour")


if __name__ == "__main__":
    unittest.main()
