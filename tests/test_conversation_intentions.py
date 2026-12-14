"""Non-regressions pour le routage conversationnel de Sam Sarr."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import reasoning
from core.jarvis import Jarvis


def test_conversation_et_questions_ne_sont_pas_des_missions():
    phrases = (
        "Bonjour", "Merci", "Tu as fait quoi ?", "Explique-moi.",
        "Pourquoi ?", "Non, je n'ai pas demandé tout ça.",
        "Lis ton résultat.", "Lis ça à voix haute.", "Arrête la voix.",
        "Continue la lecture.",
    )
    for phrase in phrases:
        analyse = reasoning.analyser(phrase)
        decision_llm_erronee = {
            "complexite": "complexe",
            "raisonnement": {"objectifs": ["objectif inventé", "autre objectif"]},
        }
        assert not Jarvis._demande_reellement_complexe(
            phrase, decision_llm_erronee, analyse
        ), phrase


def test_demande_multi_action_explicite_peut_etre_planifiee():
    texte = "Crée le fichier alpha.py puis modifie le fichier beta.py"
    analyse = reasoning.analyser(texte)
    decision = {
        "complexite": "complexe",
        "raisonnement": {"objectifs": analyse["objectifs"]},
    }
    assert analyse["type"] == "action"
    assert len(analyse["objectifs"]) >= 2
    assert Jarvis._demande_reellement_complexe(texte, decision, analyse)


def test_une_question_ne_devient_pas_une_action_sur_historique():
    historique = [
        {"question": "Crée un fichier de rapport", "reponse": "Le fichier a été créé."}
    ]
    for phrase in ("Tu as fait quoi ?", "Pourquoi ?", "Explique-moi."):
        analyse = reasoning.analyser(phrase, historique)
        assert analyse["type"] in ("question", "information", "conversation")
        assert not analyse["validation_requise"]
