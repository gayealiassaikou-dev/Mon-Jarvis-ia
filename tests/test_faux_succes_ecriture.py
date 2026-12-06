"""Tests du faux succes d'ecriture et du routage des ecritures de test.

Un succes d'ecriture doit etre prouve par une relecture, jamais deduit de
l'appel a l'outil. Une sous-tache qui ecrit un fichier ne doit jamais etre
confiee a ``08_testeur_ia`` (qui n'a pas ``ecrire_fichier``).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.agent_permissions import obtenir_outils_autorises
from core.deterministic_actions import tenter
from core.mission_planner import _normaliser_plan
from core import mission_planner


def test_ecriture_sous_espace_travail_cree_parent_et_fichier():
    """Le dossier parent manquant sous espace_travail/ est cree, puis relu."""
    chemin = "espace_travail/mini_projet/moyenne.py"
    contenu = "print('moyenne')"

    r = tenter(
        f"Ecris le fichier {chemin} contenant {contenu}",
        agent="01_developpeur",
        outils_autorises=["ecrire_fichier"],
    )

    assert r and r["ok"], f"Resultat: {r!r}"
    assert os.path.isfile(chemin), f"Fichier absent: {chemin}"
    with open(chemin, "r", encoding="utf-8") as fichier:
        assert fichier.read() == contenu
    assert "relu" in r["message"]


def test_ecriture_dossier_parent_absent_hors_espace_travail_refusee():
    """Hors espace_travail/, un parent manquant n'est jamais cree."""
    chemin = "hors_espace/dossier/fichier.txt"

    r = tenter(
        f"Ecris le fichier {chemin} contenant du texte",
        agent="01_developpeur",
        outils_autorises=["ecrire_fichier"],
    )

    assert r and r["ok"] is False, f"Faux succes: {r!r}"
    # Refus attendu : parent absent hors espace_travail/ (whitelist).
    assert (
        "dossier parent" in r["message"].lower()
        or "espace_travail" in r["message"].lower()
    ), r["message"]
    assert not os.path.exists(chemin)
    assert not os.path.isdir("hors_espace")


def test_ecriture_fichier_protege_refusee():
    """Les protections C3 restent actives : memory/ reste interdit."""
    chemin = "memory/faux_succes.txt"

    r = tenter(
        f"Ecris le fichier {chemin} contenant interdit",
        agent="01_developpeur",
        outils_autorises=["ecrire_fichier"],
    )

    assert r and r["ok"] is False, f"Faux succes: {r!r}"
    assert "erreur" in r, f"Erreur absente: {r!r}"
    assert not os.path.exists(chemin)


def test_ecriture_sans_autorisation_refusee():
    """Deny-by-default : sans ecrire_fichier autorise, rien n'est ecrit."""
    chemin = "espace_travail/_refus.txt"

    r = tenter(
        f"Ecris le fichier {chemin} contenant refuse",
        agent="08_testeur_ia",
        outils_autorises=obtenir_outils_autorises("08_testeur_ia"),
    )

    assert r and r.get("refuse") is True, f"Execution inattendue: {r!r}"
    assert r["ok"] is False
    assert not os.path.exists(chemin)


def test_planificateur_ecriture_de_test_redirigee_vers_developpeur():
    """« ecrire un test » n'est jamais confiee au testeur sans ecriture."""
    plan = [{
        "agent": "08_testeur_ia",
        "objectif": "ecrire un test pour la fonction moyenne",
        "dependances": [],
    }]

    valides = _normaliser_plan(plan, "ecrire un test pour la moyenne")

    assert len(valides) == 1
    assert valides[0]["agent"] == "01_developpeur"
    assert "ecrire_fichier" in obtenir_outils_autorises(valides[0]["agent"])


def test_planificateur_execution_de_tests_reste_au_testeur():
    """Lancer des tests existants reste bien une tache du testeur."""
    plan = [{
        "agent": "08_testeur_ia",
        "objectif": "lancer les tests existants",
        "dependances": [],
    }]

    valides = _normaliser_plan(plan, "lance les tests")

    assert len(valides) == 1
    assert valides[0]["agent"] == "08_testeur_ia"


def test_permissions_du_testeur_non_elargies():
    """La correction ne doit pas donner ecrire_fichier au testeur."""
    outils_testeur = obtenir_outils_autorises("08_testeur_ia")

    assert "ecrire_fichier" not in outils_testeur
    assert "ecrire_fichier" in obtenir_outils_autorises("01_developpeur")


def test_redirection_ignoree_quand_l_agent_sait_ecrire():
    """Un agent qui a deja ecrire_fichier n'est jamais reattribue."""
    plan = [{
        "agent": "01_developpeur",
        "objectif": "ecrire un test",
        "dependances": [],
    }]

    valides = _normaliser_plan(plan, "ecrire un test")

    assert len(valides) == 1
    assert valides[0]["agent"] == "01_developpeur"


def test_redirection_conservee_sur_le_plan_local(monkeypatch):
    """Le plan local de secours applique la meme redirection."""
    monkeypatch.setattr(
        mission_planner.reasoning, "analyser",
        lambda objectif: {"objectifs": ["ecrire un test de regression"]},
    )

    valides = mission_planner._plan_local(
        {"nom": "test", "objectif": "ecrire un test de regression"},
        {"objectifs": ["ecrire un test de regression"]},
    )

    assert valides
    assert all(item["agent"] != "08_testeur_ia" for item in valides)


def test_ecriture_verifiee_meme_si_outil_ment(monkeypatch):
    """Un outil qui pretend avoir ecrit sans creer le fichier -> ok False."""
    from core import tools
    monkeypatch.setattr(
        tools, "ecrire_fichier",
        lambda chemin, contenu: f"Fichier {chemin} écrit et vérifié avec succès.",
    )
    monkeypatch.setattr(
        tools, "lire_fichier",
        lambda chemin: f"Erreur : le fichier {chemin} n'existe pas.",
    )
    monkeypatch.setattr(
        tools, "creer_parent_manquant_pour_ecriture", lambda chemin: True
    )

    r = tenter(
        "Ecris le fichier espace_travail/_menteur.txt contenant fantome",
        agent="01_developpeur",
        outils_autorises=["ecrire_fichier"],
    )

    assert r and r["ok"] is False, f"Faux succes: {r!r}"
    assert "n'existe pas" in r["erreur"], r["erreur"]


def test_ecriture_verifiee_meme_si_contenu_different(monkeypatch):
    """Une relecture differente du contenu ecrit -> ok False."""
    from core import tools
    monkeypatch.setattr(
        tools, "ecrire_fichier",
        lambda chemin, contenu: f"Fichier {chemin} écrit et vérifié avec succès.",
    )
    monkeypatch.setattr(tools, "lire_fichier", lambda chemin: "autre chose")
    monkeypatch.setattr(
        tools, "creer_parent_manquant_pour_ecriture", lambda chemin: True
    )

    r = tenter(
        "Ecris le fichier espace_travail/_different.txt contenant attendu",
        agent="01_developpeur",
        outils_autorises=["ecrire_fichier"],
    )

    assert r and r["ok"] is False, f"Faux succes: {r!r}"
    assert "relecture differente" in r["erreur"], r["erreur"]
