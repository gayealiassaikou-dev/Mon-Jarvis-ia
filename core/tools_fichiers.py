"""Outils fichiers et dossiers."""
import ast
import unicodedata
import os
import difflib
import re
import json
import shutil
import stat

DOSSIER_AUTORISE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Ecriture des outils/agents : strictement l'espace de travail.
# Le reste du depot (core/, agents/, interface/, config/, .env...) reste
# lisible mais n'est jamais modifiable par ecrire_fichier.
def dossier_ecriture():
    """Dossier d'ecriture autorise (calcule a l'appel, pas a l'import).

    Les tests isolent ``DOSSIER_AUTORISE`` vers un sandbox temporaire ;
    le dossier d'ecriture doit donc suivre cette valeur.
    """
    return os.path.realpath(os.path.join(DOSSIER_AUTORISE, "espace_travail"))


def _ecriture_autorisee(chemin):
    """Vrai uniquement pour un chemin reel sous espace_travail/."""
    if not chemin:
        return False
    try:
        dossier = dossier_ecriture()
        reel = os.path.realpath(os.fspath(chemin))
        return os.path.commonpath([reel, dossier]) == dossier
    except (TypeError, ValueError):
        return False


def _chemin_autorise(chemin_complet):
    chemin_reel = os.path.realpath(chemin_complet)
    dossier_reel = os.path.realpath(DOSSIER_AUTORISE)

    try:
        return os.path.commonpath(
            [chemin_reel, dossier_reel]
        ) == dossier_reel
    except ValueError:
        return False

# C3 - Protection des secrets et donnees personnelles.
#
# Ces protections s'appliquent aux outils fichiers (agents, chemin
# deterministe, lecture PDF). Les modules internes (memoire, missions,
# conversations, Supabase) continuent d'acceder directement a leurs fichiers :
# aucune fonction legitime ne passe par lire_fichier/ecrire_fichier.
DOSSIERS_SENSIBLES_RELATIFS = (
    ("memory",),
    ("data",),
    ("backups",),
    (".patches",),
    ("interface", "data"),
)

FICHIERS_PROTEGES = [
    os.path.join(DOSSIER_AUTORISE, ".env"),
    os.path.join(DOSSIER_AUTORISE, ".supabase_session.json"),
    os.path.join(DOSSIER_AUTORISE, ".git"),
]

DOSSIERS_PROTEGES = [
    os.path.join(DOSSIER_AUTORISE, "core"),
    os.path.join(DOSSIER_AUTORISE, ".git"),
] + [
    os.path.join(DOSSIER_AUTORISE, *parties)
    for parties in DOSSIERS_SENSIBLES_RELATIFS
]

# Modeles publics : ils ne contiennent aucun secret et restent lisibles.
MODELES_FICHIERS_EXCLUS = frozenset({
    ".env.example", ".env.sample", ".env.template",
})


def _est_dans(chemin, dossier):
    try:
        return os.path.commonpath([chemin, dossier]) == dossier
    except ValueError:
        return False


def _nom_fichier_sensible(chemin):
    """Detecte les secrets par nom, y compris leurs sauvegardes."""
    nom = os.path.basename(chemin).lower()

    if nom in {".env", ".git"} or nom.startswith(".supabase_session"):
        return True
    if nom.startswith(".env.") and nom not in MODELES_FICHIERS_EXCLUS:
        return True
    for prefixe in ("ai_providers.json", "conversations.db", "memory_index.db"):
        if nom == prefixe or nom.startswith(prefixe):
            return True
    return False


def _dossier_sensible_relatif(chemin, racine):
    """Vrai si le chemin est dans un dossier sensible relatif a la racine."""
    try:
        relatif = os.path.relpath(chemin, racine)
    except ValueError:
        return False

    if relatif in (os.curdir, os.pardir) or relatif.startswith(os.pardir + os.sep):
        return False

    morceaux = tuple(
        partie.lower() for partie in relatif.split(os.sep) if partie
    )
    return any(
        morceaux[:len(sensible)] == sensible
        for sensible in DOSSIERS_SENSIBLES_RELATIFS
    )


