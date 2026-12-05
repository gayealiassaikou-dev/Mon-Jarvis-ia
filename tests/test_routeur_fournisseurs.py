"""Tests hors ligne du routage des fournisseurs IA.

Aucun appel reseau payant : les appels sont simules. Les cles utilisees
sont des valeurs factices qui ne doivent jamais apparaitre dans les
messages d'erreur ou dans un diagnostic.
"""
import json
import os
from unittest import mock

import pytest

import core.ai_engine as moteur
import core.ai_providers as providers
from core.ai_router import (
    CATEGORIES_FOURNISSEUR,
    CleFournisseurAbsente,
    classifier_erreur,
    masquer_secrets,
)

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class FausseReponse:
    """Reponse HTTP minimale compatible avec ai_providers."""

    def __init__(self, status_code=200, data=None, text=""):
        self.status_code = status_code
        self._data = data or {}
        self.text = text
        self.headers = {}

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(
                f"HTTP {self.status_code}: {self.text}", response=self
            )

    def json(self):
        return self._data


@pytest.mark.parametrize(
    "erreur, attendu",
    [
        (CleFournisseurAbsente("groq", "GROQ_API_KEY"), "cle_absente"),
        (Exception("HTTP 401: Incorrect API key provided"), "authentification"),
        (Exception("401 Client Error: Unauthorized"), "authentification"),
        (Exception("HTTP 403: Forbidden"), "permissions"),
        (Exception("HTTP 402: credits exhausted"), "quota"),
        (Exception("HTTP 429: Too Many Requests"), "quota"),
        (Exception("HTTP 404: model not found"), "modele_indisponible"),
        (Exception("HTTP 410: model retired"), "modele_indisponible"),
        (Exception("HTTPSConnectionPool: connection timed out"), "reseau"),
        (Exception("503 Service Unavailable"), "reseau"),
        (Exception("panne inattendue"), "inconnue"),
    ],
)
def test_classification_des_erreurs(erreur, attendu):
    assert classifier_erreur(erreur) == attendu


def test_masque_les_cles_connues_et_les_urls():
    texte = (
        "Bearer sk-or-v1-ABCDEF1234567890 nvapi-ABCDEF1234567890 "
        "gsk_ABCDEF1234567890 AIzaSyABCDEFGH123456 "
        "https://exemple.invalid/?key=SECRET_EN_URL&x=1"
    )
    masque = masquer_secrets(texte)
    for secret in (
        "sk-or-v1-ABCDEF1234567890",
        "nvapi-ABCDEF1234567890",
        "gsk_ABCDEF1234567890",
        "AIzaSyABCDEFGH123456",
        "SECRET_EN_URL",
    ):
        assert secret not in masque
    assert masque.startswith("Bearer ***")


@pytest.mark.parametrize(
    "methode, attributs, variables",
    [
        ("_demander_groq", ("api_key", "api_key_1"),
         ("GROQ_API_KEY", "GROQ_API_KEY_1")),
        ("_demander_openrouter", ("openrouter_key",),
         ("OPENROUTER_API_KEY",)),
        ("_demander_mistral", ("mistral_key",), ("MISTRAL_API_KEY",)),
        ("_demander_nvidia", ("nvidia_key",), ("NVIDIA_API_KEY",)),
        ("_demander_gemini", ("gemini_key",), ("GEMINI_API_KEY",)),
    ],
)
def test_cle_absente_est_signalee_sans_appel(
    methode, attributs, variables, monkeypatch
):
    for variable in variables:
        monkeypatch.delenv(variable, raising=False)

    moteur_ia = moteur.AIEngine()
    for attribut in attributs:
        setattr(moteur_ia, attribut, None)

    with mock.patch.object(
        providers.requests, "post", side_effect=AssertionError("appel interdit")
    ) as post:
        with pytest.raises(CleFournisseurAbsente) as exc:
            getattr(moteur_ia, methode)("bonjour")

    post.assert_not_called()
    assert "cle API absente" in str(exc.value)
    assert variables[0] in str(exc.value)


