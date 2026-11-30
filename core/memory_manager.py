import json
import logging
import os
import re
import unicodedata

from core import chemins

DOSSIER_MEMOIRE = chemins.dossier_memoire()

CATEGORIES_MEMOIRE = (
    "souvenirs", "notes", "historique", "projets",
    "decisions", "preferences", "connaissances", "erreurs",
)

# Etats du fichier de memoire, mesures a la lecture. Ils sont distincts pour
# qu'une erreur de lecture ou une corruption ne soit jamais confondue avec une
# absence de fichier (qui seule autorise une initialisation).
ETAT_ABSENT = "absent"
ETAT_VIDE = "vide"
ETAT_JSON_INVALIDE = "json_invalide"
ETAT_STRUCTURE_INVALIDE = "structure_invalide"
ETAT_ERREUR_LECTURE = "erreur_lecture"
ETAT_VALIDE = "valide"
ETAT_ABSENT_INDEX_NON_VIDE = "absent_index_non_vide"

logger = logging.getLogger(__name__)


def _execution_termux():
    """Vrai sur Termux, ou l'absence de memory.json peut etre une perte locale.

    Sur un serveur ou dans un conteneur (Velixir, CI), ``memory.json`` est
    ignore par Git : son absence est normale et ne doit pas bloquer la
    premiere initialisation. Sur le telephone, l'absence du fichier alors que
    l'index contient des echanges reste traitee comme une anomalie.
    """
    return (
        "com.termux" in os.environ.get("PREFIX", "")
        or os.path.isdir("/data/data/com.termux")
    )


class ErreurMemoire(Exception):
    """Erreur de persistance de la memoire, toujours signalee."""

    def __init__(self, message, etat=None, chemin=None):
        super().__init__(message)
        self.etat = etat
        self.chemin = chemin


class MemoireEndommagee(ErreurMemoire):
    """Fichier present mais vide, illisible, invalide ou incoherent."""


class EcritureMemoireRefusee(ErreurMemoire):
    """Ecriture refusee pour ne pas ecraser une memoire non chargee."""


