"""Client de l'API Daande Lenol (lecture seule).

Daande Lenol est le fournisseur des capacites Pulaar du Fouta-Toro.
Sam Sarr l'interroge via l'API v1.0, contrat officiel :

    POST /api/v1/pulaar/execute       RPC, six operations linguistiques
    GET  /api/v1/pulaar/capabilities  capacites annoncees par Daande

Enveloppe RPC : {"operation": "<nom>", "params": {...}}.

Configuration par variables d'environnement (aucune valeur en dur) :

    DAANDE_API_URL      origine de l'API, sans /api/v1
                        (ex. https://api.daande.example)
    SAM_SARR_API_TOKEN  jeton d'authentification Sam -> Daande Lenol

Si l'URL contient deja /api/v1 (ou une barre finale), elle est
normalisee : la route n'est jamais dupliquee.

Le jeton n'est jamais affiche, jamais journalise et jamais renvoye
dans un message d'erreur. ADMIN_TOKEN n'est jamais utilise ici.
"""
import json
import os
import time

VARIABLE_URL = "DAANDE_API_URL"
VARIABLE_JETON = "SAM_SARR_API_TOKEN"

VERSION_API = "v1.0"
CODE_LANGUE = "pulaar"
DELAI_CONNEXION = 5
DELAI_LECTURE = 25
ATTENTE_MAX_429 = 5.0

# Routes du contrat officiel : un seul endroit a changer.
CHEMIN_EXECUTION = "/api/v1/pulaar/execute"
CHEMIN_CAPACITES = "/api/v1/pulaar/capabilities"

# Enveloppe RPC du contrat : nom de l'enveloppe a confirmer avec le
# dossier technique de fusion.
CHAMP_OPERATION = "operation"
CHAMP_PARAMETRES = "params"

OPERATIONS = (
    "translate",
    "analyze_sentence",
    "define_word",
    "check_spelling",
    "search_knowledge",
    "get_pronunciation",
)


class ErreurDaande(Exception):
    """Erreur du client Daande Lenol (message deja nettoye)."""


class DaandeConfigurationAbsente(ErreurDaande):
    """URL ou jeton absent : le client refuse de fonctionner."""


class DaandeAuthentificationRefusee(ErreurDaande):
    """Le fournisseur ne reconnait pas le jeton (HTTP 401 ou 403)."""


class DaandeLimiteAtteinte(ErreurDaande):
    """Limite de requetes atteinte (HTTP 429), sans reprise possible."""


class DaandeIndisponible(ErreurDaande):
    """Erreur cote fournisseur (HTTP 5xx)."""


class DaandeDelaiDepasse(ErreurDaande):
    """Le fournisseur n'a pas repondu dans le delai imparti."""


class DaandeInjoignable(ErreurDaande):
    """Connexion impossible au fournisseur ou module requests absent."""


class DaandeReponseInvalide(ErreurDaande):
    """Reponse illisible : JSON invalide, erreur API ou flux SSE casse."""


def masquer(texte, *secrets):
    """Retire tout secret connu d'un texte destine a un message."""
    texte = str(texte or "")
    for secret in secrets:
        if secret and len(secret) >= 4:
            texte = texte.replace(secret, "[jeton masque]")
    return texte


def _module_requests():
    """Import paresseux : les tests peuvent simuler le module."""
    try:
        import requests
    except ImportError as erreur:
        raise DaandeInjoignable(
            "Le module requests est requis pour joindre Daande Lenol."
        ) from erreur
    return requests


def _configuration():
    """Retourne (url, jeton) ou refuse de fonctionner."""
    url = (os.getenv(VARIABLE_URL) or "").strip()
    jeton = (os.getenv(VARIABLE_JETON) or "").strip()

    manques = [
        nom
        for nom, valeur in ((VARIABLE_URL, url), (VARIABLE_JETON, jeton))
        if not valeur
    ]
    if manques:
        raise DaandeConfigurationAbsente(
            "Configuration Daande incomplete : variable(s) absente(s) : "
            + ", ".join(manques)
            + "."
        )

    if not url.startswith(("http://", "https://")):
        raise DaandeConfigurationAbsente(
            f"Configuration Daande invalide : {VARIABLE_URL} doit commencer "
            "par http:// ou https://."
        )
    return url, jeton


