"""Integration memoire au demarrage : garde-fou hors ligne.

Aucun reseau : Supabase et le routeur sont remplaces par des doubles qui
echouent si on les appelle.
"""

import pytest

from core import integration_memoire


class FauxRouteur:
    fournisseurs = ["gemini"]
    indisponibles = {}

    def disponible(self, nom):
        return True


class FauxJarvis:
    def __init__(self):
        # ``_trouver_routeur`` cherche un attribut ``router`` : ce double
        # evite tout appel reseau au chargement de l'etat Supabase.
        self.router = FauxRouteur()


class Interdit(Exception):
    """Leve si un appel reseau est tente."""


@pytest.fixture
def aucun_reseau(monkeypatch):
    def interdit(*args, **kwargs):
        raise Interdit("appel reseau interdit dans ce test")

    monkeypatch.setattr(integration_memoire, "recuperer_etat_rapide", interdit)
    monkeypatch.setattr(
        integration_memoire, "reprendre_si_ia_revenue", interdit
    )
    monkeypatch.setattr(integration_memoire, "restaurer_blocages", interdit)


@pytest.mark.parametrize("valeur", ["1", "true", "oui", "YES", "on"])
def test_hors_ligne_ne_touche_pas_au_reseau(
    monkeypatch, aucun_reseau, capsys, valeur
):
    monkeypatch.setenv("JARVIS_HORS_LIGNE", valeur)

    resultat = integration_memoire.demarrer_memoire(FauxJarvis())

    sortie = capsys.readouterr().out
    assert resultat == {"hors_ligne": True, "en_attente": 0}
    assert "hors ligne" in sortie


def test_hors_ligne_compte_les_points_locaux(
    monkeypatch, aucun_reseau, capsys
):
    monkeypatch.setenv("JARVIS_HORS_LIGNE", "1")
    monkeypatch.setattr(
        integration_memoire, "_lire_attente",
        lambda: [{"projet": "a"}, {"projet": "b"}],
    )

    resultat = integration_memoire.demarrer_memoire(FauxJarvis())

    assert resultat["en_attente"] == 2
    assert "2 point(s)" in capsys.readouterr().out


def test_sans_variable_le_mode_normal_reste_utilise(monkeypatch, capsys):
    monkeypatch.delenv("JARVIS_HORS_LIGNE", raising=False)
    monkeypatch.setattr(
        integration_memoire, "restaurer_blocages", lambda routeur: []
    )
    monkeypatch.setattr(
        integration_memoire, "reprendre_si_ia_revenue", lambda routeur: []
    )
    monkeypatch.setattr(
        integration_memoire, "recuperer_etat_rapide",
        lambda: {"hors_ligne": True, "en_attente": 1, "projets": []},
    )

    integration_memoire.demarrer_memoire(FauxJarvis())
    capsys.readouterr()


def test_erreur_reseau_du_chargement_ne_bloque_pas(
    monkeypatch, capsys, aucun_reseau
):
    monkeypatch.delenv("JARVIS_HORS_LIGNE", raising=False)
    capsys.readouterr()

    def echoue(*args, **kwargs):
        raise OSError("reseau indisponible")

    monkeypatch.setattr(integration_memoire, "restaurer_blocages", echoue)

    integration_memoire.demarrer_memoire(FauxJarvis())

    assert "indisponible" in capsys.readouterr().out


def test_mode_hors_ligne_ne_prend_pas_une_valeur_vide(monkeypatch):
    monkeypatch.setenv("JARVIS_HORS_LIGNE", " ")

    assert integration_memoire.mode_hors_ligne() is False
