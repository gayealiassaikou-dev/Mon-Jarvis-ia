"""Outils Python - analyse, diagnostic, execution."""
import os
import re
import ast
import subprocess
import sys

from core.tools_fichiers import (
    _chemin_autorise, _fichier_protege, ecrire_fichier,
)

DOSSIER_AUTORISE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def analyser_erreur_python(traceback):
    """Analyse un traceback et affiche le code autour de l'erreur."""
    import re

    if not isinstance(traceback, str) or not traceback.strip():
        return "Erreur : aucun traceback fourni."

    texte = traceback.strip()
    correspondances = re.findall(
        r'File "([^"]+)", line (\d+)',
        texte
    )
    exception = re.search(
        r"^([A-Za-z_][A-Za-z0-9_.]*):\s*(.*)$",
        texte,
        re.MULTILINE
    )

    if not exception:
        return "Diagnostic incomplet : type d'erreur Python introuvable.\n" + texte[-4000:]

    type_erreur = exception.group(1).split(".")[-1]
    message = exception.group(2).strip()

    explications = {
        "ZeroDivisionError": "Une division a ete effectuee par zero.",
        "NameError": "Une variable ou un nom utilise n'est pas defini.",
        "TypeError": "Une operation a recu un type de donnee incompatible.",
        "IndexError": "Le programme tente d'acceder a un element hors des limites d'une liste ou sequence.",
        "KeyError": "Une cle demandee est absente d'un dictionnaire.",
        "AttributeError": "Un objet ne possede pas l'attribut ou la methode utilisee.",
        "FileNotFoundError": "Un fichier ou dossier demande est introuvable.",
        "ModuleNotFoundError": "Un module Python necessaire est introuvable.",
        "ImportError": "Un element necessaire n'a pas pu etre importe.",
        "ValueError": "Une valeur est incompatible avec l'operation demandee.",
        "PermissionError": "Le programme ne dispose pas des permissions necessaires.",
        "IndentationError": "L'indentation du code Python est incorrecte.",
        "SyntaxError": "Le code contient une erreur de syntaxe."
    }

    lignes = [
        "DIAGNOSTIC PYTHON",
        f"Type : {type_erreur}",
        f"Message : {message or 'Aucun detail fourni.'}",
        f"Cause probable : {explications.get(type_erreur, 'Une exception Python est survenue. Une analyse du code concerne est necessaire.')}"
    ]

    if correspondances:
        fichier_erreur, numero = correspondances[-1]
        numero = int(numero)
        lignes.extend([
            f"Fichier : {fichier_erreur}",
            f"Ligne : {numero}"
        ])

        racine = os.path.realpath(DOSSIER_AUTORISE)
        dossier_travail = os.path.realpath(os.path.join(racine, "espace_travail"))
        chemin_reel = os.path.realpath(fichier_erreur)

        try:
            dans_espace = os.path.commonpath(
                [chemin_reel, dossier_travail]
            ) == dossier_travail
        except ValueError:
            dans_espace = False

        if (
            dans_espace
            and chemin_reel.endswith(".py")
            and _chemin_autorise(chemin_reel)
            and not _fichier_protege(chemin_reel)
            and os.path.isfile(chemin_reel)
        ):
            try:
                with open(chemin_reel, "r", encoding="utf-8") as source:
                    contenu = source.readlines()

                if 1 <= numero <= len(contenu):
                    debut = max(1, numero - 5)
                    fin = min(len(contenu), numero + 5)
                    lignes.append("CONTEXTE DU CODE :")
                    for index in range(debut, fin + 1):
                        marqueur = ">" if index == numero else " "
                        lignes.append(
                            f"{marqueur} {index:4}: {contenu[index - 1].rstrip()}"
                        )
                else:
                    lignes.append("Contexte indisponible : numero de ligne invalide.")
            except (OSError, UnicodeError) as exc:
                lignes.append(f"Contexte indisponible : {exc}")
        else:
            lignes.append(
                "Contexte non lu : fichier hors de l'espace de travail autorise."
            )

    lignes.append(
        "Correction : a determiner en examinant le code et le contexte ci-dessus."
    )
    return "\\n".join(lignes)