def test_cle_absente_n_empeche_pas_le_fournisseur_suivant(monkeypatch):
    moteur_ia = moteur.AIEngine()
    moteur_ia.router.indisponibles.clear()
    appels = []

    def fabrique(nom, resultat):
        def faux(message, contexte="", historique=None, on_chunk=None, **kwargs):
            appels.append(nom)
            if isinstance(resultat, Exception):
                raise resultat
            return resultat

        return faux

    reponses = {
        "gemini": CleFournisseurAbsente("gemini", "GEMINI_API_KEY"),
        "groq": "reponse du fournisseur sain",
        "mistral": CleFournisseurAbsente("mistral", "MISTRAL_API_KEY"),
        "openrouter": CleFournisseurAbsente(
            "openrouter", "OPENROUTER_API_KEY"
        ),
        "nvidia": Exception("HTTP 410: model retired"),
    }
    for nom, resultat in reponses.items():
        monkeypatch.setattr(
            moteur_ia, "_demander_" + nom, fabrique(nom, resultat)
        )

    assert moteur_ia.router.demander("bonjour") == "reponse du fournisseur sain"
    assert appels == ["gemini", "groq"]


class MoteurSimule:
    """Moteur minimal dont chaque fournisseur echoue d'une facon differente."""

    action_engagee = False
    derniers_resultats_outils = []

    def __init__(self):
        self.providers = {
            "gemini": {"priorite": 1},
            "groq": {"priorite": 2},
            "mistral": {"priorite": 3},
            "openrouter": {"priorite": 4},
            "nvidia": {"priorite": 5},
        }

    def _demander_gemini(self, *args, **kwargs):
        raise Exception(
            "HTTP 401: Incorrect API key provided: sk-or-v1-SECRET123456789"
        )

    def _demander_groq(self, *args, **kwargs):
        raise Exception("HTTP 403: Forbidden")

    def _demander_mistral(self, *args, **kwargs):
        raise Exception("HTTP 429: Too Many Requests")

    def _demander_openrouter(self, *args, **kwargs):
        raise Exception("Connection aborted")

    def _demander_nvidia(self, *args, **kwargs):
        raise Exception("HTTP 410: model retired")


def test_message_final_distingue_les_categories_et_masque_les_cles():
    from core.ai_router import AIRouter

    routeur = AIRouter(MoteurSimule())
    routeur.indisponibles.clear()
    message = routeur.demander("bonjour")

    assert message.startswith("Toutes les IA sont indisponibles")
    for categorie in (
        "authentification",
        "permissions",
        "quota",
        "reseau",
        "modele_indisponible",
    ):
        assert CATEGORIES_FOURNISSEUR[categorie] in message
    assert "SECRET123456789" not in message


def test_modele_nvidia_configure_est_un_modele_actuel():
    with open(
        os.path.join(RACINE, "config", "ai_providers.json"), encoding="utf-8"
    ) as fichier:
        config = json.load(fichier)

    nvidia = next(
        p for p in config["providers"] if p["nom"] == "nvidia"
    )
    # Modele retire : HTTP 410 constate le 03/10/2026.
    assert nvidia["model"] != "nvidia/nemotron-3-super-120b-a12b"
    assert nvidia["model"] == "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert nvidia.get("modele_verifie_le")
    assert nvidia["api_key_env"] == "NVIDIA_API_KEY"


def test_diagnostic_fournisseurs_ne_divulgue_aucune_cle(monkeypatch):
    secret = "valeur-secrete-de-test-123456"
    monkeypatch.setenv("GROQ_API_KEY", secret)

    moteur_ia = moteur.AIEngine()
    diagnostic = moteur_ia.diagnostic_fournisseurs()

    assert secret not in json.dumps(diagnostic)
    groq = next(e for e in diagnostic if e["nom"] == "groq")
    assert groq["cle_presente"] is True
    assert groq["variable_cle"] == "GROQ_API_KEY"
    assert set(groq) == {
        "nom",
        "type",
        "modele",
        "variable_cle",
        "cle_presente",
        "url_presente",
        "modele_present",
    }


def test_erreur_http_ne_divulgue_pas_la_cle(monkeypatch):
    secret = "sk-or-v1-SECRET1234567890"
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY_1", raising=False)

    moteur_ia = moteur.AIEngine()
    moteur_ia.api_key = secret
    moteur_ia.api_key_1 = None

    reponse = FausseReponse(
        status_code=401,
        data={"error": {"message": f"Incorrect API key provided: {secret}"}},
        text=f"Incorrect API key provided: {secret}",
    )
    with mock.patch.object(
        providers.requests, "post", return_value=reponse
    ):
        with pytest.raises(Exception) as exc:
            moteur_ia._demander_groq("bonjour")

    assert secret not in str(exc.value)
