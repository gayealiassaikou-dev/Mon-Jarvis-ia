"""Tests cibles des correctifs de la Partie 1 (aucun appel LLM).

Chaque test correspond a un correctif :
1. whitelist d'ecriture (espace_travail/ seulement) ;
2. repli DecisionEngine en JSON {"action": "repondre_texte", ...} ;
3. panne totale des IA non parsee et sans relance d'agent ;
4. circuit breaker 5 minutes apres 2 echecs consecutifs ;
5. nvidia desactive dans la configuration ;
6. executer_tests_node avec code de sortie ;
7. perimetre d'ecriture par agent et par extension ;
8. enonce de regle contenant "supprimer" non traite comme une action.
"""

import json
import os
import time

import pytest

from core import ai_router
from core.agent_permissions import (
    EXTENSIONS_ECRITURE,
    extension_autorisee,
    verifier_ecriture_agent,
)
from core.ai_router import AIRouter
from core.decision_engine import DecisionEngine
from core.reasoning import analyser
from core.tools_fichiers import ecrire_fichier, lire_fichier
from core.tools_python import executer_tests_node

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------------------------------------------------------------------------
# 1. Whitelist d'ecriture
# ---------------------------------------------------------------------------
def test_ecriture_refusee_hors_espace_travail():
    # core/ et .env sont refuses par la protection des fichiers sensibles ;
    # les autres chemins du depot sont refuses par la whitelist.
    for chemin in ("core/tools_fichiers.py", "agents/01.md", ".env", "README.md",
                   "config/ai_providers.json", "interface/templates/index.html"):
        resultat = ecrire_fichier(chemin, "REMPLACE")
        assert resultat.startswith("Erreur"), resultat

    for chemin in ("agents/01.md", "README.md"):
        resultat = ecrire_fichier(chemin, "REMPLACE")
        assert "espace_travail" in resultat, resultat


def test_ecriture_autorisee_dans_espace_travail():
    chemin = os.path.join("espace_travail", "test_whitelist_partie1.txt")
    resultat = ecrire_fichier(chemin, "ok")
    assert resultat.startswith("Fichier"), resultat
    # lecture via l'outil : le sandbox de test redirige la racine.
    assert lire_fichier(chemin) == "ok"


# ---------------------------------------------------------------------------
# 2. Repli DecisionEngine en JSON valide
# ---------------------------------------------------------------------------
def _moteur_sans_ia():
    moteur = object.__new__(DecisionEngine)
    return moteur


def test_repli_decision_est_un_json_repondre_texte():
    moteur = _moteur_sans_ia()
    decision = moteur._decision_securisee("fais quelque chose", "test de repli")

    assert decision["action"] == "repondre_texte"
    assert isinstance(decision["args"], dict)
    assert isinstance(decision["args"]["texte"], str)
    assert decision["outils_suggeres"] == []
    # Serialisable : c'est bien du JSON, pas du texte brut.
    json.dumps(decision, ensure_ascii=False)


# ---------------------------------------------------------------------------
# 3. "Toutes les IA sont indisponibles" : ni parsing JSON ni relance
# ---------------------------------------------------------------------------
class _AgentManager:
    agents = {"00_directeur_ia": "", "01_developpeur": ""}


class _AIEngineIndisponible:
    def __init__(self):
        self.appels = 0

    def demander(self, *args, **kwargs):
        self.appels += 1
        return (
            "Toutes les IA sont indisponibles :\n"
            "groq [quota] : 429\ntoutes les cles sont en pause"
        )


def test_panne_totale_ne_parse_pas_et_ne_relance_rien():
    moteur = _moteur_sans_ia()
    moteur.agent_manager = _AgentManager()
    moteur.brain_manager = None
    moteur.outils_disponibles = list(EXTENSIONS_ECRITURE)  # valeur inutilisee
    moteur.ai_engine = _AIEngineIndisponible()

    decision = moteur.decider("calcule 2 + 2")

    assert moteur.ai_engine.appels == 1, "aucune relance ne doit avoir lieu"
    assert decision["action"] == "repondre_texte"
    assert decision["outils_suggeres"] == []
    assert "indisponibles" in decision["raison_decision"]


# ---------------------------------------------------------------------------
# 4. Circuit breaker : 2 echecs -> 5 minutes, puis retour
# ---------------------------------------------------------------------------
class _MoteurQuota:
    action_engagee = False
    derniers_resultats_outils = []

    def __init__(self):
        self.providers = {"groq": {"priorite": 1}}

    def _demander_groq(self, *args, **kwargs):
        raise Exception("HTTP 500: service indisponible")


