"""Raisonnement deterministe de Sam Sarr (Phase 1, etapes 2 et 3).

Ce module analyse une demande AVANT la decision : objectif principal,
objectifs multiples, contraintes, informations manquantes, complexite,
risques, strategie, verifications attendues et revision de strategie.

Regles de conception :

* aucun appel LLM, aucun acces reseau, aucun effet de bord ;
* aucune permission supplementaire : ce module ne fait que proposer ;
* le raisonnement reste proportionne : une demande simple produit une
  analyse courte, une demande complexe une analyse structuree ;
* aucune boucle : chaque fonction termine sur une liste bornee.

Le gabarit fonctionnel vient de ``partenaire/brain/reasoning.md``
(comprendre, analyser, generer, planifier, verifier), transpose en code
testable et integre au moteur de decision existant.
"""
import re
import unicodedata

MAX_OBJECTIFS = 5
MAX_ETAPES = 5
MAX_FORMAT = 1400
MAX_CONTRAINTES = 5

# ---------------------------------------------------------------------------
# Vocabulaire
# ---------------------------------------------------------------------------

# Formes imperatives / infinitives courantes (texte normalise, sans accents).
IMPERATIFS = frozenset({
    "active", "activer", "ajoute", "ajouter", "allume", "allumer",
    "ameliore", "ameliorer", "analyse", "analyser", "arrange", "arranger",
    "augmente", "augmenter", "baisse", "baisser", "cherche", "chercher",
    "clean", "cleanup", "clone", "cloner", "commit", "commiter",
    "compare", "comparer",
    "configure", "configurer", "construis", "construire", "continue",
    "continuer", "corrige", "corriger", "cree", "creer", "decompose",
    "decomposer", "delete", "deplace", "deplacer", "deploie", "deployer",
    "desactive", "desactiver", "desinstalle", "detruis", "detruire",
    "developpe", "developper", "donne", "donner", "ecrase", "ecraser",
    "ecris", "ecrire", "efface", "effacer", "envoie", "envoyer",
    "execute", "executer", "exporte", "exporter", "fais", "faire",
    "ferme", "fermer", "fixe", "fixer", "genere", "generer",
    "implemente", "implementer", "importe", "importer", "installe",
    "installer", "lance", "lancer", "lis", "lire", "merge", "merger",
    "mets", "mettre", "migre", "migrer", "modifie", "modifier", "monte",
    "monter", "nettoyage", "nettoie", "nettoyer", "organise",
    "organiser", "ouvre",
    "ouvrir", "planifie", "planifier", "produis", "produire",
    "programme", "programmer", "publie", "publier", "purge", "purger",
    "remove", "erase", "wipe", "trash",
    "push", "pousse", "pousser", "regle", "regler", "reinitialise",
    "reinitialiser", "renomme", "renommer", "repare", "reparer",
    "reprends", "reprendre", "recherche", "rechercher", "realise",
    "realiser", "restaure", "restaurer", "resume", "resumer",
    "sauvegarde", "sauvegarder", "supprime", "supprimer", "termine",
    "terminer", "teste", "tester", "trouve", "trouver", "verifie",
    "verifier", "vide", "vider",
})

# Verbes d'analyse : ils expriment une demande de comprehension, pas
# necessairement une action sur le systeme.
VERBES_COGNITIFS = frozenset({
    "explique", "expliquer", "analyse", "analyser", "compare", "comparer",
    "resume", "resumer", "decris", "decrire", "liste", "lister",
})

_VERBES_ACTION_RE = re.compile(
    r"\b(?:%s)\b" % "|".join(
        sorted((re.escape(mot) for mot in IMPERATIFS), key=len, reverse=True)
    )
)

