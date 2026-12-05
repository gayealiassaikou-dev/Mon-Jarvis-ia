"""Client Python en lecture seule de l'API Daande Lenol.

Daande Lenol fournit les capacites Pulaar du Fouta-Toro a Sam Sarr.

Contrat (transmis par l'auteur de l'API, non encore confirme par un
appel reel avec le vrai jeton) :

    GET  /api/v1/pulaar/capabilities
    POST /api/v1/pulaar/execute
    Authorization: Bearer <jeton>

Corps : {"operation": "<nom>", "params": {...}}
Les parametres sont filtres par liste blanche cote API : seuls ceux
declares ci-dessous sont envoyes, tout autre est refuse (400).

Succes (200) :
    {"ok": true, "apiVersion": "v1", "operation": "...",
     "readOnly": true, "linguisticScope": "...", "validatedOnly": true,
     "data": {...}, "meta": {"durationMs": .., "enginesUsed": [..]}}

Erreur :
    {"ok": false, "apiVersion": "v1",
     "error": {"code": "INVALID_PARAMS", "message": "..."}}
    statuts 400, 401, 429, 500, 503.

Configuration, uniquement par variables d'environnement :

    DANDE_LENOL_API_URL    origine de l'API
    DANDE_LENOL_API_TOKEN  jeton Sam Sarr -> Daande Lenol

Aucune fonction ne leve d'exception : toutes retournent un dictionnaire
{"ok", "operation", "trouve", "donnees", "meta", "champs_manquants",
"message"} ou {"ok": False, "erreur": {"code", "message"}, "statut"}.
Le jeton n'est jamais affiche, journalise, ni recopie dans un message.
"""
import json
import os
import time

VARIABLE_URL = "DANDE_LENOL_API_URL"
VARIABLE_TOKEN = "DANDE_LENOL_API_TOKEN"

CHEMIN_CAPACITES = "/api/v1/pulaar/capabilities"
CHEMIN_EXECUTION = "/api/v1/pulaar/execute"

CHAMP_OPERATION = "operation"
CHAMP_PARAMETRES = "params"

DELAI_CONNEXION = 5.0
DELAI_LECTURE = 25.0
ATTENTE_MAX_429 = 5.0

CODE_LANGUE = "pulaar"
TERRITOIRE = "Fouta-Toro"

OPERATIONS = (
    "translate",
    "analyze_sentence",
    "define_word",
    "check_spelling",
    "search_knowledge",
    "get_pronunciation",
)

# Valeurs autorisees par le contrat.
LANGUES = ("pulaar", "french", "bilingual")
VOIX = ("Zephyr", "Fenrir", "Charon", "Kore")
STYLES = ("naturel", "narrateur", "lent")

# Bornes de longueur des champs texte, par operation.
LONGUEUR_MAX = {
    "translate.text": 4000,
    "analyze_sentence.text": 4000,
    "define_word.word": 300,
    "check_spelling.text": 4000,
    "search_knowledge.query": 500,
    "get_pronunciation.text": 1500,
}

# Champs de "data" attendus, par operation (contrat officiel).
CHAMPS_DATA = {
    "translate": (
        "inputText",
        "sourceLanguage",
        "targetLanguage",
        "found",
        "translation",
        "status",
        "matches",
    ),
    "analyze_sentence": (
        "requestAnalysis",
        "linguisticEvaluation",
        "unintendedFrench",
        "speechContext",
        "foutaToroCompliance",
    ),
    "define_word": (
        "word",
        "found",
        "status",
        "primaryDefinition",
        "entries",
        "pronunciationHints",
    ),
    "check_spelling": (
        "isValid",
        "classification",
        "hasErrors",
        "correctedText",
        "score",
        "foutaToroCompliant",
        "issues",
    ),
    "search_knowledge": (
        "statusMode",
        "results",
        "filteredOutNonFoutaToroCount",
        "context",
    ),
    "get_pronunciation": (
        "preparedText",
        "voiceName",
        "style",
        "engineCapabilities",
        "matchedHints",
        "dictionaryStats",
    ),
}

