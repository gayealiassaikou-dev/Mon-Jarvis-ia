import re
import time


# Categories d'echec d'un fournisseur. Elles servent a expliquer une panne
# sans jamais exposer la cle utilisee pour l'appel.
CATEGORIES_FOURNISSEUR = {
    "cle_absente": "cle API absente",
    "authentification": "authentification refusee",
    "permissions": "permissions ou acces refuse",
    "quota": "quota ou credits epuises",
    "modele_indisponible": "modele indisponible",
    "reseau": "reseau ou service indisponible",
    "inconnue": "erreur inconnue",
}


# Circuit breaker : deux echecs consecutifs mettent le fournisseur de cote
# pendant cinq minutes, puis il redevient candidat (aucun blocage permanent).
SEUIL_ECHECS_CONSECUTIFS = 2
FENETRE_BLOCAGE_SECONDES = 300


class CleFournisseurAbsente(Exception):
    """Une cle API n'est pas configuree pour ce fournisseur.

    Le message ne contient que le nom du fournisseur et celui de la
    variable d'environnement attendue, jamais sa valeur.
    """

    categorie = "cle_absente"

    def __init__(self, fournisseur, variable):
        self.fournisseur = fournisseur
        self.variable = variable
        super().__init__(
            f"cle API absente pour {fournisseur} ({variable})"
        )


def classifier_erreur(erreur):
    """Classe une erreur de fournisseur dans une categorie stable.

    Ne lit que le texte de l'erreur (deja masque ou non) : aucun appel
    reseau et aucune lecture de secret.
    """
    texte = str(erreur or "")
    bas = texte.casefold()

    if getattr(erreur, "categorie", None) == "cle_absente":
        return "cle_absente"
    if (
        "cle api absente" in bas
        or "clé api absente" in bas
        or "api key missing" in bas
        or "missing api key" in bas
    ):
        return "cle_absente"

    # Codes HTTP classes du plus precis au plus general.
    for code, categorie in (
        (401, "authentification"),
        (403, "permissions"),
        (402, "quota"),
        (429, "quota"),
        (410, "modele_indisponible"),
        (404, "modele_indisponible"),
    ):
        if re.search(r"\b" + str(code) + r"\b", texte):
            return categorie
    if re.search(r"\b5\d{2}\b", texte):
        return "reseau"

    if any(
        indice in bas
        for indice in (
            "invalid api key",
            "incorrect api key",
            "invalid_api_key",
            "unauthorized",
            "unauthenticated",
            "no auth credentials",
            "authentication",
            "bearer token",
        )
    ):
        return "authentification"

    if any(
        indice in bas
        for indice in ("permission", "forbidden", "acces refuse", "access denied")
    ):
        return "permissions"

    if any(
        indice in bas
        for indice in (
            "quota",
            "credit",
            "rate limit",
            "too many requests",
            "insufficient",
            "billing",
        )
    ):
        return "quota"

    if "model" in bas and any(
        indice in bas
        for indice in (
            "not found",
            "not exist",
            "retired",
            "decommission",
            "deprecat",
            "unavailable",
            "no longer",
            "eol",
        )
    ):
        return "modele_indisponible"

    if (
        type(erreur).__name__
        in {
            "ConnectionError",
            "ConnectTimeout",
            "ReadTimeout",
            "Timeout",
            "SSLError",
            "ProxyError",
        }
        or any(
            indice in bas
            for indice in (
                "connection",
                "timeout",
                "timed out",
                "getaddrinfo",
                "name resolution",
                "ssl",
                "network",
                "unreachable",
                "reseau",
            )
        )
    ):
        return "reseau"

    return "inconnue"


def masquer_secrets(texte):
    """Masque les clés API, jetons et mots de passe dans les erreurs."""
    texte = str(texte)

    texte = re.sub(
        r"""(?i)(["']?(?:api[_-]?key|apikey|access[_-]?token|refresh[_-]?token|client[_-]?secret|key|token|secret|password)["']?\s*[:=]\s*["']?)([^"'\s&,}]+)""",
        r"\1***",
        texte,
    )

    texte = re.sub(
        r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}",
        r"\1***",
        texte,
    )

    # Cles passees en parametre d'URL (?key=, &api_key=...).
    texte = re.sub(
        r"(?i)([?&](?:key|api_key|apikey|access_token|token)=)[^&\s\"']+",
        r"\1***",
        texte,
    )

    # Cles reconnaissables a leur prefixe, meme sans libelle.
    texte = re.sub(
        r"(?i)\b(?:sk|gsk|nvapi|pplx|xai|hf)[-_][A-Za-z0-9._-]{6,}\b",
        "***",
        texte,
    )
    texte = re.sub(r"\bAIza[0-9A-Za-z_-]{10,}\b", "***", texte)

    return texte