# Verbes et formes nominales a effet irreversible : ils exigent une
# validation explicite ("suppression du fichier X" incluse).
#
# Les formes ambigues ("vide", "nettoie", "clean", "remove") ne sont
# retenues que suivies d'une cible explicite : "le dossier est vide",
# "vérifie que le fichier n'est pas vide" ou "nettoie le code" ne sont
# pas des suppressions et ne doivent pas demander de confirmation.
_DESTRUCTIF_RE = re.compile(
    r"\b(?:supprime|supprimer|suppression|efface|effacer|effacement|"
    r"reinitialise|reinitialiser|reinitialisation|ecrase|ecraser|"
    r"detruis|detruire|destruction|vider|vidage|purge|purger|"
    r"desinstalle|desinstaller|drop|reset|rm|rmdir|unlink|"
    r"delete|deletes|deleted|deleting|remove|removes|removed|removing|"
    r"erase|erases|erased|wipe|wipes|trash|trashes|trashed)\b"
    r"|\bvide\s+(?:pas\s+|jamais\s+|plus\s+)?(?:le|la|les|l'|un|une|"
    r"ce|cette|ces|ton|ta|tes|mon|ma|mes|tout|tous|toute|toutes|dans)\b"
    r"|\b(?:nettoie|nettoyer|nettoyage|menage|clean|cleanup|clean\s+up)\b"
    r"[^.;!?]{0,40}\b(?:dossier|dossiers|fichier|fichiers|repertoire|"
    r"build|data|dist|cache|temp|tmp|logs?|projet|projets|tout|tous|"
    r"toute|toutes|folder|folders|directory|directories|dir|file|files|"
    r"repo|repository)\b"
)

# Negations : "ne supprime pas", "n'efface jamais", "sans supprimer",
# "do not delete" ou "n'est pas vide" ne decrivent pas une action
# destructive. On retire le groupe nie avant de chercher.
_NEGATION_RE = re.compile(
    # "ne fais pas le menage dans build" : le verbe support "fais" n'est
    # pas le verbe destructif, la negation porte sur toute la proposition.
    r"\bne\s+(?:fais|fait|faites|faire)\s+(?:pas|jamais)\b[^.;!?]*"
    r"|\b(?:do|does|did)\s+not\s+(?:do|make)\b[^.;!?]*"
    r"|\bne\s+\w+\s+(?:pas|jamais|rien)\b"
    r"|\bn['\u2019]\s*\w+\s+(?:pas|jamais)\b"
    r"|\bne\s+(?:pas|jamais|rien)\s+\w+"
    r"|\b(?:pas|jamais|aucun|aucune|sans)\s+\w+"
    r"|\b(?:do\s+not|does\s+not|did\s+not|don['\u2019]?t|never|without|not)\s+\w+"
)

# Enonces normatifs : "Interdiction de supprimer...", "Regle : ...",
# "consigne", "politique"... Ils citent parfois un verbe destructif sans
# demander l'action ; ils ne doivent pas declencher l'autorisation.
_ENONCE_REGLE_RE = re.compile(
    r"\b(?:regle|regles|consigne|consignes|politique|interdiction|"
    r"interdictions|interdit|interdite|interdits|defense|jamais|"
    r"proscription)\b"
)

# Un vrai ordre de suppression reste un ordre, meme s'il cite une regle :
# "Regle : supprime le fichier temporaire" doit toujours demander validation.
_ORDRE_IMPERATIF_RE = re.compile(
    r"(?:^|[:;.!?]\s*)(?:supprime|supprimez|supprime-le|efface|effacez|"
    r"purge|purgez|vide|videz|supprimer|effacer|reinitialise|reinitialiser)\b"
)

# Actions externes ou structurantes a risque moyen.
# "publie un article" n'est pas un deploiement : seules les mises en
# production et les operations de depot sont retenues.
_RISQUE_EXTERNE_RE = re.compile(
    r"\b(?:push|pousse|pousser|deploie|deployer|migre|migrer|"
    r"merge|merger|commit|commiter|installe|installer)\b"
    r"|\b(?:mise en production|publie en production|"
    r"publier en production)\b"
)

# Secrets reels uniquement : "token" ou "secret" seuls sont trop larges
# (tokens d'un prompt, secret de fabrication).
_SECRET_RE = re.compile(
    r"(?:\.env\b|cle api|cle d api|api[_ ]key|mot de passe|"
    r"password|credential|supabase|bearer|"
    r"token\s+(?:api|secret|d acces|acces|prive)|"
    r"jeton\s+(?:api|secret|d acces|acces))"
)

_MARQUEURS_PLANIF = re.compile(
    r"\b(?:planifie|planifier|decompose|decomposer|organise en|"
    r"en \d+ etapes|plusieurs etapes|feuille de route|plan d action|"
    r"plan d'action)\b"
)

_MARQUEURS_CONVERSATION = re.compile(
    r"^(?:bonjour|salut|hello|bonsoir|merci|ok|d accord|cool|super|"
    r"bien joue|au revoir|bonne nuit|ca va|comment vas tu)\b"
)

