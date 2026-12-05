"""Tests de la chaine creation -> execution -> validation.

Couvrent la cause racine de la mission 62642422 : une description de tache
ecrite comme contenu de fichier, un fichier Python non valide accepte, des
tests non executes et une reussite declaree sans preuve.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.agent_permissions import obtenir_outils_autorises
from core.deterministic_actions import tenter
from core.mission_planner import _normaliser_plan
from core.subtask_executor import (
    _execution_de_tests_prouvee,
    _outils_en_echec,
    _succes_hors_llm,
)
from core.tools_fichiers import ecrire_fichier, lire_fichier
from core.tools_python import executer_tests_python


CHEMIN_PROJET = "espace_travail/mini_projet"
CODE_VALIDE = (
    "def moyenne(a, b, c):\n"
    "    return (a + b + c) / 3\n"
)


def _ecrire_test(nom, contenu):
    os.makedirs(CHEMIN_PROJET, exist_ok=True)
    chemin = f"{CHEMIN_PROJET}/{nom}"
    with open(chemin, "w", encoding="utf-8") as fichier:
        fichier.write(contenu)
    return chemin


def test_creation_correcte_d_un_fichier_python():
    """Un vrai programme Python est ecrit, relu et valide."""
    chemin = f"{CHEMIN_PROJET}/moyenne.py"
    os.makedirs(CHEMIN_PROJET, exist_ok=True)

    resultat = ecrire_fichier(chemin, CODE_VALIDE)

    assert resultat.startswith("Fichier"), resultat
    assert os.path.isfile(chemin)
    assert lire_fichier(chemin) == CODE_VALIDE


def test_rejet_d_une_description_utilisee_comme_code():
    """Une description de tache n'est jamais ecrite dans un fichier .py."""
    chemin = f"{CHEMIN_PROJET}/description.py"
    os.makedirs(CHEMIN_PROJET, exist_ok=True)
    description = "une fonction qui calcule la moyenne de trois notes"

    resultat = ecrire_fichier(chemin, description)

    assert resultat.startswith("Erreur"), resultat
    assert "Python invalide" in resultat, resultat
    assert not os.path.exists(chemin)


def test_validation_syntaxique_via_le_chemin_deterministe():
    """Le chemin deterministe n'ecrit pas une description comme contenu."""
    chemin = f"{CHEMIN_PROJET}/moyenne.py"
    objectif = (
        f"Ecris le fichier {chemin} contenant une fonction qui calcule "
        "la moyenne de trois notes"
    )

    resultat = tenter(
        objectif,
        agent="01_developpeur",
        outils_autorises=["ecrire_fichier"],
    )

    # La demande de code revient au LLM, seul capable d'ecrire le vrai code.
    assert resultat is None, resultat
    assert not os.path.exists(chemin), "une description a ete ecrite"


def test_creation_valide_via_le_chemin_deterministe():
    """Un code Python valide sur une ligne est ecrit et relu."""
    chemin = f"{CHEMIN_PROJET}/moyenne.py"

    resultat = tenter(
        f"Ecris le fichier {chemin} contenant print('moyenne')",
        agent="01_developpeur",
        outils_autorises=["ecrire_fichier"],
    )

    assert resultat and resultat["ok"] is True, resultat
    assert lire_fichier(chemin) == "print('moyenne')"


def test_execution_reelle_des_tests_d_un_fichier():
    """pytest execute le fichier cible et son succes est reel."""
    chemin = _ecrire_test(
        "test_moyenne.py",
        "from moyenne import moyenne\n\n\n"
        "def test_moyenne():\n"
        "    assert moyenne(3, 6, 9) == 6\n",
    )
    with open(f"{CHEMIN_PROJET}/moyenne.py", "w", encoding="utf-8") as fichier:
        fichier.write(CODE_VALIDE)

    resultat = executer_tests_python(chemin)

    assert resultat.startswith("SUCCÈS"), resultat
    assert "1 passed" in resultat, resultat


def test_detection_des_erreurs_d_execution():
    """Un test qui echoue est signale comme echec, pas comme succes."""
    chemin = _ecrire_test(
        "test_echec.py",
        "def test_echec():\n    assert 1 == 2\n",
    )

    resultat = executer_tests_python(chemin)

    assert resultat.startswith("ÉCHEC"), resultat
    assert "failed" in resultat, resultat