def diagnostiquer_code_python(chemin):
    """Analyse la syntaxe Python sans executer le programme."""
    import ast

    if not isinstance(chemin, str) or not chemin.strip():
        return "Erreur : chemin absent."

    complet = os.path.abspath(os.path.join(DOSSIER_AUTORISE, chemin.strip()))
    reel = os.path.realpath(complet)

    if not _chemin_autorise(complet) or not _chemin_autorise(reel):
        return "Erreur : chemin en dehors du projet."

    if _fichier_protege(reel):
        return "Erreur : accès refusé, fichier ou dossier protégé."

    if not reel.endswith(".py") or not os.path.isfile(reel):
        return "Erreur : fichier Python introuvable."

    try:
        with open(reel, "r", encoding="utf-8") as fichier:
            source = fichier.read()
        ast.parse(source, filename=reel)
        compile(source, reel, "exec")
        return f"SUCCES : aucune erreur de syntaxe dans {chemin}."
    except SyntaxError as exc:
        return (
            f"ERREUR DE SYNTAXE : {exc.msg}\n"
            f"Fichier : {chemin}\n"
            f"Ligne : {exc.lineno}\n"
            f"Colonne : {exc.offset}"
        )
    except (OSError, UnicodeError, ValueError) as exc:
        return f"Erreur de diagnostic : {exc}"



def _cible_python_espace_travail(chemin):
    """Valide une cible Python située dans espace_travail."""
    if not isinstance(chemin, str) or not chemin.strip():
        return None, None, "Erreur : chemin absent."

    dossier = os.path.realpath(
        os.path.join(DOSSIER_AUTORISE, "espace_travail")
    )
    complet = os.path.abspath(
        os.path.join(DOSSIER_AUTORISE, chemin.strip())
    )
    reel = os.path.realpath(complet)

    try:
        autorise = (
            os.path.commonpath([complet, dossier]) == dossier
            and os.path.commonpath([reel, dossier]) == dossier
        )
    except ValueError:
        autorise = False

    if not autorise:
        return None, None, "Erreur : fichier hors de espace_travail."

    if not _chemin_autorise(reel) or _fichier_protege(reel):
        return None, None, "Erreur : accès refusé."

    if not reel.endswith(".py") or not os.path.isfile(reel):
        return None, None, "Erreur : fichier Python introuvable."

    relatif = os.path.relpath(reel, DOSSIER_AUTORISE)
    return reel, relatif, None


def corriger_code_python(chemin, ancien_code, nouveau_code):
    """Remplace une occurrence exacte après validation syntaxique."""
    import ast

    reel, relatif, erreur = _cible_python_espace_travail(chemin)
    if erreur:
        return erreur

    if not isinstance(ancien_code, str) or not ancien_code:
        return "Erreur : ancien code absent ou invalide."

    if not isinstance(nouveau_code, str):
        return "Erreur : nouveau code invalide."

    try:
        with open(reel, "r", encoding="utf-8") as fichier:
            source = fichier.read()

        occurrences = source.count(ancien_code)
        if occurrences == 0:
            return "Erreur : ancien code introuvable. Aucune modification."
        if occurrences > 1:
            return f"Erreur : {occurrences} occurrences trouvées. Correction refusée."

        corrige = source.replace(ancien_code, nouveau_code, 1)

        ast.parse(corrige, filename=reel)
        compile(corrige, reel, "exec")

        return ecrire_fichier(relatif, corrige)

    except SyntaxError as exc:
        return (
            f"Correction refusée : erreur de syntaxe à la ligne "
            f"{exc.lineno} : {exc.msg}"
        )
    except (OSError, UnicodeError, ValueError) as exc:
        return f"Erreur pendant la correction : {exc}"