# Parametres acceptes par operation (liste blanche a l'envoi).
PARAMETRES = {
    "translate": ("text", "targetLanguage", "limit"),
    "analyze_sentence": ("text", "expectedLanguage"),
    "define_word": ("word", "limit"),
    "check_spelling": ("text", "expectedLanguage"),
    "search_knowledge": ("query", "maxResults", "maxContextChars", "minScore"),
    "get_pronunciation": ("text", "voiceName", "style", "limit"),
}

CLES_RESULTAT = (
    "resultat",
    "result",
    "results",
    "resultats",
    "data",
    "items",
    "entries",
    "traduction",
    "translation",
    "definitions",
    "definition",
    "prononciation",
    "pronunciation",
)

_MESSAGES = {
    "CONFIG": "Configuration Daande absent : renseigne {vars}.",
    "AUTH": "Jeton refuse par Daande Lenol (HTTP {statut}). Verifie {var}.",
    "LIMITE": "Daande Lenol limite les requetes (HTTP 429). Reessaie plus tard.",
    "INDISPONIBLE": "Daande Lenol est indisponible (HTTP {statut}).",
    "REFUS": "Daande Lenol a refuse la requete (HTTP {statut}).",
    "DELAI": "Daande Lenol n'a pas repondu dans le delai imparti.",
    "RESEAU": "Reseau injoignable : impossible de joindre Daande Lenol.",
    "REPONSE": "Reponse de Daande Lenol illisible.",
    "ENTREE": "Entree invalide : {detail}",
    "VIDE": "Aucune donnee Pulaar du Fouta-Toro trouvee : "
            "l'API n'a rien renvoye pour cette demande.",
}


def _masquer(texte, *secrets):
    """Retire tout secret connu d'un texte."""
    texte = str(texte if texte is not None else "")
    for secret in secrets:
        if secret and len(secret) >= 4:
            texte = texte.replace(secret, "[jeton masque]")
    return texte


def _succes(operation, donnees, meta=None, trouve=None):
    data = donnees if isinstance(donnees, dict) else {}
    if trouve is None:
        trouve = _trouve(operation, data)
    attendus = CHAMPS_DATA.get(operation, ())
    manquants = [champ for champ in attendus if champ not in data]
    return {
        "ok": True,
        "operation": operation,
        "trouve": trouve,
        "donnees": donnees,
        "meta": meta,
        "champs_manquants": manquants,
        "message": None if trouve else _MESSAGES["VIDE"],
    }


def _echec(operation, code, message, statut=None):
    return {
        "ok": False,
        "operation": operation,
        "trouve": False,
        "donnees": None,
        "erreur": {"code": code, "message": message},
        "statut": statut,
    }


def _trouve(operation, data):
    """Vrai si la reponse contient reellement une donnee Pulaar."""
    if not isinstance(data, dict) or not data:
        return False
    if "found" in data:
        return bool(data.get("found"))
    if "results" in data:
        return bool(data.get("results"))
    if "entries" in data and not data.get("entries"):
        return False
    return True


def _est_vide(donnees):
    """Vrai seulement si la reponse annonce un resultat vide."""
    if donnees is None:
        return True
    if isinstance(donnees, (str, bytes)):
        return not donnees.strip()
    if isinstance(donnees, (list, tuple, dict)) and len(donnees) == 0:
        return True
    if isinstance(donnees, dict):
        for cle in CLES_RESULTAT:
            if cle in donnees:
                valeur = donnees[cle]
                if valeur is None:
                    continue
                if isinstance(valeur, (str, list, tuple, dict)) and not valeur:
                    return True
    return False


def _module_requests():
    """Import paresseux : les tests injectent un faux module."""
    try:
        import requests
    except ImportError:
        return None
    return requests


