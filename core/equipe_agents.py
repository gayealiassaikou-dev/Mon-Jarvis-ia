"""Equipe d'agents : distribution par competence, partage controle, validation.

Repond aux objectifs de la phase 4 qui n'etaient pas couverts :

* distribuer les taches selon les competences (deterministe, sans IA) ;
* partager des resultats entre agents uniquement quand c'est autorise ;
* controler les resultats avant validation (une reponse d'agent n'est jamais
  une preuve suffisante).

Tout est local : aucun appel reseau, aucun appel LLM, aucune donnee reecrite.
Les permissions viennent de ``core.agent_permissions`` : un agent ne recoit
jamais une tache pour laquelle il n'a pas les outils necessaires.
"""
from core.agent_permissions import PERMISSIONS_AGENTS, obtenir_outils_autorises

AGENT_DIRECTEUR = "00_directeur_ia"
AGENT_DEVELOPPEUR = "01_developpeur"
AGENT_RECHERCHE = "03_recherche"
AGENT_ARCHITECTE = "05_architecte_ia"
AGENT_MEMOIRE = "06_memoire_ia"
AGENT_TESTEUR = "08_testeur_ia"
AGENT_SECURITE = "09_securite_ia"
AGENT_DOCUMENTATION = "12_documentation_ia"

# competence -> (agent de reference, mots-cles declencheurs, outils attendus)
COMPETENCES = {
    "developpement": (
        AGENT_DEVELOPPEUR,
        ("code", "coder", "implemente", "corrige", "bug", "fonction", "module",
         "script", "refactor", "ecrire", "fichier", "python"),
        ("ecrire_fichier",),
    ),
    "tests": (
        AGENT_TESTEUR,
        ("test", "tests", "pytest", "verifie", "verifier", "regression",
         "execution", "lance les tests"),
        ("executer_tests_python",),
    ),
    "recherche": (
        AGENT_RECHERCHE,
        ("cherche", "recherche", "compare", "source", "documentation externe",
         "web", "actualite"),
        ("rechercher_web",),
    ),
    "analyse": (
        AGENT_ARCHITECTE,
        ("analyse", "architecture", "dependance", "dependances", "structure",
         "conception", "plan technique"),
        ("analyser_projet",),
    ),
    "securite": (
        AGENT_SECURITE,
        ("securite", "secret", "cle", "permission", "permissions", "risque",
         "faille", "vulnerabilite"),
        ("lire_fichier",),
    ),
    "documentation": (
        AGENT_DOCUMENTATION,
        ("documente", "documentation", "doc", "readme", "guide", "explique",
         "resume", "rapport"),
        ("generer_documentation",),
    ),
    "memoire": (
        AGENT_MEMOIRE,
        ("memoire", "souvenir", "retenir", "memorise", "preference"),
        ("memoriser_info",),
    ),
    "coordination": (
        AGENT_DIRECTEUR,
        ("coordonne", "orchestre", "planifie", "organise", "priorise"),
        (),
    ),
}


def competences_disponibles():
    return tuple(COMPETENCES)


def _sans_accents(texte):
    import unicodedata

    texte = unicodedata.normalize("NFD", str(texte or "").casefold())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")


def _score(objectif, mots_cles):
    texte = _sans_accents(objectif)
    return sum(1 for mot in mots_cles if mot in texte)


def choisir_competence(objectif):
    """Competence la plus probable pour un objectif (ou None)."""
    if not isinstance(objectif, str) or not objectif.strip():
        return None
    meilleure = None
    meilleur_score = 0
    for competence, (_agent, mots_cles, _outils) in COMPETENCES.items():
        score = _score(objectif, mots_cles)
        if score > meilleur_score:
            meilleure, meilleur_score = competence, score
    return meilleure


def attribuer_tache(objectif, competence=None, agents_disponibles=None):
    """Attribue une tache a l'agent dont la competence correspond.

    Retourne ``{"objectif", "competence", "agent", "outils", "ok", "raison"}``.
    Aucun agent n'est choisi si la tache est vide ou hors competences connues.
    """
    if not isinstance(objectif, str) or not objectif.strip():
        return {
            "objectif": objectif, "competence": None, "agent": None,
            "outils": [], "ok": False, "raison": "objectif vide",
        }

    competence = competence or choisir_competence(objectif)
    if competence is None:
        return {
            "objectif": objectif.strip(), "competence": None, "agent": None,
            "outils": [], "ok": False,
            "raison": "aucune competence identifiee",
        }

    if competence not in COMPETENCES:
        return {
            "objectif": objectif.strip(), "competence": competence,
            "agent": None, "outils": [], "ok": False,
            "raison": "competence inconnue",
        }

    agent, _mots, outils_attendus = COMPETENCES[competence]
    if agent not in PERMISSIONS_AGENTS:
        return {
            "objectif": objectif.strip(), "competence": competence,
            "agent": None, "outils": [], "ok": False,
            "raison": "agent inconnu",
        }

    if agents_disponibles is not None and agent not in agents_disponibles:
        return {
            "objectif": objectif.strip(), "competence": competence,
            "agent": None, "outils": [], "ok": False,
            "raison": "agent indisponible",
        }

    autorises = obtenir_outils_autorises(agent)
    manquants = [outil for outil in outils_attendus if outil not in autorises]
    if manquants:
        return {
            "objectif": objectif.strip(), "competence": competence,
            "agent": agent, "outils": [], "ok": False,
            "raison": "outils manquants : " + ", ".join(manquants),
        }

    return {
        "objectif": objectif.strip(), "competence": competence,
        "agent": agent,
        "outils": [o for o in outils_attendus if o in autorises],
        "ok": True, "raison": "competence : " + competence,
    }


