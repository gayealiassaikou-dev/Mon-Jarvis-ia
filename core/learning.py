"""Boucle d'apprentissage : memorise les erreurs et solutions."""
import json
import os
import re
import tempfile
import fcntl
import functools
from datetime import datetime

from core import chemins

CHEMIN = chemins.chemin_apprentissages()


def _verrouille(fonction):
    @functools.wraps(fonction)
    def enveloppe(*args, **kwargs):
        os.makedirs(os.path.dirname(CHEMIN), exist_ok=True)
        with open(CHEMIN + ".lock", "a+b") as verrou:
            fcntl.flock(verrou.fileno(), fcntl.LOCK_EX)
            try: return fonction(*args, **kwargs)
            finally: fcntl.flock(verrou.fileno(), fcntl.LOCK_UN)
    return enveloppe


def _charger():
    if not os.path.exists(CHEMIN):
        return {"echecs": [], "solutions": []}
    try:
        with open(CHEMIN, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        sauvegarde = CHEMIN + ".bak"
        try:
            with open(sauvegarde, "r", encoding="utf-8") as f:
                donnees = json.load(f)
            if not isinstance(donnees, dict) or not all(isinstance(donnees.get(k), list) for k in ("echecs", "solutions")):
                raise ValueError("format sauvegarde invalide")
            return donnees
        except Exception as erreur:
            raise ValueError("Fichier apprentissage illisible; donnees conservees") from exc


def _sauvegarder(d):
    os.makedirs(os.path.dirname(CHEMIN), exist_ok=True)
    os.makedirs(os.path.dirname(CHEMIN), exist_ok=True)
    fd, temporaire = tempfile.mkstemp(prefix=".apprentissage-", dir=os.path.dirname(CHEMIN))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2, ensure_ascii=False)
            f.flush(); os.fsync(f.fileno())
        if os.path.exists(CHEMIN):
            import shutil
            shutil.copy2(CHEMIN, CHEMIN + ".bak")
        os.replace(temporaire, CHEMIN)
    finally:
        if os.path.exists(temporaire): os.unlink(temporaire)


def _signature(objectif):
    """Signature normalisee pour matcher objectifs similaires."""
    s = re.sub(r"[^\w\s]", " ", str(objectif).lower())
    mots = [m for m in s.split() if len(m) > 3][:5]
    return " ".join(sorted(mots))


@_verrouille
def enregistrer_echec(objectif, erreur, agent=None):
    """Enregistre un echec pour ameliorer les prompts futurs."""
    d = _charger()
    sig = _signature(objectif)
    # Eviter les doublons recents
    for e in d["echecs"]:
        if e.get("signature") == sig and e.get("erreur") == str(erreur)[:200]:
            e["occurrences"] = e.get("occurrences", 1) + 1
            e["date"] = datetime.now().isoformat(timespec="seconds")
            _sauvegarder(d)
            return e
    echec = {
        "signature": sig,
        "objectif": str(objectif)[:300],
        "erreur": str(erreur)[:200],
        "agent": agent,
        "occurrences": 1,
        "date": datetime.now().isoformat(timespec="seconds"),
    }
    d["echecs"].append(echec)
    # Limiter a 200 echecs
    if len(d["echecs"]) > 200:
        d["echecs"] = d["echecs"][-200:]
    _sauvegarder(d)
    return echec


@_verrouille
def enregistrer_solution(objectif, solution, agent=None):
    """Enregistre une solution qui a marche."""
    d = _charger()
    sig = _signature(objectif)
    sol = {
        "signature": sig,
        "objectif": str(objectif)[:300],
        "solution": str(solution)[:500],
        "agent": agent,
        "date": datetime.now().isoformat(timespec="seconds"),
    }
    d["solutions"].append(sol)
    if len(d["solutions"]) > 100:
        d["solutions"] = d["solutions"][-100:]
    _sauvegarder(d)
    return sol


def conseils_pour(objectif):
    """Retourne un texte avec les erreurs passees + solutions pour un objectif similaire."""
    d = _charger()
    sig = _signature(objectif)
    if not sig:
        return ""
    lignes = []
    # Correspondance exacte (signature identique)
    for e in d["echecs"]:
        if e.get("signature") == sig:
            lignes.append(f"- ECHEC passe ({e.get('occurrences', 1)}x) : {e['erreur']}")
    for s in d["solutions"]:
        if s.get("signature") == sig:
            lignes.append(f"- SOLUTION passee : {s['solution'][:200]}")

    # Correspondance partielle (50% des mots en commun)
    if not lignes and sig:
        mots_cible = set(sig.split())
        for e in d["echecs"]:
            sig_e = e.get("signature", "")
            if not sig_e:
                continue
            mots_e = set(sig_e.split())
            if not mots_e:
                continue
            communs = len(mots_cible & mots_e)
            if communs >= max(2, len(mots_cible) // 2):
                lignes.append(
                    f"- ECHEC similaire ({e.get('occurrences', 1)}x) : {e['erreur']}"
                )

    if not lignes:
        return ""
    return "\n\nAPPRENTISSAGES PASSES (evite ces erreurs) :\n" + "\n".join(lignes[:5])


def etat():
    d = _charger()
    return {
        "echecs": len(d.get("echecs", [])),
        "solutions": len(d.get("solutions", [])),
    }