def _configuration():
    """(url, jeton) normalises, ou erreur de configuration."""
    url = (os.getenv(VARIABLE_URL) or "").strip()
    jeton = (os.getenv(VARIABLE_TOKEN) or "").strip()

    manques = [
        nom
        for nom, valeur in ((VARIABLE_URL, url), (VARIABLE_TOKEN, jeton))
        if not valeur
    ]
    if manques:
        return None, None, _echec(
            "configuration",
            "CONFIG",
            _MESSAGES["CONFIG"].format(vars=", ".join(manques)),
        )
    if not url.startswith(("http://", "https://")):
        return None, None, _echec(
            "configuration",
            "CONFIG",
            f"{VARIABLE_URL} doit commencer par http:// ou https://.",
        )
    return url, jeton, None


def _base(url):
    """Origine de l'API : sans barre finale ni /api/v1 deja present."""
    base = url.strip().rstrip("/")
    if base.endswith("/api/v1"):
        base = base[: -len("/api/v1")]
    return base.rstrip("/")


def _delai_reprise(reponse):
    entetes = getattr(reponse, "headers", None) or {}
    try:
        valeur = entetes.get("retry-after", entetes.get("Retry-After"))
    except AttributeError:
        return None
    try:
        return float(valeur) if valeur is not None else None
    except (TypeError, ValueError):
        return None


def _erreur_api(donnees, jeton):
    """(code, message) de l'enveloppe d'erreur de l'API, si presente."""
    if not isinstance(donnees, dict):
        return None, None
    erreur = donnees.get("error") or donnees.get("erreur")
    if isinstance(erreur, dict):
        code = erreur.get("code") or "ERREUR_API"
        message = erreur.get("message") or code
        return str(code), _masquer(message, jeton)
    if isinstance(erreur, str) and erreur.strip():
        return "ERREUR_API", _masquer(erreur, jeton)
    if donnees.get("ok") is False:
        return "ERREUR_API", "Daande Lenol a signale une erreur."
    return None, None


def _details_erreur(reponse, jeton):
    """Lit une enveloppe d'erreur dans le corps, sans jamais echouer."""
    try:
        return _erreur_api(reponse.json(), jeton)
    except Exception:
        return None, None


def _lire(reponse, operation, jeton):
    """Transforme une reponse HTTP 200 en dictionnaire de resultat."""
    try:
        charge = reponse.json()
    except Exception:
        return _echec(
            operation, "REPONSE", _MESSAGES["REPONSE"] + " JSON invalide."
        )

    if not isinstance(charge, dict):
        return _echec(
            operation, "REPONSE", _MESSAGES["REPONSE"] + " Objet JSON attendu."
        )

    code, message = _erreur_api(charge, jeton)
    if code:
        return _echec(
            operation, "ERREUR_API", f"Daande Lenol : {message} ({code})."
        )

    if operation == "capabilities" and isinstance(charge.get("operations"), list):
        return _succes(
            operation,
            charge,
            trouve=bool(charge.get("operations")),
        )

    data = charge.get("data")
    meta = charge.get("meta")
    return _succes(
        operation,
        data if isinstance(data, dict) else {},
        meta if isinstance(meta, dict) else None,
    )