class AIRouter:
    """
    Routeur multi-IA pour Jarvis.
    Essaie les fournisseurs dans l'ordre défini.
    """

    def __init__(self, ai_engine, persister_quotas=False):
        self.ai_engine = ai_engine
        self.persister_quotas = persister_quotas
        configuration = {
            nom: valeurs
            for nom, valeurs in (getattr(ai_engine, "providers", {}) or {}).items()
            # Un fournisseur marque desactive n'est jamais appele
            # (ex. nvidia, modele retire).
            if str(valeurs.get("statut", "")).casefold() != "desactive"
        }
        self.fournisseurs = sorted(
            configuration,
            key=lambda nom: (
                configuration.get(nom, {}).get("priorite", 999),
                nom,
            ),
        )

        self.indisponibles = {}
        # Trackers de latence et echecs consecutifs par provider
        self.latences = {}  # {nom: [sec, sec, ...]} - 10 dernieres
        self.echecs_consecutifs = {}  # {nom: count}
        self._persister("restaurer_blocages", self)

    def disponible(self, fournisseur):
        if fournisseur in self.indisponibles:
            if time.time() < self.indisponibles[fournisseur]:
                return False
            else:
                del self.indisponibles[fournisseur]

        return True

    def _persister(self, fonction, *args):
        if not self.persister_quotas:
            return
        try:
            import threading
            from core import quotas

            threading.Thread(
                target=getattr(quotas, fonction), args=args, daemon=True
            ).start()
        except Exception:
            pass

    def bloquer_temporairement(self, fournisseur, secondes=300, erreur=""):
        self.indisponibles[fournisseur] = time.time() + secondes
        self._persister("marquer_bloque", fournisseur, erreur, secondes)

    def _enregistrer_latence(self, fournisseur, secondes):
        """Garde les 10 dernieres latences par provider."""
        lst = self.latences.setdefault(fournisseur, [])
        lst.append(secondes)
        if len(lst) > 10:
            del lst[0]
        # Succes = reset echecs consecutifs
        self.echecs_consecutifs[fournisseur] = 0

    def _enregistrer_echec(self, fournisseur):
        """Compte l'echec et ouvre une fenetre de 5 minutes apres 2 echecs."""
        echecs = self.echecs_consecutifs.get(fournisseur, 0) + 1
        self.echecs_consecutifs[fournisseur] = echecs

        if echecs >= SEUIL_ECHECS_CONSECUTIFS:
            self.bloquer_temporairement(
                fournisseur,
                secondes=FENETRE_BLOCAGE_SECONDES,
                erreur=f"{echecs} echecs consecutifs",
            )
            # La fenetre expire : le prochain essai repart d'un compteur nul.
            self.echecs_consecutifs[fournisseur] = 0

    def _latence_moyenne(self, fournisseur):
        """Latence moyenne (None si jamais appele)."""
        lst = self.latences.get(fournisseur, [])
        if not lst:
            return None
        return sum(lst) / len(lst)

    def _fournisseurs_ordonnes(self):
        """Trie les providers par : echecs consecutifs, puis latence moyenne."""
        def cle(nom):
            echecs = self.echecs_consecutifs.get(nom, 0)
            lat = self._latence_moyenne(nom)
            # Echecs consecutifs = priorite haute (mauvaise)
            # Latence moyenne = plus c'est rapide mieux c'est
            # Jamais appele (lat=None) = neutre
            if lat is None:
                lat_rank = 999  # entre rapide (0-15) et lent (>15)
            else:
                lat_rank = lat
            return (echecs, lat_rank)
        return sorted(self.fournisseurs, key=cle)


    def demander(self, message, contexte="", historique=None, on_chunk=None):

        erreurs = []

        # Circuit breaker : les fournisseurs en echec sont ecartes par
        # disponible() pendant FENETRE_BLOCAGE_SECONDES, puis retentes.
        ordre = self._fournisseurs_ordonnes()

        for fournisseur in ordre:

            if not self.disponible(fournisseur):
                # En pause (fenetre de 5 min) : aucun essai, et le message
                # final garde sa formulation historique.
                continue

            try:
                print(f"[AI Router] Tentative : {fournisseur}")
                _t_debut = time.time()

                if fournisseur == "groq":
                    reponse = self.ai_engine._demander_groq(
                        message, contexte, historique, on_chunk=on_chunk
                    )

                elif fournisseur == "gemini":
                    reponse = self.ai_engine._demander_gemini(
                        message, contexte, historique, on_chunk=on_chunk
                    )

                elif fournisseur == "openrouter":
                    reponse = self.ai_engine._demander_openrouter(
                        message, contexte, historique, on_chunk=on_chunk
                    )

                elif fournisseur == "mistral":
                    reponse = self.ai_engine._demander_mistral(
                        message, contexte, historique, on_chunk=on_chunk
                    )

                elif fournisseur == "nvidia":
                    reponse = self.ai_engine._demander_nvidia(
                        message, contexte, historique, on_chunk=on_chunk
                    )

                else:
                    raise Exception(
                        f"{fournisseur} pas encore connecté"
                    )

                if (
                    isinstance(reponse, str)
                    and reponse.strip().casefold() == "erreur ia"
                ):
                    if getattr(self.ai_engine, "action_engagee", False):
                        # Vérifier les résultats des outils
                        resultats = getattr(self.ai_engine, "derniers_resultats_outils", [])
                        if resultats and all(r.get("statut") == "succes" and r.get("execute") for r in resultats):
                            details = []
                            for r in resultats:
                                outil = r.get("outil", "inconnu")
                                resultat = str(r.get("resultat", ""))
                                if len(resultat) > 300:
                                    resultat = resultat[:300] + "..."
                                details.append(f"{outil} : {resultat}")
                            details_str = "; ".join(details)
                            return (
                                f"Erreur IA — Actions exécutées, mais la réponse finale a échoué chez {fournisseur} (ErreurIA). "
                                f"Résultats des outils : {details_str}"
                            )
                        return (
                            "Erreur IA après exécution d'une action avec "
                            f"{fournisseur}. Fallback automatique annulé "
                            "pour éviter une double exécution."
                        )

                    erreurs.append(
                        f"{fournisseur}: réponse d'échec « erreur ia »"
                    )
                    continue

                # Succes : enregistrer latence
                self._enregistrer_latence(fournisseur, time.time() - _t_debut)
                return reponse

            except Exception as e:
                # Echec : incrementer compteur et classer la cause.
                self._enregistrer_echec(fournisseur)
                categorie = classifier_erreur(e)
                erreurs.append(
                    f"{fournisseur} "
                    f"[{CATEGORIES_FOURNISSEUR.get(categorie, categorie)}] : "
                    f"{masquer_secrets(str(e))}"
                )

                # Seuls les quotas et les indisponibilites passageres
                # justifient de bloquer le fournisseur : une cle refusee
                # doit pouvoir etre corrigee et reessayee.
                erreur = str(e).lower()
                if categorie == "quota" or "503" in erreur:
                    self.bloquer_temporairement(
                        fournisseur, erreur=masquer_secrets(str(e))
                    )

                # Si un outil a déjà été engagé, l'erreur peut être
                # survenue après une action réelle. Ne pas relancer
                # automatiquement la même demande avec un autre fournisseur.
                if getattr(self.ai_engine, "action_engagee", False):
                    # Vérifier les résultats des outils
                    resultats = getattr(self.ai_engine, "derniers_resultats_outils", [])
                    if resultats and all(r.get("statut") == "succes" and r.get("execute") for r in resultats):
                        details = []
                        for r in resultats:
                            outil = r.get("outil", "inconnu")
                            resultat = str(r.get("resultat", ""))
                            if len(resultat) > 300:
                                resultat = resultat[:300] + "..."
                            details.append(f"{outil} : {resultat}")
                        details_str = "; ".join(details)
                        return (
                            f"Erreur IA — Actions exécutées, mais la réponse finale a échoué chez {fournisseur} ({type(e).__name__}). "
                            f"Résultats des outils : {details_str}"
                        )
                    return (
                        "Erreur IA après exécution d'une action avec "
                        f"{fournisseur} : "
                        f"{type(e).__name__}: {masquer_secrets(str(e))}. "
                        "Fallback automatique annulé pour éviter "
                        "une double exécution."
                    )

                continue

        detail = (
            "\n".join(erreurs)
            if erreurs
            else "Fournisseurs temporairement bloqués (quota ou crédits), "
                 "nouvel essai dans quelques minutes."
        )
        return (
            "Toutes les IA sont indisponibles :\n"
            + detail
            + "\nEn attendant, je peux encore répondre sans IA : calculs, "
              "heure, date, espace libre, projets, tâches, mémoire."
        )