_MARQUEURS_QUESTION = re.compile(
    r"^(?:qui|que|quoi|quand|ou|pourquoi|comment|quel|quelle|quels|"
    r"quelles|combien|est ce que|est-ce que|peux tu|peux-tu|pouvez vous|"
    r"pouvez-vous|sais tu|sais-tu|dis moi|dis-moi|explique|expliquer|"
    r"analyse|analyser|compare|comparer|resume|resumer|donne|donner)\b"
    r"|\?$"
)

# Anaphores : uniquement les formes pronominales ou de reprise. Les
# formes espacees ("corrige le", "supprime le", "le fichier") designent
# un objet explicite et ne doivent PAS declencher de clarification.
_ANAPHORES_RE = re.compile(
    r"\b(?:fais-le|fais ca|fais-ca|fais cela|continue|continuer|"
    r"poursuis|poursuivre|reprends|reprendre|pareil|comme avant|"
    r"encore une fois|la meme chose|idem|le corriger|corrige-le|"
    r"supprime-le|modifie-le|celui la|celui-la|celle la|celle-la|"
    r"dessus|dedans)\b"
)

# Demandes de reprise : l'objectif precedent suffit, meme sans nom de
# fichier ("continue" apres "cree un site web").
_REPRISE_RE = re.compile(
    r"\b(?:continue|continuer|poursuis|poursuivre|reprends|reprendre|"
    r"pareil|comme avant|encore une fois|la meme chose|idem)\b"
)

_CIBLE_CONCRETE_RE = re.compile(
    r"\b[\w-]+\.[a-z]{1,5}\b"              # fichier.py, config.json
    r"|[\w.-]+/[\w./-]+"                    # chemin/a/b
    r"|\"[^\"]{1,80}\""                     # "cible"
    r"|`[^`]{1,80}`"                        # `cible`
)

# Capacites reellement couvertes par les outils/agents de Sam Sarr.
# Sert uniquement a detecter une action hors perimetre : aucune permission
# n'en est deduite.
_CAPACITES_CONNUES_RE = re.compile(
    r"\b(?:heure|date|projets?|taches?|memoire|souvenirs?|historique|"
    r"github|git|repository|depot|fichiers?|dossiers?|code|python|"
    r"scripts?|programmes?|sites?|web|html|css|javascript|recherche|"
    r"recherches?|internet|actualites?|batterie|volume|torche|lampe|"
    r"wifi|wi-fi|notifications?|luminosite|presse-papiers|clipboard|"
    r"missions?|planification|plan|agents?|tests?|securite|design|"
    r"logo|business|clients?|architecture|telephone|termux|api|flask|"
    r"serveur|donnees|sql|pdf)\b"
)

_CHOIX_RE = re.compile(
    r"\b(?:ou bien|soit|alternative|autre solution|quelle solution|"
    r"lequel|laquelle|lesquels|lesquelles|mieux|meilleur|choisir entre)\b"
)

# Agents recommandes par theme (mots normalises).
THEMES_AGENTS = {
    "01_developpeur": {
        "code", "python", "bug", "bugs", "script", "programme", "fichier",
        "fichiers", "dossier", "dossiers", "github", "git", "api", "flask",
        "syntaxe", "fonction", "fonctions", "variable", "application",
        "site", "web", "html", "css", "javascript", "sql", "base",
        "donnees", "serveur", "module", "import",
    },
    "02_designer": {
        "design", "couleur", "couleurs", "logo", "maquette", "interface",
        "police", "style", "ux", "ui", "visuel", "visuelle", "ergonomie",
    },
    "03_recherche": {
        "recherche", "chercher", "trouver", "information", "informations",
        "actualite", "actualites", "source", "sources", "compare",
        "comparer", "internet", "nouvelle", "nouvelles", "documentation",
    },
    "04_business": {
        "business", "client", "clients", "vente", "ventes", "marketing",
        "prix", "entreprise", "boutique", "commerce", "marche",
        "monetisation", "revenus", "strategie", "commercial",
    },
    "05_architecte_ia": {
        "architecture", "architecte", "composant", "composants",
        "technologie", "technologies", "conception", "concevoir",
    },
    "06_memoire_ia": {
        "memoire", "souvenir", "souvenirs", "historique", "memoriser",
        "retenir", "retiens", "rappelle",
    },
    "07_automatisation_ia": {
        "automatise", "automatiser", "automatisation", "workflow",
        "repetitif", "repetitive", "mission", "missions", "tache",
        "taches", "planifie", "planifier", "orchestration",
    },
    "08_testeur_ia": {
        "test", "tests", "tester", "verifie", "verifier", "qualite",
        "regression", "regressions", "validation", "valider",
    },
    "09_securite_ia": {
        "securite", "faille", "failles", "permission", "permissions",
        "secret", "secrets", "token", "chiffrement", "risque", "risques",
        "proteger", "protection",
    },
    "10_assistant_vocal_ia": {
        "batterie", "volume", "luminosite", "wifi", "notification",
        "notifications", "musique", "torche", "lampe", "vocal", "voix",
    },
}

