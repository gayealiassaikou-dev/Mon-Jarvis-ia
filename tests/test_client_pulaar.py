"""Tests hors ligne de core/client_pulaar.py (aucun appel reseau).

Le module requests est remplace par un faux module dans sys.modules et
les reponses HTTP sont simulees. Aucune fonction ne doit lever
d'exception.

Contrat teste : POST /api/v1/pulaar/execute ({"operation","params"}),
GET /api/v1/pulaar/capabilities, reponses {"ok", "data", "meta"}.

Execution : PYTHONPATH=. python tests/test_client_pulaar.py
"""
import json
import os
import sys
import types
import unittest
from unittest import mock

from core import client_pulaar as client

JETON = "jeton-factice-pulaar-42"
URL = "https://daande.test"
ROUTE_EXECUTION = URL + "/api/v1/pulaar/execute"
ROUTE_CAPACITES = URL + "/api/v1/pulaar/capabilities"

DATA_TRADUCTION = {
    "inputText": "Bonjour",
    "sourceLanguage": "french",
    "targetLanguage": "pulaar",
    "found": True,
    "translation": "Jam waɗi",
    "status": "validated",
    "matches": [],
}


class FauxExceptions:
    class RequestException(Exception):
        pass

    class Timeout(RequestException):
        pass

    class ConnectionError(RequestException):
        pass


class FausseReponse:
    def __init__(self, statut=200, donnees=None, entetes=None, json_leve=None):
        self.status_code = statut
        self._donnees = donnees
        self.headers = entetes or {}
        self._json_leve = json_leve

    def json(self):
        if self._json_leve is not None:
            raise self._json_leve
        return self._donnees


def _succes(operation, data, meta=None):
    return {
        "ok": True,
        "apiVersion": "v1",
        "operation": operation,
        "readOnly": True,
        "validatedOnly": True,
        "data": data,
        "meta": meta or {"durationMs": 12, "enginesUsed": ["lexique"]},
    }


