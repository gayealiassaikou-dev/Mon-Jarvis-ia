"""Affichage des actions deterministes en mode texte.

Le REPL (``core.startup``) appelle ``traiter_commande`` avec
``retourner_reponse=True`` et n'imprime pas la valeur retournee. Les branches
deterministes doivent donc imprimer leur message elles-memes, sinon la reponse
(par exemple la batterie) existe mais reste invisible.
"""
import pytest

from core import deterministic_actions
from core.jarvis import Jarvis


@pytest.fixture
def jarvis():
    return Jarvis()


def test_reponse_batterie_affichee_en_mode_texte(monkeypatch, capsys, jarvis):
    monkeypatch.setattr(
        deterministic_actions,
        "tenter",
        lambda *a, **k: {
            "ok": True,
            "outil": "lire_batterie",
            "message": "Batterie : 80 %",
        },
    )

    reponse = jarvis.traiter_commande(
        "quel est le niveau de la batterie", retourner_reponse=True
    )

    assert reponse == "Batterie : 80 %"
    assert "Batterie : 80 %" in capsys.readouterr().out


def test_refus_deterministe_affiche(monkeypatch, capsys, jarvis):
    monkeypatch.setattr(
        deterministic_actions,
        "tenter",
        lambda *a, **k: {"refuse": True, "message": "Action refusee."},
    )

    reponse = jarvis.traiter_commande("allume la torche", retourner_reponse=True)

    assert reponse == "Action refusee."
    assert "Action refusee." in capsys.readouterr().out