import os
import threading

from core.continuite import reprendre_si_ia_revenue
from core.demarrage import recuperer_etat_rapide
from core.quotas import restaurer_blocages
from core.reprise import _lire_attente


def mode_hors_ligne():
    """Vrai si l'utilisateur demande explicitement un demarrage sans reseau.

    Pose ``JARVIS_HORS_LIGNE=1`` (ou ``true``/``oui``) pour demarrer Jarvis
    sans aucune tentative vers Supabase : l'etat local est affiche et la
    file de reprise reste intacte.
    """
    valeur = os.environ.get("JARVIS_HORS_LIGNE", "").strip().casefold()
    return valeur in ("1", "true", "oui", "yes", "on")


def _trouver_routeur(jarvis):
    for valeur in getattr(jarvis, "__dict__", {}).values():
        routeur = getattr(valeur, "router", None)
        if routeur is not None:
            return routeur
    return None


def demarrer_memoire(jarvis, attente=10):
    resultat = {}

    # Garde-fou hors ligne : aucune tentative reseau, aucun blocage.
    if mode_hors_ligne():
        try:
            en_attente = len(_lire_attente())
        except Exception:
            en_attente = 0
        print("[Mémoire] hors ligne :", en_attente,
              "point(s) gardé(s) en local.")
        return {"hors_ligne": True, "en_attente": en_attente}

    routeur = _trouver_routeur(jarvis)

    def travail():
        try:
            repris = []
            if routeur is not None:
                restaurer_blocages(routeur)
                repris = reprendre_si_ia_revenue(routeur)
            resultat["repris"] = repris
            resultat["etat"] = recuperer_etat_rapide()
        except Exception:
            resultat["erreur"] = True

    fil = threading.Thread(target=travail, daemon=True)
    fil.start()
    fil.join(attente)
    if fil.is_alive():
        print("[Mémoire] chargement en cours (réseau lent) : "
              "démarrage sans attendre.")
        return
    if resultat.get("erreur") or "etat" not in resultat:
        print("[Mémoire] indisponible pour le moment.")
        return
    etat = resultat["etat"]
    if etat["hors_ligne"]:
        print("[Mémoire] hors ligne :", etat["en_attente"],
              "point(s) gardé(s) en local.")
        return
    for p in etat["projets"]:
        if p["derniere_action"]:
            print("[Mémoire]", p["nom"], ":", p["derniere_action"], "->",
                  p["prochaine_action"] or "-")
    for titre in resultat.get("repris", []):
        print("[Mémoire] tâche reprise (IA revenue) :", titre)