# Verifications attendues selon le type de demande.
_VERIFICATIONS_ACTION = (
    "le resultat est prouve par une verification explicite (verifie=True)",
    "la reponse decrit l'action reellement executee, sans l'inventer",
)
_VERIFICATIONS_INFO = (
    "la reponse correspond a la demande",
    "aucune supposition n'est presentee comme un fait",
)


# ---------------------------------------------------------------------------
# Outils internes
# ---------------------------------------------------------------------------

def _normaliser(texte):
    """Minuscules, sans accents, espaces normalises."""
    texte = unicodedata.normalize("NFD", str(texte or "").lower())
    texte = "".join(
        caractere for caractere in texte
        if unicodedata.category(caractere) != "Mn"
    )
    texte = texte.replace("\u2019", "'")
    return re.sub(r"\s+", " ", texte).strip()


def _premier_mot(morceau):
    mots = re.findall(r"[a-z']+", _normaliser(morceau))
    return mots[0] if mots else ""


def _commence_par_action(morceau):
    premier = _premier_mot(morceau).split("-")[0].strip("'")
    return premier in IMPERATIFS


def _commence_par_cognitif(morceau):
    premier = _premier_mot(morceau).split("-")[0].strip("'")
    return premier in VERBES_COGNITIFS


def _nettoyer_objectif(morceau):
    return re.sub(r"\s+", " ", str(morceau)).strip(" .,;:!?-")


def _dedoublonner(valeurs):
    vus = set()
    resultat = []
    for valeur in valeurs:
        cle = _normaliser(valeur)
        if not cle or cle in vus:
            continue
        vus.add(cle)
        resultat.append(valeur)
    return resultat


def _extraire_objectifs(texte):
    """Separe des objectifs multiples sans casser les groupes nominaux."""
    brut = str(texte or "").strip()
    if not brut:
        return []

    # Une demande d'ecriture d'un seul fichier avec son contenu est un seul
    # objectif, meme si "puis" apparait a l'interieur du contenu.
    normalise = _normaliser(brut)
    if (
        re.search(r"\b(?:cree|creer|crée|ecris|ecrire|ecrit)\b", normalise)
        and re.search(r"\b(?:fichier|contenu|contenant|avec)\b", normalise)
        and len(re.findall(r"[\w./-]+\.[a-z]{1,5}", brut)) <= 1
        and re.search(r"\bcontenu\b", normalise)
    ):
        objectif = _nettoyer_objectif(brut)
        return [objectif] if objectif else []

    # Listes numerotees : "1) ... 2) ..."
    numerotees = re.split(r"(?:^|\s)\d[\).\-]\s+", brut)
    if len([m for m in numerotees if m.strip()]) >= 2:
        morceaux = numerotees
    else:
        morceaux = re.split(
            r"\s*(?:;|\bet puis\b|\bpuis\b|\bensuite\b|\bapres cela\b|\benfin\b)\s*",
            brut,
        )

    # " et " : ne separe que si la partie suivante commence par une action.
    fusion = []
    for morceau in morceaux:
        if not morceau.strip():
            continue
        sous_parties = re.split(r"\s+et\s+", morceau)
        if len(sous_parties) > 1 and all(
            _commence_par_action(partie) for partie in sous_parties[1:]
        ):
            fusion.extend(sous_parties)
        else:
            fusion.append(morceau)

    objectifs = [
        _nettoyer_objectif(morceau)
        for morceau in fusion
        if _nettoyer_objectif(morceau)
    ]
    return _dedoublonner(objectifs)[:MAX_OBJECTIFS]


def _sans_negations(texte):
    """Retire les groupes nies pour ne pas les lire comme des actions."""
    return _NEGATION_RE.sub(" ", _normaliser(texte))