def reparer_syntaxe_python(chemin):
    """Répare uniquement un deux-points manquant sur une ligne reconnue."""
    import ast

    reel, relatif, erreur = _cible_python_espace_travail(chemin)
    if erreur:
        return erreur

    try:
        with open(reel, "r", encoding="utf-8") as fichier:
            source = fichier.read()

        try:
            ast.parse(source, filename=reel)
            compile(source, reel, "exec")
            return "SUCCES : aucune erreur de syntaxe à réparer."
        except SyntaxError as exc:
            if exc.msg != "expected ':'" or not exc.lineno:
                return (
                    f"Réparation impossible : {exc.msg}, "
                    f"ligne {exc.lineno}."
                )
            numero_ligne = exc.lineno

        lignes = source.splitlines(keepends=True)
        index = numero_ligne - 1

        if index < 0 or index >= len(lignes):
            return "Erreur : ligne fautive introuvable."

        ligne = lignes[index]
        contenu = ligne.rstrip("\r\n")
        fin = ligne[len(contenu):]

        motif = (
            r"^\s*(?:async\s+def|def|class|if|elif|else|for|while|"
            r"try|except|finally|with|async\s+with|match|case)\b.*\S$"
        )

        if "#" in contenu or not re.match(motif, contenu):
            return "Réparation refusée : ligne non reconnue avec certitude."

        lignes[index] = contenu + ":" + fin
        corrige = "".join(lignes)

        ast.parse(corrige, filename=reel)
        compile(corrige, reel, "exec")

        resultat = ecrire_fichier(relatif, corrige)
        return "Réparation syntaxique vérifiée. " + resultat

    except SyntaxError as exc:
        return f"Réparation refusée : {exc.msg}, ligne {exc.lineno}."
    except (OSError, UnicodeError, ValueError) as exc:
        return f"Erreur pendant la réparation : {exc}"


def _cible_tests_python(chemin):
    """Valide un fichier de tests sous ``tests/`` ou ``espace_travail/``."""
    if not isinstance(chemin, str) or not chemin.strip():
        return None, "Erreur : chemin de tests absent."

    racine_reelle = os.path.realpath(DOSSIER_AUTORISE)
    reel = os.path.realpath(
        os.path.abspath(os.path.join(DOSSIER_AUTORISE, chemin.strip()))
    )

    autorise = False
    for dossier in (
        os.path.join(racine_reelle, "tests"),
        os.path.join(racine_reelle, "espace_travail"),
    ):
        dossier_reel = os.path.realpath(dossier)
        try:
            if os.path.commonpath([reel, dossier_reel]) == dossier_reel:
                autorise = True
                break
        except ValueError:
            continue

    if not autorise:
        return None, (
            "Erreur : les tests doivent se trouver sous tests/ "
            "ou espace_travail/."
        )

    if _fichier_protege(reel):
        return None, "Erreur : accès refusé, fichier ou dossier protégé."

    if not reel.endswith(".py") or not os.path.isfile(reel):
        return None, "Erreur : fichier de tests Python introuvable."

    return os.path.relpath(reel, racine_reelle), None


def executer_tests_python(chemin=None):
    """Execute pytest sur toute la suite ou sur un fichier de tests precis.

    Sans argument : suite complete du depot (comportement historique).
    Avec ``chemin`` : uniquement ce fichier, sous ``tests/`` ou
    ``espace_travail/``. Aucun test collecte (code 5) est un echec, jamais
    un succes.
    """
    import subprocess
    import sys

    if chemin is not None:
        cible, erreur = _cible_tests_python(chemin)
        if erreur:
            return erreur
        commande = [
            sys.executable, "-m", "pytest", cible, "-q",
            "-p", "no:cacheprovider",
        ]
    else:
        dossier_tests = os.path.join(DOSSIER_AUTORISE, "tests")
        if not os.path.isdir(dossier_tests):
            return "Erreur : le dossier tests est introuvable."
        commande = [sys.executable, "-m", "pytest", "tests/", "-q"]

    try:
        resultat = subprocess.run(
            commande,
            cwd=DOSSIER_AUTORISE,
            capture_output=True,
            text=True,
            timeout=90,
            check=False
        )
    except subprocess.TimeoutExpired:
        return "Erreur : délai maximal de 90 secondes dépassé pendant l'exécution des tests pytest."
    except OSError as exc:
        return f"Erreur lors du lancement de pytest : {exc}"

    sortie = ((resultat.stdout or "") + "\n" + (resultat.stderr or "")).strip()
    sortie = sortie[-12000:]

    if resultat.returncode == 0 and "no tests ran" not in sortie.lower():
        return "SUCCÈS : les tests pytest ont réussi.\n" + sortie

    if resultat.returncode == 5 or "no tests ran" in sortie.lower():
        return (
            "ÉCHEC : aucun test n'a été collecté ni exécuté.\n" + sortie
        )

    return (
        f"ÉCHEC : pytest a retourné le code {resultat.returncode}.\n"
        + sortie
    )