class MemoryManager:
    def __init__(self):
        dossier_memoire = os.path.abspath(DOSSIER_MEMOIRE)
        self.chemin = os.path.join(dossier_memoire, "memory.json")
        self.chemin_archive = os.path.join(dossier_memoire, "historique_archive.json")
        self.limite_historique = 200
        self.creation_initiale = False
        self.etat_chargement = None
        self.erreur_chargement = None
        self._ecriture_autorisee = True
        self.memoire = {}
        try:
            self.memoire = self.charger()
        except ErreurMemoire as erreur:
            # Aucune initialisation silencieuse : la memoire reste indisponible,
            # les ecritures sont refusees et le fichier existant reste intact.
            self._ecriture_autorisee = False
            self.erreur_chargement = erreur
            logger.critical(
                "Memoire indisponible (%s) : %s", erreur.etat, erreur
            )
        self._assurer_categories()

    def _lire_fichier(self):
        """Retourne (etat, donnees, erreur). Ne cree, ne modifie, ne leve rien."""
        try:
            with open(self.chemin, "rb") as fichier:
                brut = fichier.read()
        except FileNotFoundError:
            return ETAT_ABSENT, None, None
        except (OSError, ValueError) as erreur:
            return ETAT_ERREUR_LECTURE, None, erreur

        if not brut.strip():
            return ETAT_VIDE, None, None

        try:
            texte = brut.decode("utf-8")
        except UnicodeDecodeError as erreur:
            return ETAT_ERREUR_LECTURE, None, erreur

        try:
            donnees = json.loads(texte)
        except json.JSONDecodeError as erreur:
            return ETAT_JSON_INVALIDE, None, erreur

        if not isinstance(donnees, dict):
            return ETAT_STRUCTURE_INVALIDE, None, TypeError(
                "structure attendue : objet JSON, recu : %s"
                % type(donnees).__name__
            )

        return ETAT_VALIDE, donnees, None

    def _verifier_index_avant_creation(self):
        """Etat de l'index de recherche, sans le creer ni le modifier."""
        try:
            from core import memory_index
            etat, nombre = memory_index.etat_index()
            return etat, nombre, None
        except Exception as erreur:  # index absent ou module indisponible
            return "illisible", None, erreur

    def charger(self):
        etat, donnees, erreur = self._lire_fichier()
        self.erreur_chargement = erreur

        if etat == ETAT_ABSENT:
            etat_index, nombre, erreur_index = self._verifier_index_avant_creation()
            if etat_index == "ok" and nombre:
                if not _execution_termux():
                    # Deploiement neuf : l'index est versionne mais memory.json
                    # est ignore par Git. Aucun fichier de memoire n'existe
                    # (rien n'est ecrase) : on initialise une memoire vide.
                    self.etat_chargement = ETAT_ABSENT
                    self.creation_initiale = True
                    logger.warning(
                        "Fichier de memoire absent (%s) sur un deploiement sans "
                        "memoire locale, alors que l'index contient %d "
                        "echange(s) : initialisation d'une memoire neuve. "
                        "Aucun fichier existant n'est ecrase et l'index n'est "
                        "ni efface ni modifie.", self.chemin, nombre,
                    )
                    return {}
                self.etat_chargement = ETAT_ABSENT_INDEX_NON_VIDE
                raise MemoireEndommagee(
                    "Fichier de memoire absent alors que l'index de recherche "
                    "contient %d echange(s) : %s. Aucune memoire vide n'est "
                    "creee automatiquement ; une restauration explicite est "
                    "necessaire." % (nombre, self.chemin),
                    ETAT_ABSENT_INDEX_NON_VIDE, self.chemin,
                )
            if etat_index == "illisible":
                self.etat_chargement = ETAT_ABSENT_INDEX_NON_VIDE
                raise MemoireEndommagee(
                    "Fichier de memoire absent et index de recherche illisible "
                    "(%s) : aucune memoire vide n'est creee par precaution."
                    % (erreur_index,),
                    ETAT_ABSENT_INDEX_NON_VIDE, self.chemin,
                )
            self.etat_chargement = ETAT_ABSENT
            self.creation_initiale = True
            logger.warning(
                "Fichier de memoire absent (%s) : initialisation d'une memoire "
                "neuve. Aucun fichier existant n'est ecrase et aucun index de "
                "recherche n'est present.", self.chemin,
            )
            return {}

        self.etat_chargement = etat

        if etat == ETAT_VIDE:
            raise MemoireEndommagee(
                "Fichier de memoire vide (0 octet utile) : %s. Il est laisse "
                "intact et n'est pas reinitialise." % self.chemin,
                etat, self.chemin,
            )

        if etat == ETAT_JSON_INVALIDE:
            raise MemoireEndommagee(
                "JSON invalide dans %s : %s. Le fichier est laisse intact et "
                "n'est pas reinitialise." % (self.chemin, erreur),
                etat, self.chemin,
            )

        if etat == ETAT_STRUCTURE_INVALIDE:
            raise MemoireEndommagee(
                "Structure invalide dans %s : %s. Le fichier est laisse intact."
                % (self.chemin, erreur),
                etat, self.chemin,
            )

        if etat == ETAT_ERREUR_LECTURE:
            raise MemoireEndommagee(
                "Lecture impossible de %s : %s. Le fichier n'est ni remplace "
                "ni reinitialise." % (self.chemin, erreur),
                etat, self.chemin,
            )

        return donnees

    def _ecrire_json_atomique(self, chemin, donnees):
        os.makedirs(os.path.dirname(chemin), exist_ok=True)
        temporaire = chemin + ".tmp"
        with open(temporaire, "w", encoding="utf-8") as fichier:
            json.dump(donnees, fichier, indent=4, ensure_ascii=False)
            fichier.flush()
            os.fsync(fichier.fileno())
        os.replace(temporaire, chemin)

    def sauvegarder(self):
        if not self._ecriture_autorisee:
            raise EcritureMemoireRefusee(
                "Ecriture memoire refusee : le fichier n'a pas pu etre charge "
                "(%s). Il est laisse intact : %s"
                % (self.etat_chargement, self.chemin),
                self.etat_chargement, self.chemin,
            )
        self._ecrire_json_atomique(self.chemin, self.memoire)

    @staticmethod
    def _cle_echange(echange):
        """Cle de deduplication d'un echange (question + reponse + date)."""
        if not isinstance(echange, dict):
            return None
        return (
            str(echange.get("question", "")),
            str(echange.get("reponse", "")),
            str(echange.get("timestamp", echange.get("date", ""))),
        )

    def _archiver_anciens_echanges(self):
        historique = self.memoire.get("historique", [])
        if not isinstance(historique, list) or len(historique) <= self.limite_historique:
            return

        anciens = historique[:-self.limite_historique]
        recents = historique[-self.limite_historique:]

        archive = []
        archive_existante = os.path.exists(self.chemin_archive)
        if archive_existante:
            try:
                with open(self.chemin_archive, "r", encoding="utf-8") as fichier:
                    archive_lue = json.load(fichier)
            except (OSError, UnicodeError, json.JSONDecodeError) as erreur:
                logger.error(
                    "Lecture de l'archive impossible (%s) : archivage annule "
                    "pour eviter toute perte d'echanges.", erreur,
                )
                return
            if not isinstance(archive_lue, list) or not all(
                isinstance(echange, dict) for echange in archive_lue
            ):
                logger.error(
                    "Archive invalide (%s) : archivage annule pour eviter "
                    "toute perte d'echanges.", self.chemin_archive,
                )
                return
            archive = list(archive_lue)

        archive_precedente = list(archive)

        # Deduplication : evite les doublons lors d'une nouvelle tentative
        # (echec precedent, reprise, etc.).
        cles = {
            self._cle_echange(echange)
            for echange in archive
            if self._cle_echange(echange) is not None
        }
        anciens_uniques = []
        for echange in anciens:
            cle = self._cle_echange(echange)
            if cle is not None and cle in cles:
                continue
            anciens_uniques.append(echange)
            if cle is not None:
                cles.add(cle)

        nouvelle_archive = archive + anciens_uniques

        try:
            self._ecrire_json_atomique(self.chemin_archive, nouvelle_archive)
        except Exception as erreur:
            logger.error(
                "Ecriture de l'archive echouee (%s) : aucun echange n'est "
                "perdu, l'historique reste intact.", erreur,
            )
            return

        historique_precedent = list(historique)
        self.memoire["historique"] = recents
        try:
            self.sauvegarder()
        except Exception as erreur:
            # Restauration : historique et archive reviennent a l'etat precedent.
            self.memoire["historique"] = historique_precedent
            try:
                self._ecrire_json_atomique(
                    self.chemin_archive, archive_precedente
                )
            except Exception as erreur2:
                logger.critical(
                    "Rollback de l'archive echoue (%s) : l'archive peut "
                    "contenir des echanges en double, mais aucun echange "
                    "n'est perdu.", erreur2,
                )
            logger.error(
                "Sauvegarde de la memoire echouee apres archivage (%s) : "
                "historique restaure, aucun echange perdu.", erreur,
            )

    def _assurer_categories(self):
        modifie = False
        for cat in CATEGORIES_MEMOIRE:
            if cat not in self.memoire:
                self.memoire[cat] = []
                modifie = True
        if modifie and self._ecriture_autorisee:
            self.sauvegarder()

    def est_disponible(self):
        """Vrai si la memoire a ete chargee et que les ecritures sont permises."""
        return self._ecriture_autorisee

    def etat(self):
        """Diagnostic de la persistance, sans aucune ecriture."""
        return {
            "chemin": self.chemin,
            "etat": self.etat_chargement,
            "ecriture_autorisee": self._ecriture_autorisee,
            "creation_initiale": self.creation_initiale,
            "erreur": str(self.erreur_chargement) if self.erreur_chargement else None,
            "categories": {
                categorie: len(valeur)
                for categorie, valeur in self.memoire.items()
                if isinstance(valeur, list)
            },
        }

    def ajouter_souvenir(self, souvenir):
        self.memoire["souvenirs"].append(souvenir)
        self.sauvegarder()

    def ajouter_echange(self, question, reponse):
        self.memoire["historique"].append({
            "question": question,
            "reponse": reponse
        })
        if len(self.memoire["historique"]) > self.limite_historique:
            self._archiver_anciens_echanges()
            if len(self.memoire["historique"]) > self.limite_historique:
                self.sauvegarder()
        else:
            self.sauvegarder()
        # Sync auto : indexer directement le nouvel echange
        try:
            from core import memory_index
            memory_index.indexer_echange(question, reponse)
        except Exception:
            pass


    def obtenir_historique_recent(self, nombre=5):
        return self.memoire["historique"][-nombre:]

    def memoriser(self, categorie, contenu):
        categories_valides = ["projets", "decisions", "preferences", "connaissances", "erreurs"]
        if categorie not in categories_valides:
            return f"Erreur : categorie invalide. Categories possibles : {', '.join(categories_valides)}"

        def _norm(texte):
            texte = unicodedata.normalize("NFD", str(texte).casefold().replace("’", "'"))
            return "".join(c for c in texte if unicodedata.category(c) != "Mn").strip()

        contenu_norm = _norm(contenu)
        if len(contenu_norm) < 3 or re.match(
            r"(je peux (aider|fournir|apprendre|detecter|vous)|mon role est|"
            r"je suis partenaire|sous-titrage|l'utilisateur demande a plusieurs reprises)",
            contenu_norm,
        ):
            return "Information ignoree : ce n'est pas un fait utile sur l'utilisateur."
        for existant in self.memoire[categorie]:
            if _norm(existant) == contenu_norm:
                return f"Information deja presente dans {categorie}, pas de doublon ajoute."

        if contenu in self.memoire[categorie]:
            return f"Information deja presente dans {categorie}, pas de doublon ajoute."

        self.memoire[categorie].append(contenu)
        self.sauvegarder()
        return f"Information memorisee dans la categorie '{categorie}'."

    def rechercher_souvenir(self, mot_cle):
        def normaliser(texte):
            texte = unicodedata.normalize("NFD", str(texte).casefold())
            return "".join(
                caractere for caractere in texte
                if unicodedata.category(caractere) != "Mn"
            )

        mot_cle_normalise = normaliser(mot_cle).strip()
        if not mot_cle_normalise:
            return "Aucune information trouvee pour ce mot-cle."

        resultats = []
        categories = [
            "projets", "decisions", "preferences",
            "connaissances", "erreurs"
        ]

        for categorie in categories:
            for item in self.memoire.get(categorie, []):
                if mot_cle_normalise in normaliser(item):
                    resultat = f"[{categorie}] {item}"
                    if resultat not in resultats:
                        resultats.append(resultat)

        # Complement : recherche par pertinence dans l'historique (FTS5)
        try:
            from core import memory_index
            historiques = memory_index.rechercher(mot_cle, limite=3)
            for h in historiques:
                q = h.get("question", "")
                r = h.get("reponse", "")[:200]
                ligne = f"[historique] Q: {q} | R: {r}"
                if ligne not in resultats:
                    resultats.append(ligne)
        except Exception:
            pass

        if not resultats:
            return "Aucune information trouvee pour ce mot-cle."

        return "\n".join(resultats)

    def rechercher_souvenirs_pertinents(self, question, limite=5):
        """Retrouve les souvenirs les plus pertinents pour une question."""
        def normaliser(texte):
            texte = unicodedata.normalize("NFD", str(texte).casefold())
            return "".join(
                caractere for caractere in texte
                if unicodedata.category(caractere) != "Mn"
            )

        def racine(mot):
            # Pluriel simple : "projets" -> "projet".
            if len(mot) > 3 and mot.endswith(("s", "x")):
                return mot[:-1]
            return mot

        mots_vides = {
            "alors", "avec", "comment", "dans", "des", "est", "faire",
            "fait", "pour", "peux", "peut", "quelle", "quelles", "quel",
            "quels", "qui", "quoi", "sont", "sur", "tout", "tous",
            "une", "uniquement", "mon", "ma", "mes", "ton", "ta", "tes",
            "son", "sa", "ses", "les", "leur", "leurs", "cela", "ceci",
            "mais", "donc", "par", "pas", "plus", "que", "aux",
            "du", "de", "la", "le", "un", "et", "ou", "en",
            "je", "tu", "il", "elle", "nous", "vous", "ils", "elles"
        }

        mots_question = {
            racine(mot) for mot in re.findall(r"\w+", normaliser(question))
            if len(mot) >= 3 and mot not in mots_vides
        }
        if not mots_question or limite <= 0:
            return []

        categories = (
            "projets", "decisions", "preferences",
            "connaissances", "erreurs", "souvenirs", "notes"
        )
        resultats = []

        for categorie in categories:
            # Si la question nomme la categorie ("mes preferences"),
            # ses elements sont retournes meme sans mot en commun.
            categorie_visee = racine(categorie) in mots_question
            for item in self.memoire.get(categorie, []):
                texte = normaliser(item)
                mots_item = {racine(mot) for mot in re.findall(r"\w+", texte)}
                correspondances = mots_question & mots_item
                if not correspondances and not categorie_visee:
                    continue

                score = len(correspondances)
                if any(mot in texte for mot in mots_question if len(mot) >= 5):
                    score += 1
                if categorie_visee:
                    score += 1

                resultats.append({
                    "score": score,
                    "texte": f"[{categorie}] {item}"
                })

        resultats.sort(key=lambda resultat: resultat["score"], reverse=True)
        return [resultat["texte"] for resultat in resultats[:limite]]