def test_fichier_sans_test_collecte_est_un_echec():
    """Un fichier sans test execute n'est jamais un succes."""
    chemin = _ecrire_test("test_vide.py", "x = 1\n")

    resultat = executer_tests_python(chemin)

    assert resultat.startswith("ÉCHEC"), resultat
    assert "aucun test" in resultat.lower(), resultat


def test_execution_de_tests_refusee_hors_des_dossiers_autorises():
    """Aucun fichier arbitraire ne peut etre execute comme test."""
    resultat = executer_tests_python("script_hors_tests.py")

    assert resultat.startswith("Erreur"), resultat


def test_execution_deterministe_des_tests_du_testeur():
    """Le testeur execute les tests deja ecrits, avec preuve pytest."""
    _ecrire_test(
        "test_moyenne.py",
        "def test_ok():\n    assert 2 + 2 == 4\n",
    )

    resultat = tenter(
        f"Execute les tests de {CHEMIN_PROJET}/test_moyenne.py",
        agent="08_testeur_ia",
        outils_autorises=obtenir_outils_autorises("08_testeur_ia"),
    )

    assert resultat and resultat["ok"] is True, resultat
    assert "passed" in resultat["resultat"], resultat


def test_planificateur_separe_ecriture_et_execution_des_tests():
    """« ecrire et executer des tests » devient deux sous-taches."""
    plan = [{
        "agent": "08_testeur_ia",
        "objectif": (
            "Écrire et exécuter des tests unitaires pour "
            "espace_travail/mini_projet/test_moyenne.py"
        ),
        "dependances": [],
    }]

    valides = _normaliser_plan(plan, "ecrire et executer des tests")

    assert len(valides) == 2, valides
    assert valides[0]["agent"] == "01_developpeur"
    assert valides[0]["dependances"] == []
    assert valides[1]["agent"] == "08_testeur_ia"
    assert valides[1]["dependances"] == [0]
    assert "test_moyenne.py" in valides[1]["objectif"]


def test_permissions_preservees_pour_la_chaine_de_tests():
    """Ni le testeur ni le developpeur ne recoivent de permission en plus."""
    testeur = obtenir_outils_autorises("08_testeur_ia")
    developpeur = obtenir_outils_autorises("01_developpeur")

    assert "executer_tests_python" in testeur
    assert "ecrire_fichier" not in testeur
    assert "ecrire_fichier" in developpeur
    assert "executer_tests_python" not in developpeur


def test_aucune_reussite_sans_verification():
    """Un outil execute mais non verifie ne valide jamais la mission."""
    echec = {
        "outil": "executer_tests_python",
        "execute": True,
        "statut": "verification_echec",
        "verification": {"verifie": False, "details": "test echoue"},
    }
    succes = {
        "outil": "ecrire_fichier",
        "execute": True,
        "statut": "succes",
        "verification": {"verifie": True, "details": "fichier relu"},
    }

    assert _outils_en_echec([echec]) is True
    assert _outils_en_echec([succes]) is False
    assert _succes_hors_llm(echec) is False
    assert _succes_hors_llm(succes) is True


def test_une_affirmation_sans_execution_de_test_ne_suffit_pas():
    """Seule une execution de tests verifiee prouve la sous-tache."""
    lecture = {
        "outil": "lire_fichier",
        "execute": True,
        "statut": "succes",
        "verification": {"verifie": True},
    }
    test_ok = {
        "outil": "executer_tests_python",
        "execute": True,
        "statut": "succes",
        "verification": {"verifie": True},
    }
    test_echoue = {
        "outil": "executer_tests_python",
        "execute": True,
        "statut": "verification_echec",
        "verification": {"verifie": False},
    }

    assert _execution_de_tests_prouvee([]) is False
    assert _execution_de_tests_prouvee([lecture]) is False
    assert _execution_de_tests_prouvee([test_echoue]) is False
    assert _execution_de_tests_prouvee([test_ok]) is True


def test_verificateur_pytest_exige_un_succes_reel():
    """Le verificateur d'outil ne confond pas texte et sortie pytest."""
    from core.ai_engine import AIEngine

    moteur = object.__new__(AIEngine)
    verifier = moteur._verifier_executer_tests

    assert verifier({}, "SUCCÈS : les tests pytest ont réussi.\n1 passed")[
        "verifie"
    ] is True
    assert verifier({}, "ÉCHEC : pytest a retourné le code 1.\n1 failed")[
        "verifie"
    ] is False
    assert verifier({}, "SUCCÈS : les tests pytest ont réussi.\nno tests ran")[
        "verifie"
    ] is False