def _extraire_contraintes(texte, type_demande, risques):
    texte = str(texte or "")
    contraintes = []

    for correspondance in re.finditer(
        r"\b(?:sans(?! doute)|ne pas|ne jamais|pas de|uniquement|"
        r"seulement|garde|conserve|preserve|respecte|interdit de|"
        r"evite|eviter)\b[^.;!?]{0,80}",
        _normaliser(texte),
    ):
        contraintes.append(correspondance.group(0).strip())

    if _SECRET_RE.search(_normaliser(texte)):
        contraintes.append("ne jamais afficher, demander ni enregistrer un secret")

    if type_demande in ("action", "planification") and _DESTRUCTIF_RE.search(
        _sans_negations(texte)
    ):
        contraintes.append("action irreversible : confirmation explicite requise")

    if type_demande in ("action", "planification") and re.search(
        r"\bpush|pousse|pousser\b", _normaliser(texte)
    ):
        contraintes.append("aucun push non explicitement demande")

    if risques == "eleve" and not contraintes:
        contraintes.append("verifier la cible avant toute action irreversible")

    return _dedoublonner(contraintes)[:MAX_CONTRAINTES]


def _texte_historique(historique):
    if not historique:
        return ""
    morceaux = []
    for echange in historique[-8:]:
        if isinstance(echange, dict):
            morceaux.append(str(echange.get("question", "")))
            morceaux.append(str(echange.get("reponse", "")))
        elif isinstance(echange, str):
            morceaux.append(echange)
    return _normaliser(" ".join(morceaux))


def _dernier_objectif(historique):
    """Dernier objectif exploitable de l'historique (le plus recent)."""
    for echange in reversed(list(historique or [])):
        if isinstance(echange, dict):
            for cle in ("objectif", "question", "demande"):
                valeur = str(echange.get(cle) or "").strip()
                if valeur:
                    return valeur
        elif isinstance(echange, str) and echange.strip():
            return echange.strip()
    return ""


def _detecter_manques(texte, type_demande, historique):
    normalise = _normaliser(texte)
    manques = []
    reference_resolue = False

    if type_demande != "action":
        return manques, reference_resolue

    historique_normalise = _texte_historique(historique)

    if _ANAPHORES_RE.search(normalise):
        # Une cible explicite dans la demande suffit toujours.
        if _CIBLE_CONCRETE_RE.search(texte):
            return manques, reference_resolue

        if _REPRISE_RE.search(normalise):
            # Reprise : le dernier objectif disponible suffit, meme sans
            # nom de fichier ("continue" apres "cree un site web").
            if _dernier_objectif(historique):
                return manques, True
            manques.append("l'objectif a reprendre")
        elif _CIBLE_CONCRETE_RE.search(historique_normalise):
            reference_resolue = True
        else:
            manques.append("la cible precise (fichier, dossier ou projet)")

    # Verbe seul, sans objet : "corrige", "supprime", "efface tout".
    # Une reference deja resolue par l'historique ne doit pas redemander.
    if not reference_resolue and not manques and (
        re.fullmatch(
            r"(?:corrige|ameliore|continue|reprends|arrange|regle|fais|aide)"
            r"(?:[- ]?(?:moi|le|la|ca|cela))?",
            normalise,
        )
        or re.fullmatch(
            r"(?:supprime|supprimer|efface|effacer|purge|purger|vide|vider|"
            r"detruis|detruire)"
            r"(?:[- ]?(?:moi|le|la|les|tout|ca|cela))?",
            normalise,
        )
        or re.fullmatch(r"(?:fais|fait) quelque chose", normalise)
    ):
        if _dernier_objectif(historique):
            reference_resolue = True
        elif _DESTRUCTIF_RE.search(normalise):
            manques.append("la cible precise (fichier, dossier ou projet)")
        else:
            manques.append("l'objectif concret de l'action")

    return manques, reference_resolue


