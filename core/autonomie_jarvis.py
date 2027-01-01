"""Chemin hors ligne explicite vers la chaine autonome supervisee.

Une commande de la forme ``autonome <projet> : <objectif>`` (ou
``mission autonome <projet> : <objectif>``) declenche directement
``core.autonomie`` depuis le flux reel de Jarvis, sans IA et sans reseau.
``autonome <projet> : reprendre`` reprend la mission interrompue.

Garde-fous conserves :

* seul un projet de ``espace_travail/`` est accepte (validation faite par
  ``core.autonomie``) ;
* une operation sensible est refusee sans execution : ce chemin ne fournit
  jamais d'autorisation, aucune mise en attente rejouable n'est creee ;
* le journal de reprise reste hors de ``data/`` et ``memory/``, sous
  ``espace_travail/.autonomie/`` ;
* aucune preuve n'est un texte d'IA : seuls les codes de sortie, les
  fichiers relus et les rapports comptent.
"""
import json
import os
import re

from core import autonomie, chemins

_PREFIXE = re.compile(
    r"^\s*(?:mission\s+)?autonome\s+([A-Za-z0-9_.-]+)\s*:\s*(.+?)\s*$",
    re.IGNORECASE | re.DOTALL,
)

_REPRENDRE = frozenset({"reprendre", "reprends", "reprise"})


def est_commande_autonome(commande):
    """Vrai si la commande demande explicitement une mission autonome."""
    return isinstance(commande, str) and _PREFIXE.match(commande) is not None


def analyser_commande(commande):
    """Retourne ``{'projet', 'objectif'}`` ou ``None`` si ce n'en est pas une."""
    correspondance = _PREFIXE.match(commande or "")
    if not correspondance:
        return None
    return {
        "projet": correspondance.group(1),
        "objectif": correspondance.group(2).strip(),
    }


def chemin_journal(projet):
    """Journal de reprise du projet, dans ``espace_travail/`` uniquement."""
    return os.path.join(
        chemins.dossier_espace_travail(), ".autonomie", "%s.json" % projet
    )


def _objectif_a_reprendre(projet):
    """Objectif enregistre par le journal, sans lire ``data/`` ni ``memory/``."""
    chemin = chemin_journal(projet)
    try:
        with open(chemin, "r", encoding="utf-8") as fichier:
            donnees = json.load(fichier)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(donnees, dict):
        return None
    objectif = donnees.get("objectif")
    return objectif if isinstance(objectif, str) and objectif.strip() else None


def _message_refus(resultat):
    raison = resultat.get("raison") or "operation sensible"
    return (
        "Mission autonome refusee : %s. Aucune execution n'a eu lieu ; "
        "ce chemin hors ligne ne prend jamais de decision a la place d'une "
        "autorisation humaine." % raison
    )


def _message_mission(resultat, projet):
    statut = resultat.get("statut")
    if statut == "autorisation_requise":
        return _message_refus(resultat)

    rapport = "espace_travail/%s/RAPPORT.md" % projet
    if statut == "terminee":
        return (
            "Mission autonome terminee pour le projet %s (hors ligne, sans IA). "
            "Etapes : %s. Rapport : %s. Preuves : %s."
            % (
                projet,
                ", ".join(
                    "%s=%s" % (nom, valeur)
                    for nom, valeur in (resultat.get("etapes") or {}).items()
                ),
                rapport,
                " ; ".join(resultat.get("preuves") or []) or "aucune",
            )
        )

    if statut == "interrompue":
        return (
            "Mission autonome interrompue apres l'etape %s (projet %s). "
            "Reprends avec : autonome %s : reprendre."
            % (resultat.get("etape"), projet, projet)
        )

    raison = resultat.get("raison") or "etape %s en echec" % resultat.get("etape")
    details = resultat.get("details") or {}
    sortie_erreur = details.get("erreur") or details.get("sortie")
    if sortie_erreur:
        raison += "\nErreur Python :\n" + str(sortie_erreur)[:2000]
    return (
        "Mission autonome bloquee pour le projet %s : %s. Rien n'a ete "
        "presente comme termine sans preuve." % (projet, raison)
    )


def executer_commande(commande, routeur=None):
    """Execute la mission autonome demandee et retourne un message lisible.

    ``routeur`` est optionnel : une eventuelle reponse d'IA reste une simple
    ``suggestion_ia`` et n'est jamais une preuve. Aucun appel reseau n'est
    effectue par cette fonction.
    """
    demande = analyser_commande(commande)
    if not demande:
        return (
            "Commande autonome invalide. Forme attendue : "
            "autonome <projet> : <objectif>."
        )

    projet = demande["projet"]
    objectif = demande["objectif"]
    reprendre = objectif.casefold().strip(" .!") in _REPRENDRE

    if reprendre:
        objectif = _objectif_a_reprendre(projet)
        if not objectif:
            return (
                "Aucune mission a reprendre pour le projet %s : le journal "
                "de reprise est absent ou illisible." % projet
            )

    resultat = autonomie.executer_objectif(
        objectif,
        projet,
        routeur=routeur,
        reprendre=reprendre,
        journal=chemin_journal(projet),
    )
    return _message_mission(resultat, projet)
