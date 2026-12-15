"""Sauvegarde automatique d'un fichier avant sa modification par Jarvis.

Les copies sont rangees sous ``espace_travail/.sauvegardes/<horodatage>/`` avec
le chemin relatif du fichier d'origine. Ce dossier est ignore par les outils
d'analyse et n'est jamais sauvegarde a son tour.

La sauvegarde est best-effort : une copie impossible ne doit jamais empecher
une ecriture deja validee par les protections de ``core.tools_fichiers``, mais
elle est toujours signalée a l'appelant.
"""
import os
import shutil
import time
import tempfile

NOM_DOSSIER_SAUVEGARDES = ".sauvegardes"
MAX_COPIES_CONSERVEES = 20


def dossier_sauvegardes(racine):
    return os.path.join(racine, "espace_travail", NOM_DOSSIER_SAUVEGARDES)


def est_une_sauvegarde(chemin, racine):
    """Vrai si le chemin est deja dans le dossier de sauvegardes."""
    try:
        dossier = os.path.realpath(dossier_sauvegardes(racine))
        return os.path.commonpath(
            [os.path.realpath(chemin), dossier]
        ) == dossier
    except ValueError:
        return False


def _nom_horodate():
    return time.strftime("%Y%m%d-%H%M%S") + "-%06d" % (
        int(time.time() * 1_000_000) % 1_000_000
    )


def sauvegarder_avant_ecriture(chemin, racine):
    """Copie ``chemin`` s'il existe deja. Retourne le chemin de la copie.

    Retourne ``None`` si le fichier n'existe pas encore (creation : rien a
    sauvegarder) ou si la copie echoue.
    """
    if not os.path.isfile(chemin):
        return None
    if est_une_sauvegarde(chemin, racine):
        return None

    horodatage = _nom_horodate()
    dossier = os.path.join(dossier_sauvegardes(racine), horodatage)
    try:
        relatif = os.path.relpath(
            os.path.realpath(chemin), os.path.realpath(racine)
        )
    except ValueError:
        relatif = os.path.basename(chemin)
    if relatif.startswith(os.pardir):
        relatif = os.path.basename(chemin)

    destination = os.path.join(dossier, relatif)
    temporaire = None
    try:
        os.makedirs(os.path.dirname(destination), exist_ok=True)
        fd, temporaire = tempfile.mkstemp(prefix=".backup-", dir=os.path.dirname(destination))
        os.close(fd)
        shutil.copy2(chemin, temporaire)
        with open(temporaire, "rb") as copie:
            os.fsync(copie.fileno())
        os.replace(temporaire, destination)
    except OSError:
        return None
    finally:
        if temporaire and os.path.exists(temporaire):
            os.unlink(temporaire)

    _purger(racine)
    return destination


def _purger(racine):
    """Garde les dernieres copies, supprime seulement les plus anciennes."""
    dossier = dossier_sauvegardes(racine)
    try:
        entrees = sorted(
            (nom for nom in os.listdir(dossier)
             if os.path.isdir(os.path.join(dossier, nom))),
            reverse=True,
        )
    except OSError:
        return
    for nom in entrees[MAX_COPIES_CONSERVEES:]:
        shutil.rmtree(os.path.join(dossier, nom), ignore_errors=True)


def lister_sauvegardes(racine, limite=10):
    """Liste les sauvegardes les plus recentes (lecture seule)."""
    dossier = dossier_sauvegardes(racine)
    try:
        entrees = sorted(
            (nom for nom in os.listdir(dossier)
             if os.path.isdir(os.path.join(dossier, nom))),
            reverse=True,
        )
    except OSError:
        return []
    return entrees[:limite]