def _fichier_protege(chemin_complet):
    """Vrai si le chemin est un secret, une donnee personnelle ou une sauvegarde.

    Le controle utilise le chemin absolu ET le chemin reel : un lien
    symbolique vers un fichier protege est donc refuse, comme un chemin
    contenant '..'.
    """
    if not chemin_complet:
        return False

    candidats = []
    for candidat in (
        os.path.abspath(os.fspath(chemin_complet)),
        os.path.realpath(os.fspath(chemin_complet)),
    ):
        if candidat not in candidats:
            candidats.append(candidat)

    for protege in FICHIERS_PROTEGES:
        chemins_proteges = (
            os.path.abspath(protege),
            os.path.realpath(protege),
        )
        if any(candidat in chemins_proteges for candidat in candidats):
            return True

    for dossier in DOSSIERS_PROTEGES:
        dossier_reel = os.path.realpath(dossier)
        if any(_est_dans(candidat, dossier_reel) for candidat in candidats):
            return True

    racine = os.path.realpath(DOSSIER_AUTORISE)
    for candidat in candidats:
        if _dossier_sensible_relatif(candidat, racine):
            return True
        if _nom_fichier_sensible(candidat):
            return True

    return False


# --- V2 : controle par descripteur (pas seulement par chemin) -------------
#
# Le controle de chemin seul reste sujet a une course (TOCTOU) et ne voit pas
# les liens durs. Les operations sensibles ouvrent donc d'abord un descripteur
# avec O_NOFOLLOW, puis valident le fichier REELLEMENT ouvert (fstat + inode +
# /proc/self/fd). Un lien dur vers un fichier protege est detecte par inode.

_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)


def _drapeaux_ouverture(drapeaux):
    return drapeaux | _O_NOFOLLOW | _O_CLOEXEC


def _chemins_proteges_effectifs():
    """Fichiers proteges, y compris ceux deduits de la racine courante."""
    racine = os.path.realpath(DOSSIER_AUTORISE)
    chemins = {os.path.realpath(os.fspath(p)) for p in FICHIERS_PROTEGES}
    for parties in (
        (".env",),
        (".supabase_session.json",),
        (".git", "config"),
        (".git", "HEAD"),
    ):
        chemins.add(os.path.join(racine, *parties))
    return chemins


def _dossiers_proteges_effectifs():
    """Dossiers proteges, y compris ceux deduits de la racine courante."""
    racine = os.path.realpath(DOSSIER_AUTORISE)
    dossiers = {os.path.realpath(os.fspath(d)) for d in DOSSIERS_PROTEGES}
    dossiers.add(os.path.join(racine, "core"))
    for parties in DOSSIERS_SENSIBLES_RELATIFS:
        dossiers.add(os.path.join(racine, *parties))
    return dossiers


def _inode_protege(st_dev, st_ino, limite=20000):
    """Vrai si (dev, ino) est un fichier protege (cas des liens durs)."""
    for chemin in _chemins_proteges_effectifs():
        try:
            info = os.stat(chemin)
        except OSError:
            continue
        if (info.st_dev, info.st_ino) == (st_dev, st_ino):
            return True

    vus = 0
    for dossier in _dossiers_proteges_effectifs():
        if not os.path.isdir(dossier):
            continue
        for racine, sous_dossiers, fichiers in os.walk(
            dossier, followlinks=False
        ):
            sous_dossiers[:] = [
                nom for nom in sous_dossiers
                if nom not in ("objects", "__pycache__", ".pytest_cache")
            ]
            for nom in fichiers:
                vus += 1
                if vus > limite:
                    return False
                try:
                    info = os.stat(
                        os.path.join(racine, nom), follow_symlinks=False
                    )
                except OSError:
                    continue
                if (info.st_dev, info.st_ino) == (st_dev, st_ino):
                    return True
    return False