def _requete(operation, methode, chemin, charge=None):
    """Appel HTTP complet, sans jamais lever d'exception."""
    url, jeton, erreur = _configuration()
    if erreur is not None:
        erreur["operation"] = operation
        return erreur

    requests = _module_requests()
    if requests is None:
        return _echec(
            operation,
            "RESEAU",
            "Le module requests n'est pas installe : pip install requests.",
        )

    cible = _base(url) + chemin
    entetes = {
        "Authorization": f"Bearer {jeton}",
        "Accept": "application/json",
    }
    if charge is not None:
        entetes["Content-Type"] = "application/json"
    delai = (DELAI_CONNEXION, DELAI_LECTURE)

    for tentative in range(2):
        try:
            if methode == "POST":
                reponse = requests.post(
                    cible, headers=entetes, json=charge, timeout=delai
                )
            else:
                reponse = requests.get(cible, headers=entetes, timeout=delai)
        except requests.exceptions.Timeout:
            return _echec(
                operation,
                "DELAI",
                _MESSAGES["DELAI"] + f" (limite {DELAI_LECTURE:.0f} s).",
            )
        except requests.exceptions.ConnectionError:
            return _echec(operation, "RESEAU", _MESSAGES["RESEAU"])
        except Exception as exception:
            return _echec(
                operation,
                "RESEAU",
                _MESSAGES["RESEAU"] + f" ({type(exception).__name__})",
            )

        statut = getattr(reponse, "status_code", None)

        if statut == 429:
            attente = _delai_reprise(reponse)
            if tentative == 0 and attente is not None and attente <= ATTENTE_MAX_429:
                time.sleep(attente)
                continue
            return _echec(operation, "LIMITE", _MESSAGES["LIMITE"], 429)

        if statut in (401, 403):
            return _echec(
                operation,
                "AUTH",
                _MESSAGES["AUTH"].format(statut=statut, var=VARIABLE_TOKEN),
                statut,
            )

        if isinstance(statut, int) and statut >= 500:
            return _echec(
                operation,
                "INDISPONIBLE",
                _MESSAGES["INDISPONIBLE"].format(statut=statut)
                + (" Reessaie plus tard." if statut == 503 else ""),
                statut,
            )

        if isinstance(statut, int) and 400 <= statut < 500:
            code_api, message_api = _details_erreur(reponse, jeton)
            if code_api:
                return _echec(
                    operation,
                    code_api,
                    f"Daande Lenol : {message_api} ({code_api}).",
                    statut,
                )
            return _echec(
                operation,
                "REFUS",
                _MESSAGES["REFUS"].format(statut=statut),
                statut,
            )

        return _lire(reponse, operation, jeton)

    return _echec(operation, "LIMITE", _MESSAGES["LIMITE"], 429)


def _executer(operation, parametres):
    """POST RPC authentifie vers /api/v1/pulaar/execute."""
    if operation not in OPERATIONS:
        return _echec(
            operation,
            "ENTREE",
            _MESSAGES["ENTREE"].format(detail=f"operation inconnue « {operation} »"),
        )
    autorises = PARAMETRES[operation]
    inconnus = [cle for cle in parametres if cle not in autorises]
    if inconnus:
        return _echec(
            operation,
            "ENTREE",
            _MESSAGES["ENTREE"].format(
                detail="parametre(s) hors contrat : " + ", ".join(inconnus)
            ),
        )
    charge = {CHAMP_OPERATION: operation, CHAMP_PARAMETRES: parametres}
    return _requete(operation, "POST", CHEMIN_EXECUTION, charge)


def _entree(operation, detail):
    return _echec(operation, "ENTREE", _MESSAGES["ENTREE"].format(detail=detail))


def _texte(valeur, nom, operation):
    """(texte, erreur) : exige une chaine non vide dans les bornes."""
    if not isinstance(valeur, str) or not valeur.strip():
        return None, _entree(operation, f"{nom} doit etre un texte non vide")
    texte = valeur.strip()
    maximum = LONGUEUR_MAX[f"{operation}.{nom}"]
    if len(texte) > maximum:
        return None, _entree(
            operation, f"{nom} depasse {maximum} caracteres ({len(texte)})"
        )
    return texte, None


def _entier(valeur, nom, mini, maxi, operation):
    """(entier, erreur) : entier strict dans les bornes."""
    if isinstance(valeur, bool) or not isinstance(valeur, int):
        return None, _entree(operation, f"{nom} doit etre un entier")
    if not mini <= valeur <= maxi:
        return None, _entree(operation, f"{nom} doit etre entre {mini} et {maxi}")
    return valeur, None