def _type_demande(texte):
    normalise = _normaliser(texte)
    if not normalise:
        return "vide"
    if _MARQUEURS_PLANIF.search(normalise):
        return "planification"
    action = bool(_VERBES_ACTION_RE.search(normalise))

    # Un marqueur conversationnel ne doit jamais masquer une action :
    # "super, supprime le fichier test.py" reste une action destructive.
    if (
        _MARQUEURS_CONVERSATION.search(normalise)
        and len(normalise.split()) <= 6
        and not action
    ):
        return "conversation"

    question = bool(_MARQUEURS_QUESTION.search(normalise))

    if action and not question:
        return "action"
    if action and question:
        # "corrige ce bug, tu peux ?" reste une action ; "analyse ce code"
        # et "comment creer un fichier ?" restent des demandes de
        # comprehension, sauf si une seconde action est explicitement
        # demandee ("analyse ce code et corrige le bug").
        if (
            _commence_par_cognitif(normalise)
            and len(_VERBES_ACTION_RE.findall(normalise)) <= 1
        ):
            return "question"
        if _commence_par_action(normalise):
            return "action"
        return "question"
    if question:
        return "question"
    return "information"


def _agent_par_theme(texte):
    normalise = _normaliser(texte)
    mots = set(re.findall(r"[a-z0-9_]+", normalise))
    scores = {}
    for agent, vocabulaire in THEMES_AGENTS.items():
        score = len(mots & vocabulaire)
        if score:
            scores[agent] = score
    if not scores:
        return None
    meilleur = max(scores.values())
    gagnants = [agent for agent, score in scores.items() if score == meilleur]
    if len(gagnants) != 1:
        return None
    return gagnants[0]


def _strategie(type_demande, complexite):
    if type_demande == "conversation":
        return ["repondre brievement", "verifier que la demande est comprise"]
    if type_demande in ("question", "information"):
        return [
            "identifier l'information demandee",
            "repondre a partir des connaissances disponibles",
            "distinguer les faits des hypotheses",
        ]
    if type_demande == "planification":
        return [
            "clarifier l'objectif si necessaire",
            "decomposer en sous-taches ordonnees",
            "definir les dependances entre sous-taches",
            "prevoir la verification finale",
        ]
    if complexite == "complexe":
        return [
            "clarifier uniquement si indispensable",
            "decomposer en sous-taches ordonnees",
            "executer dans l'ordre des dependances",
            "verifier chaque etape",
            "reviser la strategie en cas d'echec",
        ]
    return [
        "identifier la cible et le resultat attendu",
        "choisir l'outil adapte et autorise",
        "executer l'action",
        "verifier le resultat avant de conclure",
    ]


def _options(texte, type_demande):
    if type_demande not in ("question", "information", "planification"):
        return []
    if not _CHOIX_RE.search(_normaliser(texte)):
        return []
    return [
        {
            "nom": "approche directe",
            "avantages": "rapide, peu d'etapes",
            "inconvenients": "moins de controle sur les cas limites",
        },
        {
            "nom": "approche progressive",
            "avantages": "verifiable etape par etape",
            "inconvenients": "plus lente",
        },
    ]


def _resume(texte, objectifs):
    base = objectifs[0] if objectifs else str(texte or "").strip()
    base = re.sub(r"\s+", " ", base)
    return base[:200]


# ---------------------------------------------------------------------------
# API publique
# ---------------------------------------------------------------------------

def agent_recommande(texte):
    """Agent suggere par les mots-cles, ou None si ambigu."""
    return _agent_par_theme(texte)