def _chemin_du_descripteur(fd):
    try:
        return os.readlink(f"/proc/self/fd/{fd}")
    except OSError:
        return None


def _descripteur_refuse(fd):
    """Valide le fichier reellement ouvert, pas le chemin controle."""
    try:
        info = os.fstat(fd)
    except OSError:
        return True

    if stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
        if _inode_protege(info.st_dev, info.st_ino):
            return True

    chemin = _chemin_du_descripteur(fd)
    if not chemin or chemin.endswith(" (deleted)"):
        return True

    reel = os.path.realpath(chemin)
    if not _chemin_autorise(reel):
        return True
    return _fichier_protege(reel)


def _pre_controler(chemin_complet):
    """Controle rapide avant ouverture.

    Retourne None si le chemin est acceptable, sinon une cle de refus.
    Ce controle ne suffit pas seul : la validation du descripteur reste
    obligatoire apres l'ouverture (course possible entre les deux).
    """
    if not _chemin_autorise(chemin_complet):
        return "hors_projet"
    if _fichier_protege(os.path.realpath(chemin_complet)):
        return "protege"
    return None


def _normaliser_nom_chemin(valeur):
    texte = unicodedata.normalize("NFKD", str(valeur))
    texte = texte.encode("ascii", "ignore").decode("ascii").lower()
    texte = texte.replace("\\", "/")
    mots = []
    for partie in texte.split("/"):
        partie = re.sub(r"^\d+[\s._-]*", "", partie)
        partie = re.sub(r"[_\-.]+", " ", partie)
        mots.extend(re.findall(r"[a-z0-9]+", partie))
    stop = {"de", "du", "des", "la", "le", "les", "un", "une", "d", "l", "a", "au", "aux", "et"}
    return " ".join(m for m in mots if m not in stop)


def _chercher_dossiers_similaires(dossier, limite=5):
    """Recherche des chemins proches, fichiers compris, dans le projet autorisé."""
    cible = _normaliser_nom_chemin(dossier)
    if not cible:
        return []

    exclusions = {
        ".git", ".patches", ".venv", "venv", "env", "node_modules",
        "__pycache__", ".pytest_cache"
    }
    resultats = []

    for racine, sous_dossiers, fichiers in os.walk(
        DOSSIER_AUTORISE, topdown=True, followlinks=False
    ):
        sous_dossiers[:] = [
            nom for nom in sous_dossiers
            if nom not in exclusions
            and _chemin_autorise(os.path.realpath(os.path.join(racine, nom)))
            and not _fichier_protege(os.path.realpath(os.path.join(racine, nom)))
        ]

        for nom in sous_dossiers + fichiers:
            chemin = os.path.join(racine, nom)
            reel = os.path.realpath(chemin)
            if not _chemin_autorise(reel) or _fichier_protege(reel):
                continue

            relatif = os.path.relpath(chemin, DOSSIER_AUTORISE)
            base = os.path.splitext(nom)[0] if os.path.isfile(chemin) else nom
            nom_normalise = _normaliser_nom_chemin(base)
            chemin_normalise = _normaliser_nom_chemin(
                os.path.splitext(relatif)[0] if os.path.isfile(chemin) else relatif
            )

            candidats = [x for x in (nom_normalise, chemin_normalise) if x]
            if not candidats:
                continue

            score = max(
                difflib.SequenceMatcher(None, cible, candidat).ratio()
                for candidat in candidats
            )

            mots_cible = cible.split()
            mots_nom = nom_normalise.split()
            if mots_cible and mots_nom:
                correspondance = sum(
                    1.0 if mot in mots_nom else max(
                        difflib.SequenceMatcher(None, mot, autre).ratio()
                        for autre in mots_nom
                    )
                    for mot in mots_cible
                ) / len(mots_cible)
                score = max(score, correspondance)

            if score >= 0.50:
                resultats.append((score, relatif))

    resultats.sort(key=lambda item: (-item[0], item[1].lower()))
    return [chemin for _, chemin in resultats[:limite]]