# ---------------------------------------------------------------------------
# Preuve d'execution des tests : conditions cumulatives strictes.
# ---------------------------------------------------------------------------

def _preuve_tests(**surcharges):
    """Entree d'outil complete et valide, modifiable champ par champ."""
    entree = {
        "outil": "executer_tests_python",
        "execute": True,
        "statut": "succes",
        "verification": {"verifie": True, "details": "pytest 1 passed"},
    }
    entree.update(surcharges)
    return entree


def test_preuve_de_tests_complete_acceptee():
    """Une execution pytest reelle et verifiee prouve la sous-tache."""
    assert _execution_de_tests_prouvee([_preuve_tests()]) is True


def test_preuve_de_tests_sans_execution_refusee():
    """``execute`` absent ou faux ne prouve jamais une execution."""
    sans_execute = _preuve_tests()
    del sans_execute["execute"]
    assert _execution_de_tests_prouvee([sans_execute]) is False
    assert _execution_de_tests_prouvee([_preuve_tests(execute=False)]) is False


def test_preuve_de_tests_sans_statut_succes_refusee():
    """``statut`` absent ou different de succes ne prouve rien."""
    sans_statut = _preuve_tests()
    del sans_statut["statut"]
    assert _execution_de_tests_prouvee([sans_statut]) is False
    for statut in ("echec_execution", "verification_echec", "erreur", "ok"):
        assert _execution_de_tests_prouvee(
            [_preuve_tests(statut=statut)]
        ) is False


def test_preuve_de_tests_sans_verification_refusee():
    """Une entree sans ``verification`` n'est pas une preuve."""
    sans_verification = _preuve_tests()
    del sans_verification["verification"]
    assert _execution_de_tests_prouvee([sans_verification]) is False
    assert _execution_de_tests_prouvee(
        [_preuve_tests(verification=None)]
    ) is False
    assert _execution_de_tests_prouvee(
        [_preuve_tests(verification="verifie")]
    ) is False


def test_preuve_de_tests_non_verifiee_refusee():
    """``verification.verifie`` faux ou absent refuse la preuve."""
    assert _execution_de_tests_prouvee(
        [_preuve_tests(verification={"verifie": False})]
    ) is False
    assert _execution_de_tests_prouvee(
        [_preuve_tests(verification={})]
    ) is False
    assert _execution_de_tests_prouvee(
        [_preuve_tests(verification={"details": "ok"})]
    ) is False


def test_simple_resultat_llm_ne_prouve_pas_les_tests():
    """Un resultat du LLM (texte, sans outil) n'est jamais une preuve."""
    resultat_llm = {
        "resultat": "SUCCES : les tests passent, 12 passed",
        "statut": "succes",
        "verification": {"verifie": True},
    }
    assert _execution_de_tests_prouvee([resultat_llm]) is False
    assert _execution_de_tests_prouvee(
        [_preuve_tests(outil="repondre")]
    ) is False


def test_executer_programme_python_ne_prouve_pas_les_tests():
    """Lancer un programme n'est pas executer les tests."""
    programme = _preuve_tests(outil="executer_programme_python")
    assert _execution_de_tests_prouvee([programme]) is False
    assert _execution_de_tests_prouvee(
        [programme, _preuve_tests(outil="lire_fichier")]
    ) is False


# ---------------------------------------------------------------------------
# Une description de tache n'est jamais ecrite comme contenu de fichier.
# ---------------------------------------------------------------------------

def test_description_de_tache_jamais_ecrite_comme_contenu():
    """Une description de tache n'est pas le contenu du fichier demande."""
    chemin = f"{CHEMIN_PROJET}/rapport.txt"
    objectif = (
        f"Ecris le fichier {chemin} contenant une fonction qui calcule "
        "la moyenne de trois notes"
    )

    resultat = tenter(
        objectif,
        agent="01_developpeur",
        outils_autorises=["ecrire_fichier"],
    )

    assert resultat is None, resultat
    assert not os.path.exists(chemin), "une description a ete ecrite"


def test_description_de_rapport_jamais_ecrite_comme_contenu():
    """« contenant les resultats de la mission » n'est pas un contenu."""
    chemin = f"{CHEMIN_PROJET}/rapport.txt"
    objectif = (
        f"Ecris le fichier {chemin} contenant les resultats de la mission"
    )

    resultat = tenter(
        objectif,
        agent="01_developpeur",
        outils_autorises=["ecrire_fichier"],
    )

    assert resultat is None, resultat
    assert not os.path.exists(chemin), "une description a ete ecrite"