DELAI_MAX_TESTS_NODE_SECONDES = 30


def _sous_dossier(reel, dossier):
    dossier_reel = os.path.realpath(dossier)
    try:
        return os.path.commonpath([reel, dossier_reel]) == dossier_reel
    except ValueError:
        return False


def _dossier_tests_node(chemin):
    """Valide un dossier de tests Node sous tests/ ou espace_travail/."""
    if not isinstance(chemin, str) or not chemin.strip():
        return None, "Erreur : chemin du projet Node absent."

    racine = os.path.realpath(DOSSIER_AUTORISE)
    reel = os.path.realpath(
        os.path.abspath(os.path.join(DOSSIER_AUTORISE, chemin.strip()))
    )

    if not any(
        _sous_dossier(reel, os.path.join(racine, dossier))
        for dossier in ("tests", "espace_travail")
    ):
        return None, (
            "Erreur : les tests Node doivent se trouver sous tests/ "
            "ou espace_travail/."
        )

    if _fichier_protege(reel):
        return None, "Erreur : acces refuse, fichier ou dossier protege."

    if not os.path.isdir(reel):
        return None, "Erreur : dossier de tests Node introuvable."

    return reel, None


def _fichiers_tests_node(dossier):
    """Fichiers de test Node d'un dossier (tests/*.js, *.test.js, *.spec.js)."""
    fichiers = []

    for parcours, sous_dossiers, noms in os.walk(dossier):
        sous_dossiers[:] = [
            nom for nom in sous_dossiers
            if nom not in ("node_modules", ".git", "__pycache__")
        ]
        for nom in noms:
            if not nom.endswith(".js"):
                continue
            chemin = os.path.join(parcours, nom)
            relatif = os.path.relpath(chemin, dossier)
            dans_tests = (os.sep + "tests" + os.sep) in (os.sep + relatif)
            if dans_tests or nom.endswith((".test.js", "_test.js", ".spec.js")):
                fichiers.append(chemin)

    return sorted(fichiers)


def executer_tests_node(chemin=None):
    """Execute les tests Node (node --test) et renvoie le code de sortie.

    ``chemin`` designe un dossier de projet sous ``tests/`` ou
    ``espace_travail/``. Les fichiers sont executes directement par Node
    (aucune dependance a npm). Un dossier sans test est un echec.
    """
    import subprocess

    if chemin is None or not str(chemin).strip():
        chemin = os.path.join("espace_travail", "mini_projet_calculatrice")

    dossier, erreur = _dossier_tests_node(chemin)
    if erreur:
        return erreur

    fichiers = _fichiers_tests_node(dossier)
    if not fichiers:
        return "ECHEC : aucun test Node trouve (exit_code=1)."

    commande = ["node", "--test"] + fichiers

    try:
        resultat = subprocess.run(
            commande,
            cwd=dossier,
            capture_output=True,
            text=True,
            timeout=DELAI_MAX_TESTS_NODE_SECONDES,
            check=False,
        )
    except FileNotFoundError:
        return "Erreur : node est introuvable sur cette machine (exit_code=127)."
    except subprocess.TimeoutExpired:
        return (
            "ECHEC : delai maximal de "
            f"{DELAI_MAX_TESTS_NODE_SECONDES} secondes depasse (exit_code=124)."
        )
    except OSError as exc:
        return f"Erreur lors du lancement de node --test : {exc} (exit_code=1)."

    sortie = ((resultat.stdout or "") + "\n" + (resultat.stderr or "")).strip()
    sortie = sortie[-12000:]
    code = resultat.returncode

    if code == 0:
        return f"SUCCES : tests Node reussis (exit_code=0).\n" + sortie

    return f"ECHEC : node --test a retourne le code {code} (exit_code={code}).\n" + sortie


def executer_programme_python(chemin):
    """Lance un programme Python depuis l'espace de travail."""
    from core.execution_python import executer_programme_python as executer
    return executer(chemin)