def creer_parent_manquant_pour_ecriture(chemin):
    """Cree un seul dossier parent manquant dans le projet autorise."""
    if not isinstance(chemin, str) or not chemin:
        return False

    chemin_complet = os.path.abspath(
        os.path.join(DOSSIER_AUTORISE, chemin)
    )
    if not _chemin_autorise(chemin_complet):
        return False
    if not _ecriture_autorisee(chemin_complet):
        return False

    chemin_reel = os.path.realpath(chemin_complet)
    if not _chemin_autorise(chemin_reel):
        return False
    if _fichier_protege(chemin_reel):
        return False
    if os.path.exists(chemin_reel):
        return False

    parent = os.path.dirname(chemin_reel)
    if os.path.isdir(parent) or not _chemin_autorise(parent):
        return False

    parent_reel = os.path.realpath(parent)
    if not _chemin_autorise(parent_reel):
        return False
    if _fichier_protege(parent_reel):
        return False

    parent_du_parent = os.path.dirname(parent_reel)
    if not os.path.isdir(parent_du_parent):
        return False
    if not _chemin_autorise(parent_du_parent):
        return False

    try:
        dfd = os.open(
            parent_du_parent,
            _drapeaux_ouverture(os.O_RDONLY | _O_DIRECTORY),
        )
    except OSError:
        return False
    try:
        if _descripteur_refuse(dfd):
            return False
        os.mkdir(os.path.basename(parent_reel), dir_fd=dfd)
        return True
    except OSError:
        return False
    finally:
        os.close(dfd)


def lire_fichier(chemin):
    chemin_complet = os.path.abspath(os.path.join(DOSSIER_AUTORISE, chemin))

    refus = _pre_controler(chemin_complet)
    if refus == "hors_projet":
        return "Erreur : accès refusé en dehors du projet."
    if refus == "protege":
        return "Erreur : accès refusé, fichier ou dossier protégé."

    if not os.path.exists(chemin_complet):
        return f"Erreur : le fichier {chemin} n'existe pas."

    if os.path.isdir(chemin_complet):
        return f"Erreur : {chemin} est un dossier, pas un fichier."

    try:
        fd = os.open(chemin_complet, _drapeaux_ouverture(os.O_RDONLY))
    except OSError as exc:
        if isinstance(exc, FileNotFoundError):
            return f"Erreur : le fichier {chemin} n'existe pas."
        if getattr(exc, "errno", None) == 40:  # ELOOP
            return "Erreur : accès refusé, fichier ou dossier protégé."
        return f"Erreur : impossible de lire {chemin} : {exc}"

    try:
        if _descripteur_refuse(fd):
            return "Erreur : accès refusé, fichier ou dossier protégé."
        try:
            with os.fdopen(fd, "r", encoding="utf-8") as fichier:
                fd = -1
                return fichier.read()
        except UnicodeError as exc:
            return f"Erreur : impossible de lire {chemin} : {exc}"
    finally:
        if fd != -1:
            os.close(fd)

def _erreur_syntaxe_python(chemin, contenu):
    """Refuse d'ecrire un fichier .py dont le contenu n'est pas du Python.

    Une description de tache recopiee comme contenu n'est pas du code :
    elle doit etre refusee avant toute ecriture, jamais stockee puis
    presentee comme un succes.
    """
    chemin_normalise = str(chemin or "").replace("\\", "/").lower()
    if not chemin_normalise.endswith(".py"):
        return None
    try:
        ast.parse(contenu, filename=str(chemin))
    except SyntaxError as exc:
        return (
            f"Erreur : contenu Python invalide pour {chemin} "
            f"(ligne {exc.lineno}) : {exc.msg}. "
            "Le contenu doit etre le code Python reel, "
            "pas la description de la tache."
        )
    return None


