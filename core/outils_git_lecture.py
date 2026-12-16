"""Outils Git en lecture seule pour Jarvis.

Trois operations seulement, avec des arguments fixes : statut, diff et log.
L'utilisateur ne fournit jamais d'argument Git, donc aucune commande d'ecriture
(commit, push, merge, reset, checkout, clean...) n'est atteignable. Aucune
option ne declenche de reseau (pas de fetch, pas de pull, pas de remote).
"""
import os
import subprocess

from core import tools_fichiers

DELAI_MAX = 15
MAX_LIGNES_SORTIE = 400


class GitIndisponible(Exception):
    """Git absent ou repertoire non versionne."""


def _racine():
    """Trouve la racine Git depuis la racine du projet, sans cwd implicite."""
    candidat = os.path.realpath(tools_fichiers.DOSSIER_AUTORISE)
    try:
        resultat = subprocess.run(
            ["git", "-C", candidat, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=DELAI_MAX, check=False,
        )
        if resultat.returncode == 0 and resultat.stdout.strip():
            return os.path.realpath(resultat.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        pass
    return candidat


def _executer(arguments):
    racine = _racine()
    try:
        resultat_racine = subprocess.run(
            ["git", "-C", racine, "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=DELAI_MAX, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        resultat_racine = None
    if resultat_racine is None or resultat_racine.returncode != 0:
        raise GitIndisponible("aucun depot Git ici")
    commande = ["git", "--no-pager", "-C", racine] + list(arguments)
    try:
        resultat = subprocess.run(
            commande,
            capture_output=True,
            text=True,
            timeout=DELAI_MAX,
            check=False,
            env={
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": os.environ.get("HOME", _racine()),
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_OPTIONAL_LOCKS": "0",
                "LC_ALL": "C",
            },
        )
    except FileNotFoundError:
        raise GitIndisponible("git n'est pas installe")
    except subprocess.TimeoutExpired:
        raise GitIndisponible("git n'a pas repondu dans le delai imparti")
    except OSError as erreur:
        raise GitIndisponible("git indisponible : %s" % erreur)

    sortie = ((resultat.stdout or "") + (resultat.stderr or "")).rstrip()
    lignes = sortie.splitlines()
    if len(lignes) > MAX_LIGNES_SORTIE:
        lignes = lignes[:MAX_LIGNES_SORTIE] + [
            "... sortie tronquee (%d lignes masquees)" % (
                len(sortie.splitlines()) - MAX_LIGNES_SORTIE
            )
        ]
    return resultat.returncode, "\n".join(lignes)


def git_statut():
    """Etat du depot : fichiers modifies et branche courante (lecture seule)."""
    try:
        code, sortie = _executer(["status", "--short", "--branch"])
    except GitIndisponible as erreur:
        return "Erreur : %s." % erreur
    if not sortie:
        sortie = "(arbre de travail propre)"
    return "GIT STATUT (lecture seule)\n%s" % sortie


def git_diff(nombre_lignes=120):
    """Diff des modifications non commitees (lecture seule, sans index)."""
    try:
        nombre = int(nombre_lignes)
    except (TypeError, ValueError):
        return "Erreur : nombre de lignes invalide."
    if nombre < 1 or nombre > 500:
        return "Erreur : nombre de lignes hors limites (1 a 500)."

    try:
        code, sortie = _executer(["diff", "--no-ext-diff", "--stat"])
        code2, detail = _executer(["diff", "--no-ext-diff"])
    except GitIndisponible as erreur:
        return "Erreur : %s." % erreur

    if not sortie and not detail:
        return "GIT DIFF : aucune modification non commitee."
    lignes = detail.splitlines()[:nombre]
    reste = len(detail.splitlines()) - len(lignes)
    texte = "GIT DIFF (lecture seule)\n%s" % sortie
    if lignes:
        texte += "\n\n" + "\n".join(lignes)
        if reste > 0:
            texte += "\n... %d ligne(s) non affichee(s)" % reste
    return texte


def git_log(nombre=10):
    """Derniers commits du depot (lecture seule)."""
    try:
        n = int(nombre)
    except (TypeError, ValueError):
        return "Erreur : nombre de commits invalide."
    if n < 1 or n > 50:
        return "Erreur : nombre de commits hors limites (1 a 50)."

    try:
        code, sortie = _executer(["log", "--oneline", "-n", str(n)])
    except GitIndisponible as erreur:
        return "Erreur : %s." % erreur
    if not sortie:
        return "GIT LOG : aucun commit."
    return "GIT LOG (lecture seule)\n%s" % sortie