def distribuer(taches, agents_disponibles=None):
    """Distribue une liste de taches ; les taches inattribuables sont signalees.

    Retourne ``{"attribuees": [...], "refusees": [...], "ok": bool}``.
    """
    if not isinstance(taches, (list, tuple)):
        raise ValueError("Les taches doivent etre une liste.")

    attribuees, refusees = [], []
    for tache in taches:
        objectif = tache.get("objectif") if isinstance(tache, dict) else tache
        competence = tache.get("competence") if isinstance(tache, dict) else None
        resultat = attribuer_tache(objectif, competence, agents_disponibles)
        if resultat["ok"]:
            if isinstance(tache, dict):
                resultat = dict(tache, **resultat)
            attribuees.append(resultat)
        else:
            refusees.append(resultat)

    return {
        "attribuees": attribuees,
        "refusees": refusees,
        "ok": bool(attribuees) and not refusees,
    }


def partager_resultats(
    agent_source, agent_cible, resultats, autorisation=False, motif=""
):
    """Partage des resultats d'un agent vers un autre, si autorise.

    Sans ``autorisation=True`` explicite, rien n'est transmis : c'est le
    comportement par defaut, et il ne doit pas etre contournable par un agent.
    """
    if agent_source not in PERMISSIONS_AGENTS:
        return {"ok": False, "raison": "agent source inconnu", "resultats": []}
    if agent_cible not in PERMISSIONS_AGENTS:
        return {"ok": False, "raison": "agent cible inconnu", "resultats": []}
    if agent_source == agent_cible:
        return {
            "ok": False, "raison": "partage inutile (meme agent)",
            "resultats": [],
        }
    if autorisation is not True:
        return {
            "ok": False,
            "raison": "partage non autorise : aucune transmission",
            "resultats": [],
        }
    if not isinstance(resultats, (list, tuple)) or not resultats:
        return {"ok": False, "raison": "aucun resultat a partager", "resultats": []}

    propres = []
    for resultat in resultats:
        if not isinstance(resultat, str) or not resultat.strip():
            return {
                "ok": False,
                "raison": "resultat vide ou invalide refuse",
                "resultats": [],
            }
        propres.append(resultat.strip())

    return {
        "ok": True,
        "raison": "partage autorise" + ((" : " + motif) if motif else ""),
        "source": agent_source,
        "cible": agent_cible,
        "resultats": propres,
    }


def controler_resultat(tache, resultat, preuves=None, verificateur=None):
    """Controle un resultat d'agent avant validation.

    Une reponse textuelle d'agent n'est jamais une preuve : il faut au moins
    une preuve non vide (fichier existant ou sortie d'outil reelle), et le
    verificateur eventuel doit la confirmer.
    """
    preuves = [p for p in (preuves or []) if isinstance(p, str) and p.strip()]

    if not isinstance(resultat, str) or not resultat.strip():
        return {
            "valide": False, "raison": "resultat vide", "preuves": preuves,
        }
    if not preuves:
        return {
            "valide": False,
            "raison": "aucune preuve : un texte d'agent ne suffit pas",
            "preuves": [],
        }

    if verificateur is not None:
        try:
            verification = verificateur()
        except Exception as erreur:
            return {
                "valide": False,
                "raison": "verification impossible : %s" % erreur,
                "preuves": preuves,
            }
        if isinstance(verification, dict):
            if verification.get("verifie") is False:
                return {
                    "valide": False,
                    "raison": "verification en echec : %s"
                    % verification.get("details", ""),
                    "preuves": preuves,
                }
            if verification.get("verifie") is not True:
                return {
                    "valide": False,
                    "raison": "verification non concluante",
                    "preuves": preuves,
                }

    return {
        "valide": True, "raison": "resultat et preuve concordants",
        "preuves": preuves, "tache": tache,
    }


def controler_resultats(resultats, verificateur=None):
    """Controle une liste de resultats de taches avant livraison."""
    valides, refuses = [], []
    for entree in resultats or []:
        if not isinstance(entree, dict):
            refuses.append({
                "valide": False, "raison": "entree invalide",
                "tache": entree, "preuves": [],
            })
            continue
        controle = controler_resultat(
            entree.get("tache"), entree.get("resultat"),
            entree.get("preuves"), verificateur,
        )
        if controle["valide"]:
            valides.append(dict(entree, **controle))
        else:
            refuses.append(dict(entree, **controle))

    return {
        "valide": bool(valides) and not refuses,
        "valides": valides,
        "refuses": refuses,
    }