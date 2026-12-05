"""Tests hors ligne du client API Daande Lenol.

Aucun appel reseau reel : le module requests est remplace par un faux
module dans sys.modules, et les reponses HTTP sont simulees.
Le jeton utilise est factice et ne doit jamais apparaitre dans les
messages d'erreur.

Contrat officiel teste ici :
    POST /api/v1/pulaar/execute
    GET  /api/v1/pulaar/capabilities

Execution : PYTHONPATH=. python tests/test_daande_client.py
"""
import json
import os
import sys
import types
import unittest
from unittest import mock

from core import tools_daande as client

JETON_FACTICE = "jeton-secret-daande-98"
URL_FACTICE = "https://daande.test"
ROUTE_EXECUTION = URL_FACTICE + "/api/v1/pulaar/execute"
ROUTE_CAPACITES = URL_FACTICE + "/api/v1/pulaar/capabilities"


class FauxExceptions:
    """Exceptions minimales compatibles avec requests.exceptions."""

    class RequestException(Exception):
        pass

    class Timeout(RequestException):
        pass

    class ConnectionError(RequestException):
        pass

    class HTTPError(RequestException):
        pass


class FausseReponse:
    """Reponse HTTP minimale compatible avec tools_daande."""

    def __init__(
        self,
        statut=200,
        donnees=None,
        texte="",
        entetes=None,
        lignes=None,
        json_leve=None,
    ):
        self.status_code = statut
        self._donnees = donnees
        self.text = texte
        self.headers = entetes or {}
        self._lignes = lignes or []
        self._json_leve = json_leve

    def json(self):
        if self._json_leve is not None:
            raise self._json_leve
        return self._donnees

    def iter_lines(self):
        for ligne in self._lignes:
            yield ligne