class TestClientPulaar(unittest.TestCase):
    def setUp(self):
        self.environ = mock.patch.dict(
            os.environ,
            {
                client.VARIABLE_URL: URL,
                client.VARIABLE_TOKEN: JETON,
            },
        )
        self.environ.start()
        self.addCleanup(self.environ.stop)

        self.appels = []
        self.reponses = []
        self._faux_requests()

        patcheur = mock.patch.object(client.time, "sleep", mock.Mock())
        self.sommeil = patcheur.start()
        self.addCleanup(patcheur.stop)

    def _faux_requests(self):
        module = types.ModuleType("requests")
        module.exceptions = FauxExceptions
        appels = self.appels
        reponses = self.reponses

        def _suivante(methode, url, headers, timeout, charge=None):
            appel = {
                "methode": methode,
                "url": url,
                "headers": headers,
                "timeout": timeout,
            }
            if charge is not None:
                appel["json"] = charge
            appels.append(appel)
            if not reponses:
                raise AssertionError("appel HTTP inattendu")
            reponse = reponses.pop(0)
            if isinstance(reponse, Exception):
                raise reponse
            return reponse

        def post(url, headers=None, json=None, timeout=None):
            return _suivante("POST", url, headers, timeout, json)

        def get(url, headers=None, timeout=None):
            return _suivante("GET", url, headers, timeout)

        module.post = post
        module.get = get
        patcheur = mock.patch.dict(sys.modules, {"requests": module})
        patcheur.start()
        self.addCleanup(patcheur.stop)

    def _repondre(self, *reponses):
        self.reponses.extend(reponses)

    def _parametres(self):
        return self.appels[-1]["json"]["params"]

    # --- Configuration --------------------------------------------------

    def test_configuration_absente_ne_leve_pas(self):
        for valeurs in (
            {client.VARIABLE_URL: "", client.VARIABLE_TOKEN: ""},
            {client.VARIABLE_URL: URL, client.VARIABLE_TOKEN: ""},
            {client.VARIABLE_URL: "", client.VARIABLE_TOKEN: JETON},
        ):
            with self.subTest(valeurs=valeurs):
                with mock.patch.dict(os.environ, valeurs):
                    resultat = client.traduire("Jam waɗi")
                self.assertFalse(resultat["ok"])
                self.assertEqual(resultat["erreur"]["code"], "CONFIG")
        self.assertEqual(self.appels, [])

    def test_url_non_http_refusee(self):
        with mock.patch.dict(os.environ, {client.VARIABLE_URL: "daande.test"}):
            resultat = client.capacites()
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["erreur"]["code"], "CONFIG")

    def test_base_avec_api_v1_ou_barre_finale(self):
        for url in (URL + "/", URL + "/api/v1", URL + "/api/v1/"):
            with self.subTest(url=url):
                self.appels.clear()
                self._repondre(FausseReponse(donnees=_succes("capabilities", {})))
                with mock.patch.dict(os.environ, {client.VARIABLE_URL: url}):
                    resultat = client.capacites()
                self.assertTrue(resultat["ok"])
                self.assertEqual(self.appels[0]["url"], ROUTE_CAPACITES)

    # --- Routes, enveloppe RPC et noms de parametres --------------------

    def test_capacites_route_et_entetes(self):
        self._repondre(
            FausseReponse(
                donnees={
                    "ok": True,
                    "apiVersion": "v1",
                    "operations": list(client.OPERATIONS),
                }
            )
        )
        resultat = client.capacites()
        self.assertTrue(resultat["ok"])
        appel = self.appels[0]
        self.assertEqual(appel["methode"], "GET")
        self.assertEqual(appel["url"], ROUTE_CAPACITES)
        self.assertEqual(appel["headers"]["Authorization"], f"Bearer {JETON}")
        self.assertNotIn("Content-Type", appel["headers"])
        self.assertEqual(
            appel["timeout"], (client.DELAI_CONNEXION, client.DELAI_LECTURE)
        )

    def test_les_six_operations_utilisent_execute(self):
        cas = [
            (client.traduire, ("Jam waɗi",), "translate"),
            (client.analyser_phrase, ("Jam waɗi",), "analyze_sentence"),
            (client.definir_mot, ("jam",), "define_word"),
            (client.verifier_orthographe, ("jam wadi",), "check_spelling"),
            (client.chercher_connaissance, ("fouta",), "search_knowledge"),
            (client.prononcer, ("jam",), "get_pronunciation"),
        ]
        for fonction, arguments, operation in cas:
            with self.subTest(operation=operation):
                self.appels.clear()
                self._repondre(
                    FausseReponse(donnees=_succes(operation, {"found": True}))
                )
                resultat = fonction(*arguments)
                self.assertTrue(resultat["ok"])
                self.assertEqual(resultat["operation"], operation)
                appel = self.appels[0]
                self.assertEqual(appel["methode"], "POST")
                self.assertEqual(appel["url"], ROUTE_EXECUTION)
                self.assertEqual(appel["headers"]["Content-Type"], "application/json")
                self.assertEqual(appel["json"]["operation"], operation)
                self.assertEqual(
                    set(appel["json"]), {"operation", "params"}
                )

    def test_traduction_sans_target_language(self):
        self._repondre(FausseReponse(donnees=_succes("translate", DATA_TRADUCTION)))
        client.traduire("Bonjour")
        self.assertEqual(
            self.appels[0]["json"],
            {"operation": "translate", "params": {"text": "Bonjour", "limit": 5}},
        )

    def test_traduction_avec_target_language(self):
        self._repondre(FausseReponse(donnees=_succes("translate", DATA_TRADUCTION)))
        client.traduire("Bonjour", targetLanguage="bilingual", limit=2)
        self.assertEqual(
            self._parametres(),
            {"text": "Bonjour", "limit": 2, "targetLanguage": "bilingual"},
        )

    def test_parametres_par_defaut_du_contrat(self):
        attendus = [
            (
                client.analyser_phrase,
                ("Jam waɗi",),
                {"text": "Jam waɗi", "expectedLanguage": "pulaar"},
            ),
            (
                client.definir_mot,
                ("jam",),
                {"word": "jam", "limit": 5},
            ),
            (
                client.verifier_orthographe,
                ("jam wadi",),
                {"text": "jam wadi", "expectedLanguage": "pulaar"},
            ),
            (
                client.chercher_connaissance,
                ("fouta",),
                {
                    "query": "fouta",
                    "maxResults": 5,
                    "maxContextChars": 1800,
                    "minScore": 0.15,
                },
            ),
            (
                client.prononcer,
                ("jam",),
                {
                    "text": "jam",
                    "voiceName": "Zephyr",
                    "style": "naturel",
                    "limit": 4,
                },
            ),
        ]
        for fonction, arguments, attendu in attendus:
            with self.subTest(attendu=attendu):
                self.appels.clear()
                self._repondre(
                    FausseReponse(donnees=_succes("x", {"found": True}))
                )
                fonction(*arguments)
                self.assertEqual(self._parametres(), attendu)

    def test_liste_blanche_des_parametres(self):
        self.assertEqual(
            set(client.PARAMETRES["translate"]), {"text", "targetLanguage", "limit"}
        )
        self.assertNotIn("source", client.PARAMETRES["translate"])
        self.assertNotIn("target", client.PARAMETRES["translate"])
        self.assertEqual(
            set(client.PARAMETRES["search_knowledge"]),
            {"query", "maxResults", "maxContextChars", "minScore"},
        )
        self.assertEqual(
            set(client.PARAMETRES["get_pronunciation"]),
            {"text", "voiceName", "style", "limit"},
        )
        self.assertEqual(
            set(client.PARAMETRES["analyze_sentence"]),
            {"text", "expectedLanguage"},
        )
        self.assertEqual(
            set(client.PARAMETRES["check_spelling"]),
            {"text", "expectedLanguage"},
        )
        self.assertEqual(
            set(client.PARAMETRES["define_word"]), {"word", "limit"}
        )

    def test_parametre_hors_contrat_refuse(self):
        resultat = client._executer("translate", {"texte": "Bonjour"})
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["erreur"]["code"], "ENTREE")
        self.assertIn("hors contrat", resultat["erreur"]["message"])
        self.assertEqual(self.appels, [])

    # --- Bornes, types et valeurs autorisees ---------------------------

    def test_bornes_et_types_refuses_sans_appel(self):
        cas = [
            lambda: client.traduire("x" * 4001),
            lambda: client.analyser_phrase("x" * 4001),
            lambda: client.definir_mot("x" * 301),
            lambda: client.verifier_orthographe("x" * 4001),
            lambda: client.chercher_connaissance("x" * 501),
            lambda: client.prononcer("x" * 1501),
            lambda: client.traduire("ok", limit=0),
            lambda: client.traduire("ok", limit=21),
            lambda: client.traduire("ok", limit="5"),
            lambda: client.definir_mot("jam", limit=21),
            lambda: client.chercher_connaissance("fouta", maxResults=0),
            lambda: client.chercher_connaissance("fouta", maxContextChars=79),
            lambda: client.chercher_connaissance("fouta", maxContextChars=12001),
            lambda: client.chercher_connaissance("fouta", minScore=101),
            lambda: client.chercher_connaissance("fouta", minScore="0.2"),
            lambda: client.prononcer("jam", limit=0),
            lambda: client.traduire("ok", targetLanguage="anglais"),
            lambda: client.analyser_phrase("ok", expectedLanguage="wolof"),
            lambda: client.verifier_orthographe("ok", expectedLanguage=None),
            lambda: client.prononcer("jam", voiceName="Siri"),
            lambda: client.prononcer("jam", style="rapide"),
        ]
        for appel in cas:
            with self.subTest():
                resultat = appel()
                self.assertFalse(resultat["ok"])
                self.assertEqual(resultat["erreur"]["code"], "ENTREE")
        self.assertEqual(self.appels, [])

    def test_bornes_acceptees(self):
        self._repondre(
            *[FausseReponse(donnees=_succes("x", {"found": True})) for _ in range(3)]
        )
        self.assertTrue(client.traduire("x" * 4000, limit=20)["ok"])
        self.assertTrue(
            client.chercher_connaissance(
                "fouta", maxResults=20, maxContextChars=12000, minScore=0
            )["ok"]
        )
        self.assertTrue(client.prononcer("x" * 1500, limit=20)["ok"])

    def test_entrees_vides_refusees(self):
        for appel in (
            lambda: client.traduire("   "),
            lambda: client.analyser_phrase(None),
            lambda: client.definir_mot(""),
            lambda: client.verifier_orthographe(""),
            lambda: client.chercher_connaissance(""),
            lambda: client.prononcer(""),
        ):
            with self.subTest():
                self.assertEqual(appel()["erreur"]["code"], "ENTREE")
        self.assertEqual(self.appels, [])

    # --- Lecture des champs de data -----------------------------------

    def test_champs_data_lus(self):
        self._repondre(FausseReponse(donnees=_succes("translate", DATA_TRADUCTION)))
        resultat = client.traduire("Bonjour")
        self.assertTrue(resultat["ok"])
        self.assertTrue(resultat["trouve"])
        self.assertEqual(resultat["donnees"]["translation"], "Jam waɗi")
        self.assertEqual(resultat["donnees"]["status"], "validated")
        self.assertEqual(resultat["champs_manquants"], [])
        self.assertEqual(resultat["meta"]["enginesUsed"], ["lexique"])
        self.assertIsNone(resultat["message"])

    def test_champs_manquants_signales(self):
        self._repondre(
            FausseReponse(
                donnees=_succes(
                    "search_knowledge",
                    {"results": [{"mot": "jam"}], "statusMode": "validated"},
                )
            )
        )
        resultat = client.chercher_connaissance("jam")
        self.assertEqual(
            resultat["champs_manquants"],
            ["filteredOutNonFoutaToroCount", "context"],
        )

    def test_found_false_signale_rien_trouve(self):
        self._repondre(
            FausseReponse(
                donnees=_succes(
                    "define_word",
                    {
                        "word": "xyz",
                        "found": False,
                        "status": "not_found",
                        "primaryDefinition": None,
                        "entries": [],
                        "pronunciationHints": [],
                    },
                )
            )
        )
        resultat = client.definir_mot("xyz")
        self.assertTrue(resultat["ok"])
        self.assertFalse(resultat["trouve"])
        self.assertIn("Aucune donnee Pulaar du Fouta-Toro", resultat["message"])

    def test_recherche_vide_signale_rien_trouve(self):
        self._repondre(
            FausseReponse(
                donnees=_succes(
                    "search_knowledge",
                    {
                        "statusMode": "validated",
                        "results": [],
                        "filteredOutNonFoutaToroCount": 3,
                        "context": "",
                    },
                )
            )
        )
        resultat = client.chercher_connaissance("mot-absent")
        self.assertTrue(resultat["ok"])
        self.assertFalse(resultat["trouve"])

    def test_data_absent_ne_leve_pas(self):
        self._repondre(
            FausseReponse(donnees={"ok": True, "apiVersion": "v1"})
        )
        resultat = client.capacites()
        self.assertTrue(resultat["ok"])
        self.assertFalse(resultat["trouve"])
        self.assertEqual(resultat["donnees"], {})

    # --- Erreurs HTTP --------------------------------------------------

    def test_401_refuse_sans_fuite_du_jeton(self):
        self._repondre(
            FausseReponse(
                statut=401,
                donnees={
                    "ok": False,
                    "apiVersion": "v1",
                    "error": {
                        "code": "UNAUTHORIZED",
                        "message": f"Jeton {JETON} invalide.",
                    },
                },
            )
        )
        resultat = client.traduire("Jam waɗi")
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["erreur"]["code"], "AUTH")
        self.assertEqual(resultat["statut"], 401)
        self.assertNotIn(JETON, json.dumps(resultat, ensure_ascii=False))

    def test_403_refuse(self):
        self._repondre(FausseReponse(statut=403))
        self.assertEqual(client.prononcer("jam")["erreur"]["code"], "AUTH")

    def test_429_sans_reprise(self):
        self._repondre(FausseReponse(statut=429, entetes={"retry-after": "60"}))
        resultat = client.traduire("Jam waɗi")
        self.assertEqual(resultat["erreur"]["code"], "LIMITE")
        self.assertEqual(len(self.appels), 1)
        self.sommeil.assert_not_called()

    def test_429_avec_reprise_courte(self):
        self._repondre(
            FausseReponse(statut=429, entetes={"Retry-After": "0"}),
            FausseReponse(donnees=_succes("translate", DATA_TRADUCTION)),
        )
        self.assertTrue(client.traduire("Bonjour")["ok"])
        self.assertEqual(len(self.appels), 2)
        self.sommeil.assert_called_once_with(0.0)

    def test_503_indisponible(self):
        self._repondre(FausseReponse(statut=503))
        resultat = client.capacites()
        self.assertEqual(resultat["erreur"]["code"], "INDISPONIBLE")
        self.assertIn("503", resultat["erreur"]["message"])

    def test_500_indisponible(self):
        self._repondre(FausseReponse(statut=500))
        self.assertEqual(client.traduire("Jam")["erreur"]["code"], "INDISPONIBLE")

    def test_400_refus_sans_enveloppe(self):
        self._repondre(FausseReponse(statut=400))
        resultat = client.analyser_phrase("Jam")
        self.assertEqual(resultat["erreur"]["code"], "REFUS")
        self.assertEqual(resultat["statut"], 400)

    def test_400_invalid_params_repris(self):
        self._repondre(
            FausseReponse(
                statut=400,
                donnees={
                    "ok": False,
                    "apiVersion": "v1",
                    "error": {
                        "code": "INVALID_PARAMS",
                        "message": "parametre interdit : source",
                    },
                },
            )
        )
        resultat = client.traduire("Bonjour")
        self.assertFalse(resultat["ok"])
        self.assertEqual(resultat["erreur"]["code"], "INVALID_PARAMS")
        self.assertIn("parametre interdit", resultat["erreur"]["message"])
        self.assertEqual(resultat["statut"], 400)

    def test_delai_depasse(self):
        self._repondre(FauxExceptions.Timeout("trop lent"))
        resultat = client.traduire("Jam")
        self.assertEqual(resultat["erreur"]["code"], "DELAI")
        self.assertEqual(
            self.appels[0]["timeout"],
            (client.DELAI_CONNEXION, client.DELAI_LECTURE),
        )

    def test_reseau_coupe(self):
        self._repondre(FauxExceptions.ConnectionError("reseau coupe"))
        self.assertEqual(client.traduire("Jam")["erreur"]["code"], "RESEAU")

    def test_requests_absent_ne_leve_pas(self):
        with mock.patch.dict(sys.modules, {"requests": None}):
            resultat = client.capacites()
        self.assertEqual(resultat["erreur"]["code"], "RESEAU")
        self.assertIn("pip install requests", resultat["erreur"]["message"])

    def test_exception_inattendue_ne_leve_pas(self):
        self._repondre(RuntimeError("boum"))
        self.assertEqual(client.capacites()["erreur"]["code"], "RESEAU")

    def test_json_invalide(self):
        self._repondre(
            FausseReponse(json_leve=json.JSONDecodeError("x", "y", 0))
        )
        resultat = client.traduire("Jam")
        self.assertEqual(resultat["erreur"]["code"], "REPONSE")

    def test_reponse_non_objet(self):
        self._repondre(FausseReponse(donnees=["pas", "un", "objet"]))
        self.assertEqual(client.traduire("Jam")["erreur"]["code"], "REPONSE")

    def test_erreur_api_dans_un_200(self):
        self._repondre(
            FausseReponse(
                statut=200,
                donnees={
                    "ok": False,
                    "apiVersion": "v1",
                    "error": {"code": "OPERATION_INCONNUE", "message": "inconnue"},
                },
            )
        )
        resultat = client.traduire("Jam")
        self.assertEqual(resultat["erreur"]["code"], "ERREUR_API")
        self.assertIn("OPERATION_INCONNUE", resultat["erreur"]["message"])

    # --- Hygiene du module -------------------------------------------

    def test_aucun_secret_dans_le_module(self):
        with open(client.__file__, encoding="utf-8") as fichier:
            source = fichier.read()
        self.assertIn("DANDE_LENOL_API_TOKEN", source)
        self.assertNotIn("ADMIN_TOKEN", source)
        self.assertNotIn("import logging", source)
        self.assertNotIn("print(jeton", source)
        self.assertNotIn("print(token", source)

    def test_masquer_retire_le_jeton(self):
        texte = client._masquer(f"Bearer {JETON}", JETON)
        self.assertNotIn(JETON, texte)
        self.assertIn("[jeton masque]", texte)


if __name__ == "__main__":
    unittest.main(verbosity=2)