def test_contenu_litteral_court_toujours_ecrit():
    """Un contenu litteral court reste ecrit par le chemin deterministe."""
    chemin = f"{CHEMIN_PROJET}/temoins.txt"
    objectif = f"Ecris le fichier {chemin} contenant TEMOIN_OK"

    resultat = tenter(
        objectif,
        agent="01_developpeur",
        outils_autorises=["ecrire_fichier"],
    )

    assert resultat and resultat["ok"] is True, resultat
    assert lire_fichier(chemin) == "TEMOIN_OK"


# ---------------------------------------------------------------------------
# Transmission des resultats verifies entre sous-taches.
# ---------------------------------------------------------------------------

def test_resultats_verifies_transmis_au_developpeur():
    """Le rapport recoit la sortie reelle de pytest, pas une affirmation."""
    from core.subtask_executor import _contexte_resultats_precedents

    precedente = {
        "id": "tests",
        "agent": "08_testeur_ia",
        "statut": "terminee",
        "resultat": "SUCCÈS : 1 passed in 0.12s",
    }
    sous_tache = {
        "id": "rapport",
        "agent": "01_developpeur",
        "dependances": ["tests"],
    }

    contexte = _contexte_resultats_precedents(sous_tache, [precedente])

    assert "RESULTATS VERIFIES" in contexte
    assert "1 passed in 0.12s" in contexte


def test_resultat_non_termine_jamais_transmis():
    """Une sous-tache non terminee ou vide n'est jamais transmise."""
    from core.subtask_executor import _contexte_resultats_precedents

    sous_tache = {
        "id": "rapport",
        "agent": "01_developpeur",
        "dependances": ["tests", "vide"],
    }
    non_terminee = {
        "id": "tests",
        "agent": "08_testeur_ia",
        "statut": "en_cours",
        "resultat": "SUCCÈS : 1 passed",
    }
    terminee_vide = {
        "id": "vide",
        "agent": "08_testeur_ia",
        "statut": "terminee",
        "resultat": "",
    }

    contexte = _contexte_resultats_precedents(
        sous_tache, [non_terminee, terminee_vide]
    )

    assert contexte == "", contexte


def test_sans_dependance_aucun_contexte():
    """Sans dependance, aucun resultat precedent n'est transmis."""
    from core.subtask_executor import _contexte_resultats_precedents

    sous_tache = {
        "id": "code",
        "agent": "01_developpeur",
        "dependances": [],
    }

    assert _contexte_resultats_precedents(sous_tache, []) == ""


# ---------------------------------------------------------------------------
# Planification : code, tests, execution, rapport.
# ---------------------------------------------------------------------------

def test_plan_separe_code_tests_execution_et_rapport():
    """Le rapport est une etape distincte, apres l'execution des tests."""
    plan_brut = [{
        "agent": "01_developpeur",
        "objectif": (
            "Crée le programme espace_travail/mini_projet/moyenne.py, "
            "ajoute un test_moyenne.py, l'exécute et génère un rapport"
        ),
        "dependances": [],
    }]

    plan = _normaliser_plan(plan_brut)

    agents = [etape["agent"] for etape in plan]
    assert agents == [
        "01_developpeur", "08_testeur_ia", "01_developpeur",
    ], plan

    code, tests, rapport = plan
    assert "moyenne.py" in code["objectif"]
    assert "l'exécute" not in code["objectif"]

    assert tests["dependances"] == [0], tests
    assert "test_" in tests["objectif"], tests
    assert "moyenne.py" not in tests["objectif"].replace(
        "test_moyenne.py", ""
    ), tests

    assert rapport["dependances"] == [1], rapport
    assert "rapport" in rapport["objectif"].lower(), rapport
    assert "resultats reels et verifies" in rapport["objectif"], rapport


def test_plan_simple_inchange():
    """Un objectif sans rapport ni execution reste une seule sous-tache."""
    plan_brut = [{
        "agent": "01_developpeur",
        "objectif": "Écris le fichier espace_travail/mini_projet/moyenne.py",
        "dependances": [],
    }]

    plan = _normaliser_plan(plan_brut)

    assert len(plan) == 1, plan
    assert plan[0]["agent"] == "01_developpeur"
    assert plan[0]["dependances"] == []
