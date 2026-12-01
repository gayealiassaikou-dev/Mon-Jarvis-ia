"""Analyse d'un projet entier, en lecture seule, et documentation technique.

Repond aux objectifs de la phase 3 qui n'etaient pas couverts : comprendre un
projet (arborescence, langages, dependances, points faibles) et produire une
documentation technique, sans jamais modifier le code analyse.

Toute lecture passe par les protections de ``core.tools_fichiers`` : rien hors
du projet, aucun secret, aucun dossier de donnees personnelles (``data/``,
``memory/``, ``backups/``, ``.patches/``). Aucun appel reseau, aucune IA.
"""
import ast
import os

from core import tools_fichiers
from core.tools_fichiers import (
    _chemin_autorise,
    _fichier_protege,
    ecrire_fichier,
)


def _racine_projet():
    """Racine lue a l'appel : les tests la redirigent vers leur bac a sable."""
    return tools_fichiers.DOSSIER_AUTORISE

DOSSIERS_IGNORES = frozenset({
    ".git", "__pycache__", "node_modules", ".venv", "venv", "env",
    ".pytest_cache", ".mypy_cache", ".sauvegardes", ".idea", ".vscode",
})

DOSSIERS_DONNEES_IGNORES = frozenset({
    "data", "memory", "backups", ".patches", ".freebuff", ".cache",
})

LANGAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".jsx": "JavaScript",
    ".java": "Java",
    ".go": "Go",
    ".rs": "Rust",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".kt": "Kotlin",
    ".swift": "Swift",
    ".sh": "Shell",
    ".sql": "SQL",
    ".html": "HTML",
    ".css": "CSS",
    ".json": "JSON",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".toml": "TOML",
    ".md": "Markdown",
}

MANIFESTES_DEPENDANCES = (
    "requirements.txt", "pyproject.toml", "setup.py", "package.json",
    "Pipfile", "poetry.lock", "Cargo.toml", "go.mod", "pom.xml",
    "composer.json", "Gemfile",
)

MAX_FICHIERS = 2000
MAX_OCTETS_LUS = 2_000_000
MAX_LIGNES_RAPPORT = 40


class ProjetInvalide(Exception):
    """Cible d'analyse invalide (hors projet, absente ou protegee)."""


def _resoudre(chemin):
    if not isinstance(chemin, str) or not chemin.strip():
        chemin = "."
    complet = os.path.abspath(os.path.join(_racine_projet(), chemin.strip()))
    reel = os.path.realpath(complet)
    if not (_chemin_autorise(complet) and _chemin_autorise(reel)):
        raise ProjetInvalide("chemin en dehors du projet")
    if _fichier_protege(reel):
        raise ProjetInvalide("dossier protege")
    if not os.path.isdir(reel):
        raise ProjetInvalide("dossier introuvable")
    return reel


def _relatif(reel):
    return os.path.relpath(reel, os.path.realpath(_racine_projet()))


def _dossier_ignore(nom):
    return nom in DOSSIERS_IGNORES or nom in DOSSIERS_DONNEES_IGNORES


def _lire_texte(reel):
    try:
        if os.path.getsize(reel) > MAX_OCTETS_LUS:
            return None
        with open(reel, "r", encoding="utf-8") as fichier:
            return fichier.read()
    except (OSError, UnicodeError):
        return None


def _points_faibles_python(source, nom):
    """Defauts concrets d'un fichier Python, sans IA ni execution."""
    defauts = []
    lignes = source.splitlines()
    for numero, ligne in enumerate(lignes, start=1):
        depouillee = ligne.strip()
        if "except:" in depouillee:
            defauts.append("%s:%d : except nu" % (nom, numero))
        elif depouillee.startswith("except Exception:") and "pass" in (
            lignes[numero] if numero < len(lignes) else ""
        ):
            defauts.append("%s:%d : exception ignoree (pass)" % (nom, numero))
        if "TODO" in ligne or "FIXME" in ligne or "XXX" in ligne:
            defauts.append("%s:%d : marqueur a traiter" % (nom, numero))
    return defauts


def analyser_projet_donnees(chemin="."):
    """Collecte factuelle sur un projet. Retourne un dictionnaire."""
    reel = _resoudre(chemin)
    langages = {}
    fichiers = []
    manifestes = {}
    entrees = []
    defauts = []
    tests = 0
    tronque = False

    for dossier, sous_dossiers, noms in os.walk(reel):
        sous_dossiers[:] = sorted(
            nom for nom in sous_dossiers if not _dossier_ignore(nom)
        )
        for nom in sorted(noms):
            if len(fichiers) >= MAX_FICHIERS:
                tronque = True
                break
            complet = os.path.join(dossier, nom)
            if not _chemin_autorise(complet) or _fichier_protege(complet):
                continue
            relatif = _relatif(complet)
            extension = os.path.splitext(nom)[1].lower()
            langage = LANGAGES.get(extension)
            source = None
            nb_lignes = 0
            if langage is not None or nom in MANIFESTES_DEPENDANCES:
                source = _lire_texte(complet)
                if source is not None:
                    nb_lignes = len(source.splitlines())

            fichiers.append({
                "chemin": relatif,
                "octets": os.path.getsize(complet),
                "lignes": nb_lignes,
                "langage": langage,
            })
            if langage:
                entree = langages.setdefault(
                    langage, {"fichiers": 0, "lignes": 0}
                )
                entree["fichiers"] += 1
                entree["lignes"] += nb_lignes

            if nom in MANIFESTES_DEPENDANCES:
                manifestes[relatif] = (
                    (source or "").splitlines()[:MAX_LIGNES_RAPPORT]
                )

            if "test" in relatif.casefold():
                tests += 1

            if extension == ".py" and source:
                if re_entree(nom, source):
                    entrees.append(relatif)
                defauts.extend(_points_faibles_python(source, relatif)[:10])

        if tronque:
            break

    return {
        "racine": _relatif(reel),
        "fichiers": fichiers,
        "langages": langages,
        "manifestes": manifestes,
        "points_entree": entrees,
        "points_faibles": defauts,
        "nb_tests": tests,
        "tronque": tronque,
        "nb_fichiers": len(fichiers),
    }