def _base(url):
    """Origine de l'API : sans barre finale ni /api/v1 deja present."""
    base = url.strip().rstrip("/")
    if base.endswith("/api/v1"):
        base = base[: -len("/api/v1")]
    return base.rstrip("/")


def _url(base, chemin):
    return base + chemin


def _delai_avant_reprise(reponse):
    """Delai Retry-After (secondes) ou None si absent/illisible."""
    entetes = getattr(reponse, "headers", None) or {}
    try:
        valeur = entetes.get("retry-after", entetes.get("Retry-After"))
    except AttributeError:
        return None
    try:
        return float(valeur) if valeur is not None else None
    except (TypeError, ValueError):
        return None


def _message_erreur(donnee, jeton):
    """Message d'erreur lisible, jeton retire, longueur bornee."""
    erreur = donnee.get("error") if isinstance(donnee, dict) else None
    if isinstance(erreur, dict):
        erreur = erreur.get("message") or erreur.get("code") or erreur
    texte = masquer(erreur or "erreur inconnue", jeton)
    return f"Daande Lenol : erreur API : {texte}"[:500]


def _lire_sse(reponse, jeton):
    """Lit un flux event-stream et retourne le texte concatene."""
    try:
        lignes = reponse.iter_lines()
    except AttributeError as erreur:
        raise DaandeReponseInvalide(
            "Flux SSE Daande illisible (iter_lines absent)."
        ) from erreur

    morceaux = []
    for brin in lignes:
        if not brin:
            continue
        if isinstance(brin, (bytes, bytearray)):
            ligne = brin.decode("utf-8", errors="replace")
        else:
            ligne = str(brin)
        ligne = ligne.strip()
        if not ligne.startswith("data:"):
            continue
        donnee = ligne[len("data:"):].strip()
        if not donnee or donnee == "[DONE]":
            continue
        try:
            evenement = json.loads(donnee)
        except json.JSONDecodeError as erreur:
            raise DaandeReponseInvalide(
                "Flux SSE Daande invalide : JSON illisible."
            ) from erreur

        if isinstance(evenement, str):
            morceaux.append(evenement)
            continue
        if not isinstance(evenement, dict):
            continue
        if evenement.get("error") or evenement.get("erreur"):
            raise DaandeReponseInvalide(_message_erreur(evenement, jeton))
        for champ in ("texte", "text", "content", "delta", "translation"):
            valeur = evenement.get(champ)
            if isinstance(valeur, str) and valeur:
                morceaux.append(valeur)
                break

    if not morceaux:
        raise DaandeReponseInvalide("Flux SSE Daande vide : aucun texte recu.")
    return {"resultat": "".join(morceaux), "flux": "sse"}


def _lire_reponse(reponse, jeton):
    """Retourne le JSON de la reponse ou leve une erreur nettoyee."""
    entetes = getattr(reponse, "headers", None) or {}
    try:
        type_contenu = str(entetes.get("content-type", "") or "").lower()
    except AttributeError:
        type_contenu = ""

    if "text/event-stream" in type_contenu:
        return _lire_sse(reponse, jeton)

    try:
        donnee = reponse.json()
    except Exception as erreur:
        raise DaandeReponseInvalide(
            "Reponse Daande illisible : JSON invalide."
        ) from erreur

    if not isinstance(donnee, dict):
        raise DaandeReponseInvalide(
            "Reponse Daande invalide : objet JSON attendu."
        )
    if donnee.get("error"):
        raise DaandeReponseInvalide(_message_erreur(donnee, jeton))
    return donnee


