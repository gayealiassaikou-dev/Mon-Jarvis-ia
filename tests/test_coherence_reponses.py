"""Coherence des reponses de Sam Sarr.

Regle de base : le cerveau local ne repond que s'il est sur du sujet.
Sinon il renvoie ``None`` et la question part a l'IA. Aucune reponse ne
doit sortir avec « D'apres mes documents locaux » sur un sujet qui n'a
rien a voir avec Sam Sarr.
"""
import unicodedata

import pytest

from core.brain_manager import BrainManager
from core.local_brain import LocalBrain, reponse_pertinente


def sans_accents(texte):
    texte = unicodedata.normalize("NFKD", str(texte).casefold())
    return "".join(c for c in texte if not unicodedata.combining(c))


def cerveau():
    return LocalBrain(BrainManager())


# Questions hors du domaine de Sam Sarr : elles doivent partir a l'IA.
# Simples, complexes, hors outils, pulaar, pieges de mots-cles.
QUESTIONS_HORS_SUJET = [
    # Simples questions generales
    "Quelle est la capitale du Senegal ?",
    "Quel est le prix d'un billet Dakar-Paris ?",
    "Combien de temps pour cuire du riz ?",
    "Quand est la prochaine eclipse ?",
    "Combien d'Etats compte l'Afrique ?",
    "Qui est le president du Senegal ?",
    "Combien mesure la tour Eiffel ?",
    "Raconte-moi une blague",
    "C'est quoi le machine learning ?",
    "Peux-tu me traduire bonjour en anglais ?",
    # Questions complexes ou ouvertes
    "Quel est le meilleur langage pour un projet web ?",
    "J'ai un projet de restaurant, comment le lancer ?",
    "Explique-moi la photosynthese",
    "Comment reparer un velo ?",
    "Quels sont les avantages du teletravail ?",
    "Que penses-tu de la politique energetique ?",
    "Quels sont les symptomes de la grippe ?",
    "Donne-moi la recette du thieboudienne",
    "Quelle est la meilleure ecole d'ingenieurs au Senegal ?",
    "Quel temps fera-t-il demain a Dakar ?",
    # Pieges : mots-cles qui declenchaient les fiches locales
    "Combien d'agents pathogenes dans une goutte d'eau ?",
    "Quel est le role de la memoire en psychologie ?",
    "Quel est le role du foie ?",
    "Ou se trouve la securite sociale a Dakar ?",
    "Quels sont les outils de jardinage les plus utiles ?",
    "Parle-moi de l'architecture de la cathedrale de Dakar",
    "Qu'est-ce que je dois faire pour apprendre le piano ?",
    "Donne-moi une idee de business",
    "Quelle heure est-il a Tokyo ?",
    "Quel est ton film prefere ?",
    # Autres tournures
    "Qui a gagne la coupe du monde 2022 ?",
    "Bonjour Sam, comment vas-tu ?",
    # Pulaar : hors perimetre du cerveau local
    "Moy welaani no mi woni ?",
    "Ko honɗum woni ndiyam ?",
    "Ndiyam ɗam ɓuri yiɗeede ko honnde ?",
    "Hol ko woni e nder suudu nduu ?",
]


@pytest.mark.parametrize("question", QUESTIONS_HORS_SUJET)
def test_question_hors_sujet_part_a_ia(question):
    reponse = cerveau().repondre(question)
    assert reponse is None, f"reponse locale hors sujet : {reponse!r}"


# Questions qui doivent encore recevoir une reponse locale pertinente.
QUESTIONS_LOCALES = [
    ("combien font 25 + 17 ?", "42"),
    ("quelle heure est-il ?", "il est "),
    ("quel jour sommes-nous ?", "nous sommes le "),
    ("Qui es-tu ?", "identite"),
    ("Quelle est ta mission ?", "mission"),
    ("Quelle est ta personnalite ?", "personnalite"),
    ("Quelles sont les regles de securite ?", "securite"),
    ("liste tous les agents", "agents"),
]


@pytest.mark.parametrize("question,attendu", QUESTIONS_LOCALES)
def test_reponse_locale_reste_pertinente(question, attendu):
    reponse = cerveau().repondre(question)
    assert isinstance(reponse, str) and reponse.strip()
    assert attendu in sans_accents(reponse)


def test_aucune_reponse_locale_ne_parle_de_documents_sur_un_autre_sujet():
    """Une reponse tiree des documents doit rester dans le sujet."""
    for question in QUESTIONS_HORS_SUJET + [q for q, _ in QUESTIONS_LOCALES]:
        reponse = cerveau().repondre(question)
        if reponse is None or "docs" not in sans_accents(reponse):
            continue
        assert reponse_pertinente(question, reponse), (
            f"reponse locale hors sujet pour {question!r} : {reponse[:120]!r}"
        )


def test_garde_fou_rejette_une_reponse_hors_sujet():
    assert not reponse_pertinente(
        "Quel est le meilleur langage pour un projet web ?",
        "D'apres mes documents locaux : les regles de securite de Jarvis.",
    )


def test_garde_fou_accepte_une_reponse_pertinente():
    assert reponse_pertinente(
        "Quelles sont tes regles de securite ?",
        "D'apres la fiche locale de securite : voici les regles.",
    )


def test_garde_fou_ne_juge_pas_une_demande_tres_courte():
    assert reponse_pertinente("oui", "Tres bien, je note.")


def test_garde_fou_rejette_une_reponse_vide():
    assert not reponse_pertinente("Quelles sont tes regles ?", "")
    assert not reponse_pertinente("Quelles sont tes regles ?", None)