def analyser(demande, historique=None):
    """Analyse deterministe d'une demande.

    Retourne un dictionnaire stable (memes cles pour toutes les demandes).
    Ne leve pas d'exception sur une entree inattendue : une demande vide
    produit une analyse neutre.
    """
    texte = str(demande or "")
    normalise = _normaliser(texte)

    type_demande = _type_demande(texte)
    objectifs = _extraire_objectifs(texte)

    sans_negations = _sans_negations(texte)
    nb_actions = len(_VERBES_ACTION_RE.findall(sans_negations))
    destructif = bool(_DESTRUCTIF_RE.search(sans_negations))
    # Un enonce de regle cite le verbe sans demander l'action :
    # "Interdiction de supprimer des fichiers" n'est pas une suppression.
    if _ENONCE_REGLE_RE.search(normalise) and not _ORDRE_IMPERATIF_RE.search(
        normalise
    ):
        destructif = False

    # Une negation neutralise l'action : "ne supprime pas" ou "sans
    # supprimer" ne doivent jamais etre lus comme une suppression.
    negation_destructive = bool(
        _DESTRUCTIF_RE.search(normalise)
        and not _DESTRUCTIF_RE.search(sans_negations)
    )
    risque_externe = bool(_RISQUE_EXTERNE_RE.search(normalise))
    secret = bool(_SECRET_RE.search(normalise))

    if type_demande in ("action", "planification"):
        if destructif or secret:
            risques = "eleve" if destructif else "moyen"
        elif risque_externe:
            risques = "moyen"
        else:
            risques = "faible"
    elif type_demande in ("conversation", "vide"):
        risques = "aucun"
    else:
        risques = "faible"

    validation_requise = bool(
        type_demande in ("action", "planification")
        and (destructif or risque_externe)
    )

    complexe = (
        len(objectifs) > 1
        or nb_actions >= 2
        or type_demande == "planification"
        or len(normalise.split()) > 45
        or bool(re.search(r"\b(?:plusieurs etapes|en \d+ etapes)\b", normalise))
    )
    complexite = "complexe" if complexe else "simple"

    if type_demande in ("conversation", "question", "information"):
        difficulte = "faible"
    elif complexe or risques == "eleve":
        difficulte = "elevee"
    else:
        difficulte = "moyenne"

    manques, reference_resolue = _detecter_manques(
        texte, type_demande, historique
    )
    clarification_necessaire = bool(manques)
    clarification = None
    if clarification_necessaire:
        clarification = (
            "Je veux eviter de deviner : peux-tu preciser "
            + " et ".join(manques[:3])
            + " ?"
        )

    if len(objectifs) >= 2:
        recommandation = "00_directeur_ia"
    else:
        recommandation = _agent_par_theme(texte)

    contraintes = _extraire_contraintes(texte, type_demande, risques)

    # Action hors perimetre : ordre unique, sans agent ni capacite connue.
    # Les demandes deja gerees (heure, projets, memoire, telephone,
    # fichiers, recherche, code) ne sont jamais signalees ici, et une
    # demande ambigue reste une clarification, pas une limite.
    capacite_non_couverte = bool(
        type_demande == "action"
        and len(objectifs) <= 1
        and recommandation is None
        and not destructif
        and not manques
        and not _CAPACITES_CONNUES_RE.search(normalise)
        and not _agent_par_theme(texte)
    )

    if type_demande in ("action", "planification"):
        verifications = list(_VERIFICATIONS_ACTION)
    else:
        verifications = list(_VERIFICATIONS_INFO)

    objectif_principal = objectifs[0] if objectifs else _resume(texte, [])
    if len(objectif_principal) > 200:
        objectif_principal = objectif_principal[:200].rstrip() + "..."

    return {
        "demande": texte,
        "type": type_demande,
        "objectif_principal": objectif_principal,
        "objectifs": objectifs,
        "contraintes": contraintes,
        "informations_manquantes": manques,
        "reference_resolue": reference_resolue,
        "clarification_necessaire": clarification_necessaire,
        "clarification": clarification,
        "complexite": complexite,
        "difficulte": difficulte,
        "risques": risques,
        "validation_requise": validation_requise,
        "destructif": destructif,
        "negation_destructive": negation_destructive,
        "agent_recommande": recommandation,
        "capacite_non_couverte": capacite_non_couverte,
        "strategie": _strategie(type_demande, complexite)[:MAX_ETAPES],
        "options": _options(texte, type_demande),
        "verifications": verifications,
        "resume": _resume(texte, objectifs),
    }


def formater_pour_prompt(analyse):
    """Rend une analyse lisible dans un prompt, en texte borne."""
    if not isinstance(analyse, dict) or not analyse:
        return "Analyse preliminaire indisponible."

    lignes = [
        "Analyse preliminaire deterministe (indicative ; ne remplace ni "
        "ton jugement ni les permissions) :",
        f"- Objectif principal : {analyse.get('objectif_principal') or '(non determine)'}",
        f"- Type de demande : {analyse.get('type', 'inconnu')}",
    ]

    objectifs = analyse.get("objectifs") or []
    if len(objectifs) > 1:
        lignes.append("- Objectifs identifies :")
        lignes.extend(f"  * {objectif}" for objectif in objectifs[:MAX_OBJECTIFS])
    else:
        lignes.append(f"- Nombre d'objectifs : {len(objectifs) or 1}")

    contraintes = analyse.get("contraintes") or []
    lignes.append(
        "- Contraintes : "
        + ("; ".join(contraintes) if contraintes else "aucune contrainte explicite")
    )

    manques = analyse.get("informations_manquantes") or []
    lignes.append(
        "- Informations manquantes : "
        + ("; ".join(manques) if manques else "aucune information indispensable manquante")
    )

    lignes.append(
        f"- Complexite : {analyse.get('complexite')} "
        f"(difficulte {analyse.get('difficulte')})"
    )
    lignes.append(
        f"- Risques : {analyse.get('risques')} ; validation requise : "
        f"{'oui' if analyse.get('validation_requise') else 'non'}"
    )
    if analyse.get("agent_recommande"):
        lignes.append(
            f"- Agent recommande (indicatif) : {analyse['agent_recommande']}"
        )
    else:
        lignes.append("- Agent recommande : aucun (demande ambigue ou transversale)")

    strategie = analyse.get("strategie") or []
    if strategie:
        lignes.append("- Strategie proposee :")
        lignes.extend(
            f"  {index}. {etape}"
            for index, etape in enumerate(strategie[:MAX_ETAPES], start=1)
        )

    options = analyse.get("options") or []
    if options:
        lignes.append("- Options a comparer :")
        for option in options[:2]:
            lignes.append(
                f"  * {option.get('nom')} : + {option.get('avantages')} ; "
                f"- {option.get('inconvenients')}"
            )

    verifications = analyse.get("verifications") or []
    if verifications:
        lignes.append("- Verifications attendues : " + "; ".join(verifications))

    texte = "\n".join(lignes)
    if len(texte) > MAX_FORMAT:
        texte = texte[:MAX_FORMAT].rsplit("\n", 1)[0]
    return texte