def re_entree(nom, source):
    """Vrai si le fichier est un point d'entree executable."""
    if nom in ("main.py", "__main__.py", "app.py", "run.py", "index.js"):
        return True
    return "__main__" in source


def _formater(donnees):
    lignes = [
        "ANALYSE PROJET : %s" % donnees["racine"],
        "Fichiers analyses : %d%s" % (
            donnees["nb_fichiers"],
            " (limite atteinte, analyse partielle)" if donnees["tronque"] else "",
        ),
        "",
        "Langages :",
    ]
    if donnees["langages"]:
        for langage, stats in sorted(
            donnees["langages"].items(), key=lambda kv: -kv[1]["lignes"]
        ):
            lignes.append(
                "- %s : %d fichier(s), %d ligne(s)"
                % (langage, stats["fichiers"], stats["lignes"])
            )
    else:
        lignes.append("- aucun fichier de code reconnu")

    lignes.extend(["", "Dependances :"])
    if donnees["manifestes"]:
        for manifeste, contenu in donnees["manifestes"].items():
            lignes.append("- %s (%d ligne(s))" % (manifeste, len(contenu)))
    else:
        lignes.append("- aucun manifeste de dependances detecte")

    lignes.extend(["", "Points d'entree :"])
    if donnees["points_entree"]:
        lignes.extend("- %s" % p for p in donnees["points_entree"][:10])
    else:
        lignes.append("- aucun point d'entree detecte")

    lignes.extend(["", "Points faibles :"])
    if donnees["points_faibles"]:
        lignes.extend("- %s" % d for d in donnees["points_faibles"][:30])
    else:
        lignes.append("- aucun marqueur TODO/FIXME ni except nu detecte")
    lignes.append(
        "- %d fichier(s) de test detecte(s)" % donnees["nb_tests"]
        if donnees["nb_tests"]
        else "- aucun fichier de test detecte"
    )

    plus_gros = sorted(
        donnees["fichiers"], key=lambda f: -f["lignes"]
    )[:5]
    if plus_gros:
        lignes.extend(["", "Plus gros fichiers :"])
        lignes.extend(
            "- %s : %d ligne(s)" % (f["chemin"], f["lignes"]) for f in plus_gros
        )
    return "\n".join(lignes)


def analyser_projet(chemin="."):
    """Analyse un projet en lecture seule et retourne un rapport texte."""
    try:
        return _formater(analyser_projet_donnees(chemin))
    except ProjetInvalide as erreur:
        return "Erreur : %s." % erreur
    except (OSError, UnicodeError) as erreur:
        return "Erreur pendant l'analyse : %s" % erreur


def generer_documentation(chemin=".", sortie="espace_travail/DOCUMENTATION.md"):
    """Ecrit une documentation technique markdown dans espace_travail/."""
    try:
        donnees = analyser_projet_donnees(chemin)
    except ProjetInvalide as erreur:
        return "Erreur : %s." % erreur

    if not isinstance(sortie, str) or not sortie.strip():
        return "Erreur : chemin de sortie absent."

    dossier_travail = os.path.realpath(
        os.path.join(_racine_projet(), "espace_travail")
    )
    sortie_reelle = os.path.realpath(
        os.path.abspath(os.path.join(_racine_projet(), sortie.strip()))
    )
    try:
        dedans = os.path.commonpath([sortie_reelle, dossier_travail]) == dossier_travail
    except ValueError:
        dedans = False
    if not dedans:
        return "Erreur : la documentation doit etre ecrite dans espace_travail."

    modules = []
    for fichier in donnees["fichiers"]:
        if fichier["langage"] != "Python":
            continue
        reel = os.path.join(
            os.path.realpath(_racine_projet()), fichier["chemin"]
        )
        source = _lire_texte(reel)
        if not source:
            continue
        try:
            arbre = ast.parse(source)
        except SyntaxError:
            modules.append((fichier["chemin"], "syntaxe invalide"))
            continue
        docstring = ast.get_docstring(arbre) or ""
        modules.append((fichier["chemin"], docstring.splitlines()[0] if docstring else ""))

    contenu = [
        "# Documentation technique",
        "",
        "Generee automatiquement a partir du code present ; aucune IA.",
        "",
        "## Vue d'ensemble",
        "",
        "```",
        _formater(donnees),
        "```",
        "",
        "## Modules Python",
        "",
    ]
    for chemin_module, resume in modules[:80]:
        contenu.append("- `%s`%s" % (
            chemin_module, (" : " + resume) if resume else ""
        ))
    if not modules:
        contenu.append("- aucun module Python documente")

    texte = "\n".join(contenu) + "\n"
    resultat = ecrire_fichier(sortie.strip(), texte)
    if resultat.startswith("Erreur"):
        return resultat
    return "SUCCES : documentation ecrite (%d octets). %s" % (
        len(texte.encode("utf-8")), resultat
    )