def ecrire_fichier(chemin, contenu):
    chemin_complet = os.path.abspath(os.path.join(DOSSIER_AUTORISE, chemin))

    refus = _pre_controler(chemin_complet)
    if refus == "hors_projet":
        return "Erreur : accès refusé en dehors du projet."
    if refus == "protege":
        return f"Erreur : {chemin} est un fichier protege, modification refusee."

    if not _ecriture_autorisee(chemin_complet):
        return (
            "Erreur : ecriture refusee hors de espace_travail/ "
            f"({chemin})."
        )

    chemin_reel = os.path.realpath(chemin_complet)
    dossier_parent = os.path.dirname(chemin_reel)
    if not os.path.isdir(dossier_parent):
        return f"Erreur : le dossier parent de {chemin} n'existe pas. Creez d'abord le dossier cible."

    if os.path.isdir(chemin_reel):
        return f"Erreur : {chemin} est un dossier, pas un fichier."

    if not isinstance(contenu, str):
        return "Erreur : le contenu du fichier doit être du texte."

    erreur_syntaxe = _erreur_syntaxe_python(chemin, contenu)
    if erreur_syntaxe:
        return erreur_syntaxe

    # Une modification n'est autorisee que si sa sauvegarde a ete creee.
    try:
        from core.sauvegardes import (
            sauvegarder_avant_ecriture, est_une_sauvegarde,
        )
        existant_a_sauvegarder = (
            os.path.isfile(chemin_reel)
            and not est_une_sauvegarde(chemin_reel, DOSSIER_AUTORISE)
        )
        copie = sauvegarder_avant_ecriture(chemin_reel, DOSSIER_AUTORISE)
        if existant_a_sauvegarder and not copie:
            return f"Erreur : sauvegarde préalable impossible pour {chemin}; modification annulée."
    except Exception:
        if os.path.isfile(chemin_reel):
            return f"Erreur : sauvegarde préalable impossible pour {chemin}; modification annulée."

    try:
        fd = os.open(chemin_reel, _drapeaux_ouverture(os.O_RDWR))
    except FileNotFoundError:
        try:
            fd = os.open(
                chemin_reel,
                _drapeaux_ouverture(os.O_RDWR | os.O_CREAT | os.O_EXCL),
                0o666,
            )
        except OSError as exc:
            return f"Erreur : impossible d'écrire ou de vérifier {chemin} : {exc}"
    except OSError as exc:
        return f"Erreur : impossible d'écrire ou de vérifier {chemin} : {exc}"

    try:
        if _descripteur_refuse(fd):
            return f"Erreur : {chemin} est un fichier protege, modification refusee."
        try:
            with os.fdopen(fd, "r+", encoding="utf-8") as f:
                fd = -1
                f.seek(0)
                f.truncate(0)
                f.write(contenu)
                f.flush()
                f.seek(0)
                if f.read() != contenu:
                    return f"Erreur : vérification échouée après écriture de {chemin}."
        except (OSError, UnicodeError) as exc:
            return f"Erreur : impossible d'écrire ou de vérifier {chemin} : {exc}"
    finally:
        if fd != -1:
            os.close(fd)

    return f"Fichier {chemin} écrit et vérifié avec succès."

