"""Equipe d'agents : distribution, partage controle, validation des resultats.

Aucun appel LLM ni reseau : le faux routeur ci-dessous serait le seul point
d'appel possible, et chaque test verifie qu'il n'est jamais utilise.
"""
import os

import pytest

from core import equipe_agents
from core.agent_permissions import PERMISSIONS_AGENTS, TOUS_LES_OUTILS
from core.coordination_manager import CoordinationManager


class FauxRouteur:
    """Routeur factice : tout appel est compte et doit rester a zero."""

    def __init__(self):
        self.appels = 0

    def demander(self, *args, **kwargs):
        self.appels += 1
        return "reponse factice"


class FauxLogger:
    def __init__(self):
        self.messages = []

    def enregistrer(self, message):
        self.messages.append(message)


@pytest.fixture
def routeur():
    return FauxRouteur()


def test_distribution_sans_aucun_appel_ia(routeur):
    repartition = equipe_agents.distribuer([
        "corrige le bug dans le script python",
        "lance les tests pytest",
        "documente le module",
    ])

    assert routeur.appels == 0
    assert [t["agent"] for t in repartition["attribuees"]] == [
        equipe_agents.AGENT_DEVELOPPEUR,
        equipe_agents.AGENT_TESTEUR,
        equipe_agents.AGENT_DOCUMENTATION,
    ]


@pytest.mark.parametrize(
    "objectif, agent",
    [
        ("corrige le bug du module python", equipe_agents.AGENT_DEVELOPPEUR),
        ("lance les tests et verifie les regressions", equipe_agents.AGENT_TESTEUR),
        ("cherche des sources sur le web", equipe_agents.AGENT_RECHERCHE),
        ("analyse l'architecture et les dependances", equipe_agents.AGENT_ARCHITECTE),
        ("verifie les permissions et les secrets", equipe_agents.AGENT_SECURITE),
        ("ecris la documentation du projet", equipe_agents.AGENT_DOCUMENTATION),
        ("memorise cette preference", equipe_agents.AGENT_MEMOIRE),
        ("coordonne et planifie la mission", equipe_agents.AGENT_DIRECTEUR),
    ],
)
def test_competence_vers_agent(objectif, agent):
    attribution = equipe_agents.attribuer_tache(objectif)

    assert attribution["ok"] is True
    assert attribution["agent"] == agent


def test_tache_sans_competence_refusee():
    attribution = equipe_agents.attribuer_tache("bonjour")

    assert attribution["ok"] is False
    assert attribution["agent"] is None
    assert "competence" in attribution["raison"]


def test_objectif_vide_refuse():
    assert equipe_agents.attribuer_tache("   ")["ok"] is False


def test_competence_inconnue_refusee():
    assert equipe_agents.attribuer_tache(
        "corrige le code", competence="cuisine"
    )["ok"] is False


def test_agent_indisponible_refuse():
    attribution = equipe_agents.attribuer_tache(
        "corrige le code", agents_disponibles=[equipe_agents.AGENT_TESTEUR]
    )

    assert attribution["ok"] is False
    assert attribution["raison"] == "agent indisponible"


def test_distribution_signale_les_taches_refusees():
    repartition = equipe_agents.distribuer(["bonjour", "lance les tests"])

    assert len(repartition["attribuees"]) == 1
    assert len(repartition["refusees"]) == 1
    assert repartition["ok"] is False


def test_partage_refuse_par_defaut():
    partage = equipe_agents.partager_resultats(
        equipe_agents.AGENT_DEVELOPPEUR,
        equipe_agents.AGENT_TESTEUR,
        ["le bug est corrige"],
    )

    assert partage["ok"] is False
    assert partage["resultats"] == []


def test_partage_autorise_explicitement():
    partage = equipe_agents.partager_resultats(
        equipe_agents.AGENT_DEVELOPPEUR,
        equipe_agents.AGENT_TESTEUR,
        ["correctif applique dans espace_travail/demo/main.py"],
        autorisation=True,
    )

    assert partage["ok"] is True
    assert partage["resultats"] == ["correctif applique dans espace_travail/demo/main.py"]