def _envoyer(appel, operation, jeton):
    """Execute un appel HTTP avec une reprise 429 courte au plus."""
    requests = _module_requests()

    for tentative in range(2):
        try:
            reponse = appel(requests)
        except requests.exceptions.Timeout as erreur:
            raise DaandeDelaiDepasse(
                f"Daande Lenol n'a pas repondu en {DELAI_LECTURE} s "
                f"({operation})."
            ) from erreur
        except requests.exceptions.ConnectionError as erreur:
            raise DaandeInjoignable(
                f"Impossible de se connecter a Daande Lenol ({operation})."
            ) from erreur
        except requests.exceptions.RequestException as erreur:
            raise DaandeInjoignable(
                f"Echec de la requete vers Daande Lenol ({operation}) : "
                f"{type(erreur).__name__}."
            ) from erreur

        statut = getattr(reponse, "status_code", 0)

        if statut == 429:
            attente = _delai_avant_reprise(reponse)
            if tentative == 0 and attente is not None and attente <= ATTENTE_MAX_429:
                time.sleep(attente)
                continue
            raise DaandeLimiteAtteinte(
                "Daande Lenol : limite de requetes atteinte (HTTP 429)."
            )

        if statut in (401, 403):
            raise DaandeAuthentificationRefusee(
                f"Daande Lenol a refuse l'authentification (HTTP {statut}). "
                f"Verifie {VARIABLE_JETON}."
            )

        if statut >= 500:
            raise DaandeIndisponible(
                f"Daande Lenol est indisponible (HTTP {statut}, {operation})."
            )

        if statut >= 400:
            raise DaandeReponseInvalide(
                f"Daande Lenol a refuse la requete (HTTP {statut}, {operation})."
            )

        return _lire_reponse(reponse, jeton)

    raise DaandeLimiteAtteinte(
        "Daande Lenol : limite de requetes atteinte (HTTP 429)."
    )


def _entetes(jeton, avec_charge=True):
    entetes = {
        "Authorization": f"Bearer {jeton}",
        "Accept": "application/json, text/event-stream",
    }
    if avec_charge:
        entetes["Content-Type"] = "application/json"
    return entetes


def _poster(operation, parametres):
    """POST RPC authentifie vers /api/v1/pulaar/execute."""
    if operation not in OPERATIONS:
        raise ValueError(f"Operation Daande inconnue : {operation}")

    url, jeton = _configuration()
    cible = _url(_base(url), CHEMIN_EXECUTION)
    entetes = _entetes(jeton)
    charge = {CHAMP_OPERATION: operation, CHAMP_PARAMETRES: parametres}
    delai = (DELAI_CONNEXION, DELAI_LECTURE)

    def appel(requests):
        return requests.post(cible, headers=entetes, json=charge, timeout=delai)

    return _envoyer(appel, operation, jeton)


def capacites():
    """GET authentifie vers /api/v1/pulaar/capabilities."""
    url, jeton = _configuration()
    cible = _url(_base(url), CHEMIN_CAPACITES)
    entetes = _entetes(jeton, avec_charge=False)
    delai = (DELAI_CONNEXION, DELAI_LECTURE)

    def appel(requests):
        return requests.get(cible, headers=entetes, timeout=delai)

    return _envoyer(appel, "capabilities", jeton)


def _texte_oblige(texte, nom="texte"):
    """Exige une chaine non vide (refus local, sans appel reseau)."""
    if not isinstance(texte, str) or not texte.strip():
        raise ValueError(f"Parametre Daande invalide : {nom} doit etre un texte non vide.")
    return texte.strip()


def traduire(texte, langue_source="francais", langue_cible=CODE_LANGUE):
    """Traduit un texte vers le Pulaar (ou depuis le Pulaar)."""
    return _poster(
        "translate",
        {
            "text": _texte_oblige(texte),
            "source": langue_source,
            "target": langue_cible,
        },
    )


def analyser_phrase(texte):
    """Analyse morphologique et syntaxique d'une phrase Pulaar."""
    return _poster("analyze_sentence", {"text": _texte_oblige(texte)})


def definir_mot(mot):
    """Definition du Pulaar vers le francais d'un mot isole."""
    return _poster("define_word", {"word": _texte_oblige(mot, "mot")})


def verifier_orthographe(texte):
    """Suggere les corrections orthographiques d'un texte Pulaar."""
    return _poster("check_spelling", {"text": _texte_oblige(texte)})


def chercher_connaissance(requete, limite=5):
    """Cherche une connaissance dans la base Pulaar de Daande Lenol."""
    if not isinstance(limite, int) or limite < 1:
        raise ValueError("Parametre Daande invalide : limite doit etre un entier positif.")
    return _poster(
        "search_knowledge",
        {"query": _texte_oblige(requete, "requete"), "limit": limite},
    )


def prononcer(mot):
    """Prononciation (audio ou phonetique) d'un mot Pulaar."""
    return _poster("get_pronunciation", {"word": _texte_oblige(mot, "mot")})