def supprimer_fichier(chemin):
    chemin_complet = os.path.abspath(os.path.join(DOSSIER_AUTORISE, chemin))
    chemin_reel = os.path.realpath(chemin_complet)

    refus = _pre_controler(chemin_complet)
    if refus == "hors_projet" or not _chemin_autorise(chemin_reel):
        return "Erreur : accès refusé en dehors du projet."
    if os.path.islink(chemin_complet):
        return "Erreur : la suppression d'un lien symbolique est refusée."
    if refus == "protege" or _fichier_protege(chemin_complet):
        return f"Erreur : {chemin} est un fichier protege, suppression refusee."

    dossier_parent = os.path.dirname(chemin_complet)
    nom = os.path.basename(chemin_complet)

    try:
        dfd = os.open(
            dossier_parent,
            _drapeaux_ouverture(os.O_RDONLY | _O_DIRECTORY),
        )
    except OSError:
        return f"Erreur : le fichier {chemin} n'existe pas, rien a supprimer."

    try:
        if _descripteur_refuse(dfd):
            return f"Erreur : {chemin} est un fichier protege, suppression refusee."
        try:
            info = os.stat(nom, dir_fd=dfd, follow_symlinks=False)
        except FileNotFoundError:
            return f"Erreur : le fichier {chemin} n'existe pas, rien a supprimer."
        if stat.S_ISLNK(info.st_mode):
            return "Erreur : la suppression d'un lien symbolique est refusée."
        if info.st_nlink > 1 and _inode_protege(info.st_dev, info.st_ino):
            return f"Erreur : {chemin} est un fichier protege, suppression refusee."
        if stat.S_ISDIR(info.st_mode):
            return f"Erreur : {chemin} est un dossier, pas un fichier."
        os.unlink(nom, dir_fd=dfd)
    except OSError as exc:
        return f"Erreur : impossible de supprimer {chemin} : {exc}"
    finally:
        os.close(dfd)

    return f"Fichier {chemin} supprime avec succes."



def supprimer_dossier(chemin):
    """Supprime un dossier du projet après validation des protections."""
    if not isinstance(chemin, str) or not chemin.strip():
        return "Erreur : chemin du dossier absent."

    chemin = chemin.strip()
    chemin_complet = os.path.abspath(
        os.path.join(DOSSIER_AUTORISE, chemin)
    )
    chemin_reel = os.path.realpath(chemin_complet)
    racine_reelle = os.path.realpath(DOSSIER_AUTORISE)

    if not _chemin_autorise(chemin_complet):
        return "Erreur : accès refusé en dehors du projet."

    if chemin_reel == racine_reelle:
        return "Erreur : la racine du projet ne peut pas être supprimée."

    chemin_relatif = os.path.relpath(chemin_complet, DOSSIER_AUTORISE)
    chemin_verifie = DOSSIER_AUTORISE

    for composant in chemin_relatif.split(os.sep):
        if composant in ("", "."):
            continue
        chemin_verifie = os.path.join(chemin_verifie, composant)
        if os.path.islink(chemin_verifie):
            return "Erreur : les chemins contenant un lien symbolique ne peuvent pas être supprimés."


    if _fichier_protege(chemin_reel):
        return f"Erreur : {chemin} est un chemin protégé."

    if not os.path.exists(chemin_reel):
        return f"Erreur : le dossier {chemin} n'existe pas."

    if not os.path.isdir(chemin_reel):
        return f"Erreur : {chemin} n'est pas un dossier."

    try:
        shutil.rmtree(chemin_reel)
        return f"Dossier {chemin} supprimé avec succès."
    except OSError as exc:
        return f"Erreur : impossible de supprimer le dossier {chemin} : {exc}"

def lister_fichiers_original_en_ligne(dossier="."):
    chemin_complet = os.path.abspath(os.path.join(DOSSIER_AUTORISE, dossier))

    if not _chemin_autorise(chemin_complet):
        return "Erreur : accès refusé en dehors du projet."

    chemin_reel = os.path.realpath(chemin_complet)

    if _fichier_protege(chemin_reel):
        return "Erreur : accès refusé, dossier protégé."

    if not os.path.exists(chemin_reel):
        suggestions = _chercher_dossiers_similaires(dossier)
        if suggestions:
            liste = "\n".join(f"- {x}" for x in suggestions)
            return (
                f"Aucun dossier exact nommé '{dossier}' n'existe. "
                f"Chemins proches trouvés (fichiers et dossiers) :\n{liste}\n"
                "Vérifie le chemin proposé avant de réessayer. "
                "Aucun fichier ni dossier n'a été ouvert automatiquement."
            )
        return f"Erreur : le dossier {dossier} n'existe pas et aucun dossier proche n'a été trouvé."

    if not os.path.isdir(chemin_reel):
        return f"Erreur : {dossier} n'est pas un dossier."

    elements = [
        nom for nom in os.listdir(chemin_reel)
        if not _fichier_protege(os.path.join(chemin_reel, nom))
    ]

    if not elements:
        return f"Le dossier {dossier} est vide ou ne contient aucun element accessible."

    return "\n".join(sorted(elements))


