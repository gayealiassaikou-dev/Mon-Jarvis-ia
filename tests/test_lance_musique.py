"""Filtre media : "lance" ne doit plus voler les commandes de travail.

Aucun reseau, aucun Termux : la lecture est interceptee pour verifier
seulement la decision "est-ce une demande de musique ?" et la requete extraite.
"""

import pytest

from core.command_manager import CommandManager


@pytest.fixture
def lectures(monkeypatch):
    """Intercepte la lecture media et enregistre les requetes demandees."""
    requetes = []

    def _faux_traiter_media(self, query):
        requetes.append(query)
        return "LECTURE:" + query

    monkeypatch.setattr(CommandManager, "_traiter_media", _faux_traiter_media)
    return requetes


@pytest.mark.parametrize(
    "phrase, requete",
    [
        ("joue Maher Zain", "maher zain"),
        ("lance Barakallah sur YouTube", "barakallah"),
        ("lance la musique Maher Zain", "maher zain"),
        ("mets la chanson Barakallah", "barakallah"),
        ("ecoute la musique Ya Nabi", "ya nabi"),
        ("écoute la musique Ya Nabi", "ya nabi"),
        ("trouve le morceau Ya Nabi", "ya nabi"),
        ("mets la playlist Ramadan", "ramadan"),
        ("joue le titre Barakallah", "barakallah"),
        ("lance le clip Ya Nabi", "ya nabi"),
        ("cherche la video Ramadan", "ramadan"),
    ],
)
def test_phrases_qui_jouent(lectures, phrase, requete):
    resultat = CommandManager().traiter(phrase)
    assert resultat == "LECTURE:" + requete
    assert lectures == [requete]


@pytest.mark.parametrize(
    "phrase",
    [
        "lance les tests",
        "lance le serveur",
        "lance python main.py",
        "lance la mission",
        "mets à jour le projet",
        "met le projet a jour",
        "ecoute le rapport",
        "mets à jour le titre du document",
        "cherche le titre du fichier",
        "lance le fichier config.json puis corrige le bug et lance les tests",
    ],
)
def test_phrases_qui_ne_jouent_pas(lectures, phrase):
    resultat = CommandManager().traiter(phrase)
    # La phrase continue vers le reste de Jarvis, qui teste ce marqueur.
    assert resultat.startswith("Commande inconnue")
    assert lectures == []


@pytest.mark.parametrize(
    "phrase",
    [
        "joue Maher Zain",
        "lance Barakallah sur YouTube",
        "lance la musique Maher Zain",
        "mets la chanson Barakallah",
    ],
)
def test_predicat_media_vrai(phrase):
    assert CommandManager._est_demande_media(phrase) is True


@pytest.mark.parametrize(
    "phrase",
    [
        "lance les tests",
        "lance le serveur",
        "lance la mission",
        "mets à jour le projet",
        "ecoute le rapport",
        "mets à jour le titre du document",
        "cherche le titre du fichier",
        "lis le fichier config.json puis corrige le bug et lance les tests",
    ],
)
def test_predicat_media_faux(phrase):
    assert CommandManager._est_demande_media(phrase) is False