def _choix(valeur, nom, valeurs, operation):
    """(valeur, erreur) : valeur dans la liste blanche."""
    if valeur not in valeurs:
        return None, _entree(
            operation, f"{nom} doit valoir : " + ", ".join(valeurs)
        )
    return valeur, None


def _nombre(valeur, nom, mini, maxi, operation):
    """(nombre, erreur) : reel (ou entier) dans les bornes."""
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return None, _entree(operation, f"{nom} doit etre un nombre")
    if not mini <= valeur <= maxi:
        return None, _entree(operation, f"{nom} doit etre entre {mini} et {maxi}")
    return valeur, None


# --- Operations linguistiques (lecture seule) -------------------------


def capacites():
    """Operations et parametres reels annonces par Daande Lenol."""
    return _requete("capabilities", "GET", CHEMIN_CAPACITES)


def traduire(texte, targetLanguage=None, limit=5):
    """Traduit un texte. targetLanguage=None : parametre non envoye."""
    operation = "translate"
    texte, erreur = _texte(texte, "text", operation)
    if erreur:
        return erreur
    limit, erreur = _entier(limit, "limit", 1, 20, operation)
    if erreur:
        return erreur
    parametres = {"text": texte, "limit": limit}
    if targetLanguage is not None:
        cible, erreur = _choix(targetLanguage, "targetLanguage", LANGUES, operation)
        if erreur:
            return erreur
        parametres["targetLanguage"] = cible
    return _executer(operation, parametres)


def analyser_phrase(texte, expectedLanguage="pulaar"):
    """Analyse morphologique et syntaxique d'une phrase Pulaar."""
    operation = "analyze_sentence"
    texte, erreur = _texte(texte, "text", operation)
    if erreur:
        return erreur
    langue, erreur = _choix(expectedLanguage, "expectedLanguage", LANGUES, operation)
    if erreur:
        return erreur
    return _executer(operation, {"text": texte, "expectedLanguage": langue})


def definir_mot(mot, limit=5):
    """Definition d'un mot Pulaar du Fouta-Toro."""
    operation = "define_word"
    mot, erreur = _texte(mot, "word", operation)
    if erreur:
        return erreur
    limit, erreur = _entier(limit, "limit", 1, 20, operation)
    if erreur:
        return erreur
    return _executer(operation, {"word": mot, "limit": limit})


def verifier_orthographe(texte, expectedLanguage="pulaar"):
    """Corrections orthographiques proposees pour un texte Pulaar."""
    operation = "check_spelling"
    texte, erreur = _texte(texte, "text", operation)
    if erreur:
        return erreur
    langue, erreur = _choix(expectedLanguage, "expectedLanguage", LANGUES, operation)
    if erreur:
        return erreur
    return _executer(operation, {"text": texte, "expectedLanguage": langue})


def chercher_connaissance(
    requete, maxResults=5, maxContextChars=1800, minScore=0.15
):
    """Cherche dans la base de connaissances Pulaar du Fouta-Toro."""
    operation = "search_knowledge"
    requete, erreur = _texte(requete, "query", operation)
    if erreur:
        return erreur
    maxResults, erreur = _entier(maxResults, "maxResults", 1, 20, operation)
    if erreur:
        return erreur
    maxContextChars, erreur = _entier(
        maxContextChars, "maxContextChars", 80, 12000, operation
    )
    if erreur:
        return erreur
    minScore, erreur = _nombre(minScore, "minScore", 0, 100, operation)
    if erreur:
        return erreur
    return _executer(
        operation,
        {
            "query": requete,
            "maxResults": maxResults,
            "maxContextChars": maxContextChars,
            "minScore": minScore,
        },
    )


def prononcer(texte, voiceName="Zephyr", style="naturel", limit=4):
    """Prononciation d'un texte Pulaar (voix et style du contrat)."""
    operation = "get_pronunciation"
    texte, erreur = _texte(texte, "text", operation)
    if erreur:
        return erreur
    voix, erreur = _choix(voiceName, "voiceName", VOIX, operation)
    if erreur:
        return erreur
    style, erreur = _choix(style, "style", STYLES, operation)
    if erreur:
        return erreur
    limit, erreur = _entier(limit, "limit", 1, 20, operation)
    if erreur:
        return erreur
    return _executer(
        operation,
        {"text": texte, "voiceName": voix, "style": style, "limit": limit},
    )


