"""Compréhension structurée, sans invention, des demandes de mission.

Ce module exploite le raisonnement local déjà présent. Il ne lance aucune
action et garde les informations absentes comme inconnues explicites.
"""
from core import reasoning


def comprendre(objectif):
    texte = str(objectif or "").strip()
    if not texte:
        return {
            "objectif_principal": "", "objectifs_secondaires": [],
            "contraintes": [], "informations_manquantes": ["objectif"],
            "ambiguite": True, "complexite": "simple", "priorite": "normale",
            "dependances": [], "risques": [], "limites": [],
        }
    try:
        analyse = reasoning.analyser(texte) or {}
    except Exception:
        analyse = {}
    objectifs = analyse.get("objectifs") or []
    if not isinstance(objectifs, list):
        objectifs = []
    objectifs = [str(x).strip() for x in objectifs if str(x).strip()]
    # Keep the user's wording as the source of truth; reasoning only provides
    # candidate decomposition and never supplies guessed details.
    principal = analyse.get("objectif_principal") or (objectifs[0] if objectifs else texte)
    secondaires = objectifs[1:] if objectifs else []
    contraintes = [str(x) for x in (analyse.get("contraintes") or [])]
    for mot in ("sans", "avant", "apres", "après", "uniquement", "maximum", "limite", "ne pas"):
        if mot in texte.casefold():
            if not contraintes:
                contraintes.append(texte[:300])
            break
    verbes_cibles = ("envoie", "supprime", "publie", "publier", "paie", "achete", "achète", "deploie", "déploie")
    ambiguite = any(v in texte.casefold() for v in verbes_cibles) and len(texte.split()) < 5
    clarification = analyse.get("clarification")
    missing = [str(clarification)] if analyse.get("clarification_necessaire") and clarification else (
        ["cible ou portée de l'action"] if ambiguite else []
    )
    return {
        "objectif_principal": principal,
        "objectifs_secondaires": secondaires,
        "contraintes": contraintes,
        "informations_manquantes": missing,
        "ambiguite": bool(ambiguite or analyse.get("clarification_necessaire")),
        "complexite": analyse.get("complexite") or ("complexe" if len(objectifs) > 1 else "simple"),
        "priorite": "normale",
        "dependances": [],
        "risques": [analyse.get("risques")] if analyse.get("risques") else [],
        "limites": [],
        "raisonnement": analyse,
    }
