"""Analyse de projet et documentation technique : lecture seule.

Aucun reseau, aucune IA : les projets de test sont crees dans l'espace de
travail isole de ``tests/conftest.py``.
"""
from pathlib import Path

from core.outils_projet_analyse import (
    analyser_projet,
    analyser_projet_donnees,
    generer_documentation,
)


def _creer_projet():
    base = Path.cwd() / "espace_travail" / "demo"
    (base / "tests").mkdir(parents=True, exist_ok=True)
    (base / "main.py").write_text(
        '"""Point entree de la demo."""\n'
        "import os\n"
        "\n"
        "\n"
        "def lire():\n"
        "    try:\n"
        "        return os.listdir('.')\n"
        "    except:\n"
        "        return []  # TODO gerer le cas vide\n"
        "\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    print(lire())\n",
        encoding="utf-8",
    )
    (base / "outil.js").write_text("console.log('ok');\n", encoding="utf-8")
    (base / "tests" / "test_demo.py").write_text(
        "def test_rien():\n    assert True\n", encoding="utf-8"
    )
    (base / "requirements.txt").write_text("requests\npytest\n", encoding="utf-8")
    return base


def test_analyse_compte_langages_et_dependances():
    _creer_projet()

    rapport = analyser_projet("espace_travail/demo")

    assert rapport.startswith("ANALYSE PROJET : espace_travail/demo")
    assert "Python : 2 fichier(s)" in rapport
    assert "JavaScript : 1 fichier(s)" in rapport
    assert "requirements.txt (2 ligne(s))" in rapport
    assert "espace_travail/demo/main.py" in rapport
    assert "test_demo.py" in rapport or "1 fichier(s) de test" in rapport


def test_analyse_signale_les_points_faibles():
    _creer_projet()

    rapport = analyser_projet("espace_travail/demo")

    assert "except nu" in rapport
    assert "marqueur a traiter" in rapport


def test_analyse_refuse_hors_du_projet():
    assert analyser_projet("..").startswith("Erreur")
    assert analyser_projet("espace_travail/inexistant").startswith("Erreur")


def test_analyse_ignore_les_dossiers_de_donnees():
    _creer_projet()
    donnees = Path.cwd() / "data"
    donnees.mkdir(exist_ok=True)
    (donnees / "secret.py").write_text("MOT_DE_PASSE = 'x'\n", encoding="utf-8")

    donnees_analyse = analyser_projet_donnees(".")

    chemins = [f["chemin"] for f in donnees_analyse["fichiers"]]
    assert not any(chemin.startswith("data") for chemin in chemins)


def test_analyse_ne_modifie_aucun_fichier():
    base = _creer_projet()
    avant = {
        chemin: chemin.read_bytes() for chemin in base.rglob("*")
        if chemin.is_file()
    }

    analyser_projet("espace_travail/demo")

    apres = {
        chemin: chemin.read_bytes() for chemin in base.rglob("*")
        if chemin.is_file()
    }
    assert avant == apres


def test_documentation_ecrite_dans_espace_travail():
    _creer_projet()

    resultat = generer_documentation(
        "espace_travail/demo", "espace_travail/demo/DOC.md"
    )

    assert resultat.startswith("SUCCES")
    contenu = (Path.cwd() / "espace_travail" / "demo" / "DOC.md").read_text(
        encoding="utf-8"
    )
    assert contenu.startswith("# Documentation technique")
    assert "Point entree de la demo." in contenu
    assert "## Modules Python" in contenu


def test_documentation_refusee_hors_espace_travail():
    _creer_projet()

    resultat = generer_documentation(
        "espace_travail/demo", "espace_travail/../hors.md"
    )

    assert resultat.startswith("Erreur")
    assert not (Path.cwd() / "hors.md").exists()