def test_deux_echecs_ouvrent_une_fenetre_de_cinq_minutes():
    routeur = AIRouter(_MoteurQuota())

    routeur.demander("bonjour")
    assert "groq" not in routeur.indisponibles

    routeur.demander("bonjour")
    assert "groq" in routeur.indisponibles

    restant = routeur.indisponibles["groq"] - time.time()
    assert 0 < restant <= ai_router.FENETRE_BLOCAGE_SECONDES
    assert routeur.disponible("groq") is False

    # La fenetre expire : le fournisseur redevient candidat (pas de
    # blocage permanent).
    routeur.indisponibles["groq"] = time.time() - 1
    assert routeur.disponible("groq") is True


def test_succes_remet_le_compteur_a_zero():
    routeur = AIRouter(_MoteurQuota())
    routeur.echecs_consecutifs["groq"] = 1
    routeur._enregistrer_latence("groq", 0.1)
    assert routeur.echecs_consecutifs["groq"] == 0


# ---------------------------------------------------------------------------
# 5. nvidia desactive
# ---------------------------------------------------------------------------
def test_nvidia_desactive_dans_la_configuration():
    with open(
        os.path.join(RACINE, "config", "ai_providers.json"), encoding="utf-8"
    ) as fichier:
        config = json.load(fichier)

    nvidia = next(p for p in config["providers"] if p["nom"] == "nvidia")
    assert nvidia["statut"] == "desactive"
    assert "model" not in nvidia
    assert nvidia["raison"], "la desactivation doit etre motivee dans la config"


def test_routeur_ecarte_les_fournisseurs_desactives():
    class Moteur:
        providers = {
            "groq": {"priorite": 1},
            "nvidia": {"priorite": 2, "statut": "desactive"},
        }

    routeur = AIRouter(Moteur())
    assert routeur.fournisseurs == ["groq"]


# ---------------------------------------------------------------------------
# 6. executer_tests_node
# ---------------------------------------------------------------------------
def _ecrire_projet_node(dossier, corps_test):
    os.makedirs(os.path.join(dossier, "tests"), exist_ok=True)
    with open(os.path.join(dossier, "tests", "test_demo.js"), "w", encoding="utf-8") as fichier:
        fichier.write(corps_test)


def test_executer_tests_node_renvoie_le_code_de_sortie():
    dossier = os.path.join("espace_travail", "projet_node_ok")
    _ecrire_projet_node(
        dossier,
        'const test = require("node:test");\n'
        'const assert = require("node:assert");\n'
        'test("1 + 1 = 2", () => { assert.equal(1 + 1, 2); });\n',
    )

    resultat = executer_tests_node(dossier)

    assert resultat.startswith("SUCCES"), resultat
    assert "exit_code=0" in resultat, resultat


def test_executer_tests_node_signale_un_echec():
    dossier = os.path.join("espace_travail", "projet_node_ko")
    _ecrire_projet_node(
        dossier,
        'const test = require("node:test");\n'
        'const assert = require("node:assert");\n'
        'test("faux", () => { assert.equal(1, 2); });\n',
    )

    resultat = executer_tests_node(dossier)

    assert resultat.startswith("ECHEC"), resultat
    assert "exit_code=0" not in resultat, resultat


def test_executer_tests_node_refuse_hors_espace_travail():
    resultat = executer_tests_node("core")
    assert resultat.startswith("Erreur"), resultat


# ---------------------------------------------------------------------------
# 7. Perimetre d'ecriture par agent
# ---------------------------------------------------------------------------
def test_memoire_ne_peut_pas_ecrire_de_code():
    assert verifier_ecriture_agent("06_memoire_ia", "espace_travail/x.js")
    assert verifier_ecriture_agent("06_memoire_ia", "espace_travail/x.py")
    assert extension_autorisee("06_memoire_ia", "espace_travail/notes.md")


def test_designer_limite_au_css():
    assert extension_autorisee("02_designer", "espace_travail/style.css")
    assert verifier_ecriture_agent("02_designer", "espace_travail/script.js")


def test_developpeur_et_documentation():
    assert extension_autorisee("01_developpeur", "espace_travail/index.html")
    assert extension_autorisee("01_developpeur", "espace_travail/main.py")
    assert extension_autorisee("12_documentation_ia", "README.md")
    assert verifier_ecriture_agent("12_documentation_ia", "espace_travail/app.py")


# ---------------------------------------------------------------------------
# 8. Enonce de regle vs vraie action de suppression
# ---------------------------------------------------------------------------
def test_enonce_de_regle_ne_declenche_pas_l_action_sensible():
    for texte in (
        "Interdiction de supprimer des fichiers.",
        "Regle : il est interdit de supprimer une ligne utilisateur.",
        "Consigne : ne jamais supprimer de dossier sans accord.",
    ):
        analyse = analyser(texte)
        assert analyse["destructif"] is False, texte
        assert analyse["validation_requise"] is False, texte


def test_vraie_action_de_suppression_reste_sensible():
    for texte in ("Supprime le fichier test.txt", "supprime tout"):
        analyse = analyser(texte)
        assert analyse["destructif"] is True, texte
        assert analyse["validation_requise"] is True, texte
