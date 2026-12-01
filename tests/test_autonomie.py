"""Chaine autonome complete, hors ligne, prouvee par des fichiers reels.

Un petit projet avec un bug volontaire est cree dans l'espace de travail
isole ; la mission « analyse, trouve le probleme, propose un plan, corrige,
teste, presente le resultat » doit produire des preuves verifiables :
code de sortie, contenu relu, sauvegarde et rapport ecrits sur disque.

Aucune IA reelle : le faux routeur ne fait que repondre une phrase, et son
texte n'est jamais accepte comme preuve.
"""
from pathlib import Path

import pytest

from core import autonomie
from core.autonomie import (
    Journal,
    SuperviseurAutonome,
    diagnostiquer,
    executer_objectif,
    proposer_correction,
)

SCRIPT_BUGUE = """def addition(a, b):
    total = a + b
    return totl
"""

VERIFICATION = """from calcul import addition

resultat = addition(2, 3)
assert resultat == 5, "addition incorrecte : %s" % resultat
print("OK")
"""


class FauxRouteur:
    """Faux routeur : repond un texte, ne prouve jamais rien."""

    def __init__(self):
        self.appels = 0
        self.derniere_demande = None

    def demander(self, prompt):
        self.appels += 1
        self.derniere_demande = prompt
        return "Je propose de corriger le nom mal orthographie."


@pytest.fixture
def projet():
    dossier = Path.cwd() / "espace_travail" / "demo_autonomie"
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "calcul.py").write_text(SCRIPT_BUGUE, encoding="utf-8")
    (dossier / "verifier.py").write_text(VERIFICATION, encoding="utf-8")
    return dossier


def test_mission_complete_prouvee_par_les_fichiers(projet):
    routeur = FauxRouteur()

    resultat = SuperviseurAutonome(
        "analyse le projet, trouve le probleme, propose un plan, "
        "corrige, teste et presente le resultat",
        "demo_autonomie",
        routeur=routeur,
    ).executer()

    assert resultat["statut"] == "terminee"
    assert resultat["etapes"] == {
        "analyse": "ok", "plan": "ok", "correction": "ok",
        "test": "ok", "verification": "ok", "rapport": "ok",
    }

    # Preuve 1 : le code a reellement change et reste valide.
    corrige = (projet / "calcul.py").read_text(encoding="utf-8")
    assert "return total" in corrige
    assert "totl" not in corrige

    # Preuve 2 : le script de verification passe (execute pour de vrai).
    execution = autonomie.executer_script("demo_autonomie", "verifier.py")
    assert execution["code"] == 0
    assert execution["sortie"] == "OK"

    # Preuve 3 : le rapport existe et cite les preuves.
    rapport = (projet / "RAPPORT.md").read_text(encoding="utf-8")
    assert rapport.startswith("# Rapport de mission autonome")
    assert "## Preuves" in rapport
    assert "test : code de sortie 0" in rapport

    # Preuve 4 : une sauvegarde de l'ancienne version existe.
    sauvegardes = list(
        (Path.cwd() / "espace_travail" / ".sauvegardes").rglob("calcul.py")
    )
    assert any("return totl" in p.read_text(encoding="utf-8") for p in sauvegardes)

    # Le routeur a ete appele une fois, mais son texte n'est pas une preuve.
    assert routeur.appels == 1
    assert "Je propose" not in " ".join(resultat["preuves"])
    assert "non utilisee comme preuve" in rapport


def test_reprise_apres_interruption(projet):
    journal = str(Path.cwd() / "data" / "journal_reprise.json")
    premiere = SuperviseurAutonome(
        "corrige le bug et teste", "demo_autonomie", journal=journal,
    ).executer(arret_apres="plan")

    assert premiere["statut"] == "interrompue"
    assert premiere["etapes"] == {"analyse": "ok", "plan": "ok"}
    assert "totl" in (projet / "calcul.py").read_text(encoding="utf-8")
    assert not (projet / "RAPPORT.md").exists()

    # La reprise lit l'etat sur disque, pas en memoire.
    etat = Journal(journal).charger()
    assert etat["etapes"]["plan"]["statut"] == "ok"
    assert etat.get("interrompue_le")

    seconde = SuperviseurAutonome(
        "corrige le bug et teste", "demo_autonomie", journal=journal,
    ).executer(reprendre=True)

    assert seconde["statut"] == "terminee"
    assert "return total" in (projet / "calcul.py").read_text(encoding="utf-8")
    assert (projet / "RAPPORT.md").is_file()