# --- Exemple executable : python -m core.client_pulaar <operation> <texte> ---

_OPERATIONS_CLI = {
    "translate": lambda valeur: traduire(valeur),
    "analyze_sentence": lambda valeur: analyser_phrase(valeur),
    "define_word": lambda valeur: definir_mot(valeur),
    "check_spelling": lambda valeur: verifier_orthographe(valeur),
    "search_knowledge": lambda valeur: chercher_connaissance(valeur),
    "get_pronunciation": lambda valeur: prononcer(valeur),
}


def _main(arguments):
    if not arguments or arguments[0] in ("-h", "--help", "capacites"):
        resultat = capacites()
    elif arguments[0] in _OPERATIONS_CLI and len(arguments) >= 2:
        resultat = _OPERATIONS_CLI[arguments[0]](" ".join(arguments[1:]))
    else:
        resultat = _echec(
            "cli",
            "ENTREE",
            "Usage : python -m core.client_pulaar [capacites|"
            + "|".join(_OPERATIONS_CLI)
            + "] <texte>",
        )
    print(json.dumps(resultat, ensure_ascii=False, indent=2))
    return 0 if resultat.get("ok") else 1


if __name__ == "__main__":
    import sys

    sys.exit(_main(sys.argv[1:]))


def prononcer_audio(texte, voiceName="Zephyr", style="naturel"):
    """Genere un WAV Pulaar via Daande Lenol /api/tts (PCM 24 kHz mono 16 bits).

    Retourne {ok: True, donnees: {wav_bytes, format, taille, ...}} en cas de succes,
    ou _echec(...) sinon. Ne leve jamais d'exception.
    """
    import io
    import wave

    operation = "prononcer_audio"
    if not isinstance(texte, str) or not texte.strip():
        return _echec(operation, "PARAMETRE", "Le texte a prononcer est vide.")

    url, jeton, erreur = _configuration()
    if erreur is not None:
        erreur["operation"] = operation
        return erreur

    requests = _module_requests()
    if requests is None:
        return _echec(operation, "RESEAU", "Le module requests n'est pas installe.")

    cible = _base(url) + "/api/tts"
    entetes = {
        "Authorization": f"Bearer {jeton}",
        "Accept": "audio/pcm",
        "Content-Type": "application/json",
    }
    charge = {"text": texte.strip(), "voiceName": voiceName, "style": style}
    delai = (DELAI_CONNEXION, DELAI_LECTURE)

    try:
        reponse = requests.post(cible, json=charge, headers=entetes, timeout=delai)
    except Exception as exc:
        return _echec(operation, "RESEAU", _masquer(f"Echec reseau TTS : {exc}", jeton))

    if getattr(reponse, "status_code", None) != 200:
        code, message = _details_erreur(reponse, jeton)
        statut = getattr(reponse, "status_code", "?")
        return _echec(
            operation,
            code or "HTTP",
            f"TTS HTTP {statut} : {message or 'echec sans message'}",
        )

    pcm = getattr(reponse, "content", b"") or b""
    if len(pcm) < 100:
        return _echec(operation, "REPONSE", "Reponse audio vide ou trop courte.")

    try:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(pcm)
        wav_bytes = buf.getvalue()
    except Exception as exc:
        return _echec(operation, "AUDIO", f"Encapsulation WAV echouee : {exc}")

    return _succes(
        operation,
        {
            "wav_bytes": wav_bytes,
            "format": "wav",
            "sampleRate": 24000,
            "channels": 1,
            "bitsPerSample": 16,
            "taille": len(wav_bytes),
            "voiceName": voiceName,
            "style": style,
        },
        trouve=True,
    )