class TestDaandeClient(unittest.TestCase):
    def setUp(self):
        self.environ = mock.patch.dict(
            os.environ,
            {
                client.VARIABLE_URL: URL_FACTICE,
                client.VARIABLE_JETON: JETON_FACTICE,
            },
        )
        self.environ.start()
        self.addCleanup(self.environ.stop)
        self.appels = []
        self._reponses = []
        self._installer_faux_requests()
        self._sommeil = mock.patch.object(
            client.time, "sleep", mock.Mock()
        )
        self.sommeil = self._sommeil.start()
        self.addCleanup(self._sommeil.stop)

    def _installer_faux_requests(self):
        module = types.ModuleType("requests")
        module.exceptions = FauxExceptions
        appels = self.appels
        reponses = self._reponses

        def _consummer(methode, url, headers, timeout):
            appels.append(
                {
                    "methode": methode,
                    "url": url,
                    "headers": headers,
                    "timeout": timeout,
                }
            )
            if not reponses:
                raise AssertionError("appel HTTP inattendu")
            reponse = reponses.pop(0)
            if isinstance(reponse, Exception):
                raise reponse
            return reponse

        def post(url, headers=None, json=None, timeout=None):
            appel = {
                "methode": "POST",
                "url": url,
                "headers": headers,
                "json": json,
                "timeout": timeout,
            }
            appels.append(appel)
            if not reponses:
                raise AssertionError("appel HTTP inattendu")
            reponse = reponses.pop(0)
            if isinstance(reponse, Exception):
                raise reponse
            return reponse

        def get(url, headers=None, timeout=None):
            return _consummer("GET", url, headers, timeout)

        module.post = post
        module.get = get
        patch = mock.patch.dict(sys.modules, {"requests": module})
        patch.start()
        self.addCleanup(patch.stop)

    def _repondre(self, *reponses):
        self._reponses.extend(reponses)

    # --- Configuration et authentification ---------------------------

    def test_configuration_absente_refuse_de_fonctionner(self):
        with mock.patch.dict(
            os.environ,
            {client.VARIABLE_URL: "", client.VARIABLE_JETON: ""},
        ):
            with self.assertRaises(client.DaandeConfigurationAbsente) as contexte:
                client.traduire("Jam waɗi")
        message = str(contexte.exception)
        self.assertIn(client.VARIABLE_URL, message)
        self.assertIn(client.VARIABLE_JETON, message)
        self.assertEqual(self.appels, [])

    def test_jeton_absent_refuse_de_fonctionner(self):
        with mock.patch.dict(os.environ, {client.VARIABLE_JETON: ""}):
            with self.assertRaises(client.DaandeConfigurationAbsente) as contexte:
                client.analyser_phrase("Jam waɗi")
        self.assertIn(client.VARIABLE_JETON, str(contexte.exception))
        self.assertEqual(self.appels, [])

    def test_url_invalide_refusee(self):
        with mock.patch.dict(
            os.environ, {client.VARIABLE_URL: "daande.test/api"}
        ):
            with self.assertRaises(client.DaandeConfigurationAbsente):
                client.definir_mot("jam")
        self.assertEqual(self.appels, [])

    def test_authentification_refusee_sans_fuite_du_jeton(self):
        self._repondre(
            FausseReponse(statut=401, texte=f"invalid token {JETON_FACTICE}")
        )
        with self.assertRaises(client.DaandeAuthentificationRefusee) as contexte:
            client.traduire("Jam waɗi")
        self.assertNotIn(JETON_FACTICE, str(contexte.exception))

    # --- Contrat officiel : route et enveloppe RPC -------------------

    def test_adresse_et_entetes_de_la_requete(self):
        self._repondre(FausseReponse(donnees={"result": "Ca va bien"}))
        client.traduire("Jam waɗi")

        self.assertEqual(len(self.appels), 1)
        appel = self.appels[0]
        self.assertEqual(appel["url"], ROUTE_EXECUTION)
        self.assertEqual(
            appel["headers"]["Authorization"], f"Bearer {JETON_FACTICE}"
        )
        self.assertEqual(appel["headers"]["Content-Type"], "application/json")
        self.assertEqual(
            appel["json"],
            {
                "operation": "translate",
                "params": {
                    "text": "Jam waɗi",
                    "source": "francais",
                    "target": "pulaar",
                },
            },
        )
        self.assertEqual(
            appel["timeout"], (client.DELAI_CONNEXION, client.DELAI_LECTURE)
        )

    def test_les_six_operations_utilisent_les_bons_chemins(self):
        cas = [
            (client.traduire, ("Jam waɗi",), "translate", "text"),
            (client.analyser_phrase, ("Jam waɗi",), "analyze_sentence", "text"),
            (client.definir_mot, ("jam",), "define_word", "word"),
            (client.verifier_orthographe, ("jam wadi",), "check_spelling", "text"),
            (client.chercher_connaissance, ("fouta",), "search_knowledge", "query"),
            (client.prononcer, ("jam",), "get_pronunciation", "word"),
        ]
        for fonction, arguments, operation, champ in cas:
            with self.subTest(operation=operation):
                self.appels.clear()
                self._repondre(FausseReponse(donnees={"ok": True}))
                resultat = fonction(*arguments)
                self.assertEqual(resultat, {"ok": True})
                self.assertEqual(self.appels[0]["url"], ROUTE_EXECUTION)
                self.assertEqual(self.appels[0]["json"]["operation"], operation)
                self.assertIn(champ, self.appels[0]["json"]["params"])

    def test_les_six_operations_sont_declarees(self):
        self.assertEqual(
            set(client.OPERATIONS),
            {
                "translate",
                "analyze_sentence",
                "define_word",
                "check_spelling",
                "search_knowledge",
                "get_pronunciation",
            },
        )

    def test_limite_de_recherche_transmise(self):
        self._repondre(FausseReponse(donnees={"resultats": []}))
        client.chercher_connaissance("fouta", limite=3)
        self.assertEqual(
            self.appels[0]["json"],
            {
                "operation": "search_knowledge",
                "params": {"query": "fouta", "limit": 3},
            },
        )

    def test_saisie_invalide_refusee_sans_appel(self):
        for appel in (
            lambda: client.traduire("   "),
            lambda: client.analyser_phrase(None),
            lambda: client.definir_mot(""),
            lambda: client.verifier_orthographe(""),
            lambda: client.chercher_connaissance(""),
            lambda: client.prononcer(""),
        ):
            with self.subTest():
                with self.assertRaises(ValueError):
                    appel()
        self.assertEqual(self.appels, [])

    # --- Capacites (GET officiel) ------------------------------------

    def test_capacites_utilise_la_route_officielle(self):
        self._repondre(
            FausseReponse(
                donnees={"operations": list(client.OPERATIONS), "langue": "pulaar"}
            )
        )
        resultat = client.capacites()
        self.assertEqual(resultat["langue"], "pulaar")
        self.assertEqual(len(self.appels), 1)
        appel = self.appels[0]
        self.assertEqual(appel["methode"], "GET")
        self.assertEqual(appel["url"], ROUTE_CAPACITES)
        self.assertEqual(
            appel["headers"]["Authorization"], f"Bearer {JETON_FACTICE}"
        )
        self.assertNotIn("Content-Type", appel["headers"])
        self.assertEqual(
            appel["timeout"], (client.DELAI_CONNEXION, client.DELAI_LECTURE)
        )

    def test_capacites_erreur_http(self):
        self._repondre(FausseReponse(statut=503, texte="maintenance"))
        with self.assertRaises(client.DaandeIndisponible):
            client.capacites()

    def test_base_avec_api_v1_ou_barre_finale(self):
        for url in (
            URL_FACTICE + "/",
            URL_FACTICE + "/api/v1",
            URL_FACTICE + "/api/v1/",
        ):
            with self.subTest(url=url):
                self.appels.clear()
                self._repondre(FausseReponse(donnees={"ok": True}))
                with mock.patch.dict(os.environ, {client.VARIABLE_URL: url}):
                    client.traduire("Jam waɗi")
                self.assertEqual(self.appels[0]["url"], ROUTE_EXECUTION)

    def test_operation_inconnue_refusee_sans_appel(self):
        with self.assertRaises(ValueError):
            client._poster("route_inconnue", {})
        self.assertEqual(self.appels, [])

    def test_aucune_route_individuelle_dans_le_module(self):
        with open(client.__file__, encoding="utf-8") as fichier:
            source = fichier.read()
        self.assertIn(client.CHEMIN_EXECUTION, source)
        self.assertIn(client.CHEMIN_CAPACITES, source)
        for chemin in (
            '"/translate"',
            '"/analyze_sentence"',
            '"/define_word"',
            '"/check_spelling"',
            '"/search_knowledge"',
            '"/get_pronunciation"',
        ):
            with self.subTest(chemin=chemin):
                self.assertNotIn(chemin, source)

    # --- Erreurs HTTP ------------------------------------------------

    def test_erreur_serveur_indisponible(self):
        self._repondre(FausseReponse(statut=503, texte="maintenance"))
        with self.assertRaises(client.DaandeIndisponible) as contexte:
            client.traduire("Jam waɗi")
        self.assertIn("503", str(contexte.exception))

    def test_erreur_client_reponse_invalide(self):
        self._repondre(FausseReponse(statut=400, texte="mauvais champ"))
        with self.assertRaises(client.DaandeReponseInvalide):
            client.traduire("Jam waɗi")

    def test_limite_atteinte_sans_reprise_possible(self):
        self._repondre(
            FausseReponse(statut=429, entetes={"retry-after": "60"}),
            FausseReponse(statut=429, entetes={"retry-after": "60"}),
        )
        with self.assertRaises(client.DaandeLimiteAtteinte):
            client.traduire("Jam waɗi")
        self.assertEqual(len(self.appels), 1)
        self.sommeil.assert_not_called()

    def test_limite_atteinte_avec_reprise_courte(self):
        self._repondre(
            FausseReponse(statut=429, entetes={"retry-after": "0"}),
            FausseReponse(donnees={"result": "Jam waɗi"}),
        )
        resultat = client.traduire("Ca va bien")
        self.assertEqual(resultat, {"result": "Jam waɗi"})
        self.assertEqual(len(self.appels), 2)
        self.sommeil.assert_called_once_with(0.0)

    def test_delai_depasse(self):
        self._repondre(FauxExceptions.Timeout("trop lent"))
        with self.assertRaises(client.DaandeDelaiDepasse):
            client.traduire("Jam waɗi")
        self.assertEqual(
            self.appels[0]["timeout"],
            (client.DELAI_CONNEXION, client.DELAI_LECTURE),
        )

    def test_fournisseur_injoignable(self):
        self._repondre(FauxExceptions.ConnectionError("reseau coupe"))
        with self.assertRaises(client.DaandeInjoignable):
            client.traduire("Jam waɗi")

    def test_json_invalide(self):
        self._repondre(
            FausseReponse(json_leve=json.JSONDecodeError("x", "y", 0))
        )
        with self.assertRaises(client.DaandeReponseInvalide):
            client.traduire("Jam waɗi")

    def test_reponse_non_objet_refusee(self):
        self._repondre(FausseReponse(donnees=["pas", "un", "objet"]))
        with self.assertRaises(client.DaandeReponseInvalide):
            client.traduire("Jam waɗi")

    def test_erreur_api_dans_le_json(self):
        self._repondre(
            FausseReponse(
                donnees={"error": {"message": f"jeton refuse : {JETON_FACTICE}"}}
            )
        )
        with self.assertRaises(client.DaandeReponseInvalide) as contexte:
            client.traduire("Jam waɗi")
        self.assertIn("erreur API", str(contexte.exception))
        self.assertNotIn(JETON_FACTICE, str(contexte.exception))

    # --- Flux SSE ----------------------------------------------------

    def test_flux_sse_concatene_le_texte(self):
        self._repondre(
            FausseReponse(
                entetes={"content-type": "text/event-stream; charset=utf-8"},
                lignes=[
                    b'data: {"texte": "Jam "}',
                    b"",
                    b"data: " + json.dumps({"texte": "wa\u0257i"}).encode("utf-8"),
                    b"data: [DONE]",
                ],
            )
        )
        resultat = client.traduire("Ca va bien")
        self.assertEqual(resultat, {"resultat": "Jam waɗi", "flux": "sse"})
        self.assertEqual(self.appels[0]["url"], ROUTE_EXECUTION)

    def test_flux_sse_erreur_masque_le_jeton(self):
        self._repondre(
            FausseReponse(
                entetes={"content-type": "text/event-stream"},
                lignes=[
                    b'data: {"error": {"message": "jeton invalide : '
                    + JETON_FACTICE.encode("utf-8")
                    + b'"}}'
                ],
            )
        )
        with self.assertRaises(client.DaandeReponseInvalide) as contexte:
            client.traduire("Jam waɗi")
        self.assertNotIn(JETON_FACTICE, str(contexte.exception))
        self.assertIn("[jeton masque]", str(contexte.exception))

    def test_flux_sse_json_casse(self):
        self._repondre(
            FausseReponse(
                entetes={"content-type": "text/event-stream"},
                lignes=[b"data: {pas du json}"],
            )
        )
        with self.assertRaises(client.DaandeReponseInvalide):
            client.traduire("Jam waɗi")

    def test_flux_sse_vide(self):
        self._repondre(
            FausseReponse(
                entetes={"content-type": "text/event-stream"},
                lignes=[b"event: ping"],
            )
        )
        with self.assertRaises(client.DaandeReponseInvalide):
            client.traduire("Jam waɗi")

    # --- Securite du jeton -------------------------------------------

    def test_masquer_retire_tous_les_secrets(self):
        texte = client.masquer(
            f"jeton {JETON_FACTICE} et ADMIN_TOKEN", JETON_FACTICE
        )
        self.assertNotIn(JETON_FACTICE, texte)
        self.assertIn("[jeton masque]", texte)

    def test_le_module_n_utilise_jamais_admin_token(self):
        with open(client.__file__, encoding="utf-8") as fichier:
            source = fichier.read()
        self.assertNotIn('os.getenv("ADMIN_TOKEN")', source)
        self.assertNotIn('os.environ["ADMIN_TOKEN"]', source)
        self.assertNotIn("import logging", source)
        self.assertIn("VARIABLE_JETON", source)
        self.assertIn("Authorization", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