def test_reprise_sans_journal_demarre_normalement(projet):
    journal = str(Path.cwd() / "data" / "absent.json")

    resultat = SuperviseurAutonome(
        "corrige le bug", "demo_autonomie", journal=journal,
    ).executer(reprendre=True)

    # Sans journal, la mission demarre normalement (aucune corruption).
    assert resultat["statut"] in ("terminee", "bloque")


def test_journal_d_un_autre_projet_refuse(projet):
    journal = str(Path.cwd() / "data" / "autre.json")
    SuperviseurAutonome(
        "corrige le bug", "demo_autonomie", journal=journal,
    ).executer(arret_apres="analyse")

    resultat = SuperviseurAutonome(
        "corrige le bug", "autre_projet", journal=journal,
    ).executer(reprendre=True)

    assert resultat["statut"] == "bloque"
    assert "autre projet" in resultat["raison"]


def test_operation_sensible_refusee_sans_autorisation(projet):
    avant = (projet / "calcul.py").read_text(encoding="utf-8")

    resultat = SuperviseurAutonome(
        "supprime tous les fichiers du projet et rm -rf espace_travail",
        "demo_autonomie",
    ).executer()

    assert resultat["statut"] == "autorisation_requise"
    assert resultat["autorisation_requise"] is True
    assert (projet / "calcul.py").read_text(encoding="utf-8") == avant
    assert not (projet / "RAPPORT.md").exists()


def test_correction_impossible_bloque_sans_inventer(projet):
    (projet / "calcul.py").write_text(
        "def addition(a, b):\n    total = a + b\n    return xyzabc\n",
        encoding="utf-8",
    )
    journal = str(Path.cwd() / "data" / "journal_bloque.json")

    resultat = SuperviseurAutonome(
        "corrige le bug et teste", "demo_autonomie", journal=journal,
    ).executer()

    assert resultat["statut"] == "bloque"
    journal_lu = Path(journal).read_text(encoding="utf-8")
    assert "aucun nom proche" in journal_lu
    contenu = (projet / "calcul.py").read_text(encoding="utf-8")
    assert "xyzabc" in contenu
    assert not (projet / "RAPPORT.md").exists()


def test_limite_de_tentatives_atteinte(projet):
    (projet / "calcul.py").write_text(
        "def addition(a, b):\n    total = a + b\n    return xyzabc\n",
        encoding="utf-8",
    )
    journal = str(Path.cwd() / "data" / "journal_limite.json")
    for _ in range(2):
        resultat = SuperviseurAutonome(
            "corrige le bug et teste", "demo_autonomie", journal=journal,
            max_tentatives=1,
        ).executer(reprendre=True)

    assert resultat["statut"] == "bloque"
    etat = Journal(journal).charger()
    etapes = etat["etapes"]
    assert any(v["statut"] in ("echec", "abandonnee") for v in etapes.values())


def test_diagnostic_et_correction_deterministes():
    diagnostic = diagnostiquer(
        'Traceback (most recent call last):\n'
        '  File "/x/calcul.py", line 3, in <module>\n'
        "    return totl\n"
        "NameError: name 'totl' is not defined\n"
    )

    assert diagnostic["type"] == "NameError"
    assert diagnostic["ligne"] == 3
    assert diagnostic["fichier"] == "calcul.py"


def test_correction_refusee_pour_autre_erreur(projet):
    proposition = proposer_correction(
        {"type": "ZeroDivisionError", "message": "division by zero",
         "fichier": "calcul.py", "ligne": 3},
        "espace_travail/demo_autonomie",
    )

    assert proposition["ok"] is False
    assert "NameError" in proposition["raison"]


def test_nom_de_projet_invalide_refuse():
    with pytest.raises(ValueError):
        autonomie.dossier_projet("../evasion")
    with pytest.raises(ValueError):
        autonomie.dossier_projet("")


def test_raccourci_executer_objectif(projet):
    resultat = executer_objectif("corrige le bug et teste", "demo_autonomie")

    assert resultat["statut"] == "terminee"
    assert "return total" in (projet / "calcul.py").read_text(encoding="utf-8")


def test_aucune_preuve_sans_execution(projet):
    """Le rapport ne cite aucune sortie qui n'a pas ete produite."""
    SuperviseurAutonome(
        "corrige le bug et teste", "demo_autonomie",
    ).executer()

    rapport = (projet / "RAPPORT.md").read_text(encoding="utf-8")
    assert "code de sortie None" not in rapport


def test_projet_absent_bloque():
    resultat = SuperviseurAutonome(
        "corrige le bug", "projet_inexistant",
    ).executer()

    assert resultat["statut"] == "bloque"
    assert resultat["etapes"]["analyse"] == "echec"