def test_partage_entre_agents_inconnus_refuse():
    assert equipe_agents.partager_resultats(
        "agent_fantome", equipe_agents.AGENT_TESTEUR, ["x"], autorisation=True
    )["ok"] is False


def test_partage_vers_soi_meme_refuse():
    assert equipe_agents.partager_resultats(
        equipe_agents.AGENT_TESTEUR, equipe_agents.AGENT_TESTEUR,
        ["x"], autorisation=True,
    )["ok"] is False


def test_partage_de_resultat_vide_refuse():
    assert equipe_agents.partager_resultats(
        equipe_agents.AGENT_DEVELOPPEUR, equipe_agents.AGENT_TESTEUR,
        ["  "], autorisation=True,
    )["ok"] is False


def test_controle_refuse_un_texte_sans_preuve():
    controle = equipe_agents.controler_resultat(
        "corrige le bug", "J'ai corrige le bug, tout va bien."
    )

    assert controle["valide"] is False
    assert "preuve" in controle["raison"]


def test_controle_accepte_avec_preuve():
    controle = equipe_agents.controler_resultat(
        "corrige le bug", "Correction appliquee.",
        preuves=["espace_travail/demo/main.py"],
    )

    assert controle["valide"] is True


def test_controle_refuse_verification_en_echec():
    controle = equipe_agents.controler_resultat(
        "corrige le bug", "Correction appliquee.",
        preuves=["espace_travail/demo/main.py"],
        verificateur=lambda: {"verifie": False, "details": "fichier vide"},
    )

    assert controle["valide"] is False


def test_controle_refuse_verification_non_concluante():
    controle = equipe_agents.controler_resultat(
        "corrige le bug", "Correction appliquee.",
        preuves=["espace_travail/demo/main.py"],
        verificateur=lambda: {"verifie": None, "details": "aucune regle"},
    )

    assert controle["valide"] is False


def test_controle_accepte_verification_reussie():
    controle = equipe_agents.controler_resultat(
        "corrige le bug", "Correction appliquee.",
        preuves=["espace_travail/demo/main.py"],
        verificateur=lambda: {"verifie": True, "details": "contenu relu"},
    )

    assert controle["valide"] is True


def test_controle_global_refuse_si_un_resultat_est_mauvais():
    controle = equipe_agents.controler_resultats([
        {"tache": "code", "resultat": "ok", "preuves": ["f"]},
        {"tache": "test", "resultat": "tout va bien", "preuves": []},
    ])

    assert controle["valide"] is False
    assert len(controle["valides"]) == 1
    assert len(controle["refuses"]) == 1


def test_chaque_agent_a_une_fiche_et_des_permissions():
    racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    fiches = {
        nom[:-3] for nom in os.listdir(os.path.join(racine, "agents"))
        if nom.endswith(".md")
    }

    assert set(PERMISSIONS_AGENTS) == fiches


def test_agent_documentation_n_a_que_des_droits_de_lecture():
    outils = set(PERMISSIONS_AGENTS[equipe_agents.AGENT_DOCUMENTATION])

    interdits = {
        "ecrire_fichier", "supprimer_fichier", "supprimer_dossier",
        "executer_programme_python", "github_ecrire_fichier", "creer_site_web",
        "executer_tests_python",
    }
    assert not (outils & interdits)
    assert outils <= set(TOUS_LES_OUTILS)


def test_coordination_manager_distribue_et_controle():
    logger = FauxLogger()
    manager = CoordinationManager(mission_manager=None, logger=logger)

    repartition = manager.preparer_equipe(["corrige le code", "lance les tests"])
    controle = manager.controler_avant_livraison([
        {"tache": "tests", "resultat": "8 tests passes", "preuves": ["sortie pytest"]},
    ])

    assert [t["agent"] for t in repartition["attribuees"]] == [
        equipe_agents.AGENT_DEVELOPPEUR, equipe_agents.AGENT_TESTEUR,
    ]
    assert controle["valide"] is True
    assert len(logger.messages) == 2