def verifier_coherence(analyse, decision):
    """Detecte des incoherences entre analyse et decision.

    Retourne une liste de problemes lisibles (vide si coherent).
    Ne modifie rien : l'appelant decide des corrections.
    """
    problemes = []
    if not isinstance(analyse, dict) or not isinstance(decision, dict):
        return problemes

    analyse_decision = decision.get("analyse")
    if not isinstance(analyse_decision, dict):
        analyse_decision = {}

    if analyse.get("validation_requise") and analyse_decision.get(
        "validation_requise"
    ) is False:
        problemes.append("validation requise ignoree")

    if (
        len(analyse.get("objectifs") or []) >= 2
        and decision.get("complexite") == "simple"
    ):
        problemes.append("complexite sous-estimee")

    recommande = analyse.get("agent_recommande")
    choisi = decision.get("agent")
    if recommande and choisi and recommande != choisi:
        problemes.append(
            f"agent divergent (recommande {recommande}, choisi {choisi})"
        )

    return problemes


def reviser_strategie(analyse, echec):
    """Propose une revision de strategie apres un echec.

    Une seule revision est proposee : aucun boucle automatique.
    """
    texte_echec = _normaliser(echec)
    objectif = ""
    if isinstance(analyse, dict):
        objectif = str(analyse.get("objectif_principal") or "")

    if any(
        mot in texte_echec
        for mot in (
            "non autorise", "pas autorise", "permission",
            "hors_permissions", "refus", "interdit",
        )
    ):
        conseil = (
            "verifier les permissions de l'agent et choisir un outil autorise "
            "au lieu de repeter le meme appel"
        )
        categorie = "permission"
    elif any(mot in texte_echec for mot in ("argument", "invalide", "obligatoire")):
        conseil = "corriger les arguments (nom, chemin, format) avant de reessayer"
        categorie = "arguments"
    elif any(mot in texte_echec for mot in ("introuvable", "n existe pas", "absent")):
        conseil = "verifier le chemin ou le nom reel avant toute nouvelle tentative"
        categorie = "introuvable"
    elif any(mot in texte_echec for mot in ("existe deja", "deja present")):
        conseil = "reutiliser l'element existant au lieu de le recreer"
        categorie = "deja_existant"
    elif any(mot in texte_echec for mot in ("timeout", "connexion", "reseau", "limite")):
        conseil = "reduire le perimetre ou reporter l'appel sans bloquer la mission"
        categorie = "service_externe"
    elif any(mot in texte_echec for mot in ("vide", "aucun outil", "non verifie", "echec")):
        conseil = (
            "changer d'approche : decomposer l'objectif ou utiliser une action "
            "deterministe, puis verifier le resultat"
        )
        categorie = "strategie"
    else:
        conseil = (
            "analyser l'erreur, modifier une seule variable et retenter une fois "
            "avant de signaler un blocage"
        )
        categorie = "inconnue"

    return (
        f"Revision de strategie ({categorie}) : {conseil}. "
        f"Objectif a conserver : {objectif or '(non precise)'}. "
        "Ne repete pas la meme tentative a l'identique."
    )