import functools as _ft
@_ft.wraps(lister_fichiers_original_en_ligne)
def lister_fichiers(*args, **kwargs):
    r = lister_fichiers_original_en_ligne(*args, **kwargs)
    if isinstance(r, str):
        return '[Contenu des fichiers du serveur de Sam Sarr, PAS du depot GitHub]\n' + r
    return r

def _creer_arborescence_controlee(chemin_reel):
    """Cree le dossier et ses parents via dir_fd, sans suivre de lien."""
    racine = os.path.realpath(DOSSIER_AUTORISE)
    relatif = os.path.relpath(chemin_reel, racine)
    if relatif.startswith(os.pardir + os.sep) or relatif == os.pardir:
        return False

    parties = [
        partie for partie in relatif.split(os.sep)
        if partie not in ("", os.curdir)
    ]
    if not parties:
        return True

    try:
        dfd = os.open(
            racine, _drapeaux_ouverture(os.O_RDONLY | _O_DIRECTORY)
        )
    except OSError:
        return False

    try:
        for partie in parties:
            try:
                nfd = os.open(
                    partie,
                    _drapeaux_ouverture(os.O_RDONLY | _O_DIRECTORY),
                    dir_fd=dfd,
                )
            except FileNotFoundError:
                os.mkdir(partie, 0o777, dir_fd=dfd)
                nfd = os.open(
                    partie,
                    _drapeaux_ouverture(os.O_RDONLY | _O_DIRECTORY),
                    dir_fd=dfd,
                )
            if _descripteur_refuse(nfd):
                os.close(nfd)
                return False
            os.close(dfd)
            dfd = nfd
        return True
    except OSError:
        return False
    finally:
        os.close(dfd)


def creer_dossier(chemin):
    chemin_complet = os.path.abspath(os.path.join(DOSSIER_AUTORISE, chemin))

    refus = _pre_controler(chemin_complet)
    if refus == "hors_projet":
        return "Erreur : accès refusé en dehors du projet."
    if refus == "protege":
        return "Erreur : création refusée dans un dossier protégé."

    chemin_reel = os.path.realpath(chemin_complet)

    if os.path.exists(chemin_reel):
        return f"Le dossier {chemin} existe deja."

    if not _creer_arborescence_controlee(chemin_reel):
        return "Erreur : création refusée dans un dossier protégé."

    return f"Dossier {chemin} cree avec succes."

# rechercher_web deplace dans core/tools_web.py
from core.tools_web import rechercher_web  # noqa: F401

# Outils GitHub deplaces dans core/tools_github.py
from core.tools_github import (  # noqa: F401
    _headers_github, _interpreter_erreur_github,
    github_creer_repo_original_en_ligne, github_creer_repo,
    github_lister_repos_original_en_ligne, github_lister_repos,
    _github_resoudre_repo, _github_entetes, _github_message_erreur,
    github_lire_fichier_original_en_ligne, github_lire_fichier,
    github_ecrire_fichier_original_en_ligne, github_ecrire_fichier,
)

# Outils projets/taches deplaces dans core/tools_projets.py
from core.tools_projets import (  # noqa: F401
    CHEMIN_DONNEES, CHEMIN_PROJET_ACTIF,
    _charger_donnees, _sauvegarder_donnees,
    lire_etat_projets_taches, creer_projet, ajouter_tache,
    lister_projets, definir_projet_actif, _obtenir_nom_projet_actif,
    obtenir_projet_actif, lister_taches,
    terminer_tache, supprimer_tache, supprimer_projet, modifier_statut_projet,
)

