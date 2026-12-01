"""Memoire qualifiee : fiabilite, contradictions, obsolescence, partage.

Ce module complete ``core.memory_manager`` sans le modifier. Il repond aux
objectifs de la phase 2 qui n'etaient pas couverts :

* distinguer un souvenir fiable, incertain ou obsolete ;
* gerer les mises a jour et les contradictions entre souvenirs ;
* retrouver un souvenir selon le contexte d'une demande ;
* fournir un contexte de memoire exploitable par un agent, en respectant le
  minimum de privileges (un souvenir marque prive n'est jamais transmis hors
  de l'agent memoire) ;
* ne jamais reecrire un fichier illisible et ecrire de facon atomique.

Aucun appel reseau, aucune dependance a Supabase : le stockage est un fichier
JSON du dossier memoire (``memoire_qualifiee.json``), redirige vers un dossier
isole par ``tests/conftest.py``.
"""
import json
import os
import re
import unicodedata
import uuid
from datetime import datetime, timedelta

from core import chemins

FIABLE = "fiable"
INCERTAIN = "incertain"
OBSOLETE = "obsolete"
FIABILITES = (FIABLE, INCERTAIN, OBSOLETE)

# Seul l'agent memoire recoit les souvenirs marques prives.
AGENTS_VOYANT_LES_PRIVES = frozenset({"06_memoire_ia"})

MARQUEUR_FIABILITE = {
    FIABLE: "[fiable]",
    INCERTAIN: "[a verifier]",
    OBSOLETE: "[obsolete]",
}

MOTS_VIDES = frozenset({
    "alors", "avec", "comment", "dans", "des", "est", "faire", "fait",
    "pour", "peux", "peut", "quelle", "quel", "quels", "quelles", "qui",
    "quoi", "sont", "sur", "tout", "tous", "une", "mon", "ma", "mes",
    "ton", "ta", "tes", "son", "sa", "ses", "les", "leur", "leurs",
    "cela", "ceci", "mais", "donc", "par", "pas", "plus", "que", "aux",
    "du", "de", "la", "le", "un", "et", "ou", "en", "je", "tu", "il",
    "elle", "nous", "vous", "ils", "elles", "the", "and", "for",
})


class ErreurMemoireQualifiee(Exception):
    """Fichier de memoire qualifiee present mais illisible."""


def _maintenant():
    return datetime.now().replace(microsecond=0)


def _normaliser(texte):
    texte = unicodedata.normalize("NFD", str(texte or "").casefold())
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", texte).strip()


def _mots(texte):
    return {
        mot for mot in re.findall(r"\w+", _normaliser(texte))
        if len(mot) >= 3 and mot not in MOTS_VIDES
    }


def _sujet_par_defaut(contenu):
    mots = [mot for mot in re.findall(r"\w+", _normaliser(contenu)) if mot]
    return " ".join(mots[:3])


class MemoireQualifiee:
    """Souvenirs dates, qualifies et relies entre eux.

    Le fichier est cree au premier ajout. Un fichier existant illisible
    n'est jamais ecrase : toute ecriture est refusee jusqu'a intervention
    explicite.
    """

    def __init__(self, chemin=None):
        if chemin is None:
            chemin = os.path.join(
                chemins.dossier_memoire(), "memoire_qualifiee.json"
            )
        self.chemin = chemin
        self._ecriture_autorisee = True
        self._erreur_chargement = None
        self.souvenirs = []
        try:
            self.souvenirs = self._charger()
        except ErreurMemoireQualifiee as erreur:
            self._ecriture_autorisee = False
            self._erreur_chargement = erreur

    # ------------------------------------------------------------------
    # Persistance
    # ------------------------------------------------------------------
    def _charger(self):
        try:
            with open(self.chemin, "r", encoding="utf-8") as fichier:
                donnees = json.load(fichier)
        except FileNotFoundError:
            return []
        except (OSError, UnicodeError, json.JSONDecodeError) as erreur:
            raise ErreurMemoireQualifiee(
                "Memoire qualifiee illisible (%s) : %s. Le fichier est laisse "
                "intact." % (self.chemin, erreur)
            )
        if not isinstance(donnees, dict) or not isinstance(
            donnees.get("souvenirs"), list
        ):
            raise ErreurMemoireQualifiee(
                "Structure invalide dans %s : le fichier est laisse intact."
                % self.chemin
            )
        return donnees["souvenirs"]

    def _ecrire(self):
        if not self._ecriture_autorisee:
            raise ErreurMemoireQualifiee(
                "Ecriture refusee : la memoire qualifiee n'a pas ete chargee "
                "(%s)." % self.chemin
            )
        dossier = os.path.dirname(self.chemin)
        if dossier:
            os.makedirs(dossier, exist_ok=True)
        temporaire = self.chemin + ".tmp"
        with open(temporaire, "w", encoding="utf-8") as fichier:
            json.dump(
                {"souvenirs": self.souvenirs}, fichier,
                indent=2, ensure_ascii=False
            )
            fichier.flush()
            os.fsync(fichier.fileno())
        os.replace(temporaire, self.chemin)

    def etat(self):
        return {
            "chemin": self.chemin,
            "nb_souvenirs": len(self.souvenirs),
            "ecriture_autorisee": self._ecriture_autorisee,
            "erreur": (
                str(self._erreur_chargement) if self._erreur_chargement else None
            ),
        }

    # ------------------------------------------------------------------
    # Ecriture qualifiee
    # ------------------------------------------------------------------
    def _trouver(self, identifiant):
        for souvenir in self.souvenirs:
            if souvenir.get("id") == identifiant:
                return souvenir
        return None

    def ajouter(
        self, contenu, categorie="connaissances", fiabilite=INCERTAIN,
        source="", prive=False, duree_validite_jours=None, sujet=None,
    ):
        """Ajoute un souvenir qualifie et signale toute contradiction.

        Retourne ``{"souvenir": ..., "doublon": bool, "contradictions": [...]}``.
        """
        if fiabilite not in FIABILITES:
            raise ValueError(
                "Fiabilite invalide : %r (attendu : %s)"
                % (fiabilite, ", ".join(FIABILITES))
            )
        if not isinstance(contenu, str) or len(_normaliser(contenu)) < 3:
            raise ValueError("Le contenu du souvenir est vide ou trop court.")

        sujet = _normaliser(sujet) if sujet else _sujet_par_defaut(contenu)
        maintenant = _maintenant()

        for existant in self.souvenirs:
            if (
                _normaliser(existant.get("contenu")) == _normaliser(contenu)
                and _normaliser(existant.get("sujet")) == sujet
            ):
                return {
                    "souvenir": existant, "doublon": True, "contradictions": []
                }

        expires = None
        if duree_validite_jours is not None:
            expires = (
                maintenant + timedelta(days=int(duree_validite_jours))
            ).isoformat(timespec="seconds")

        contradictions = [
            existant["id"]
            for existant in self.souvenirs
            if _normaliser(existant.get("sujet")) == sujet
            and self.statut(existant, maintenant) != OBSOLETE
        ]

        souvenir = {
            "id": str(uuid.uuid4())[:8],
            "categorie": categorie,
            "contenu": contenu.strip(),
            "sujet": sujet,
            "fiabilite": fiabilite,
            "source": source,
            "prive": bool(prive),
            "date_ajout": maintenant.isoformat(timespec="seconds"),
            "expire_le": expires,
            "remplace_par": None,
        }
        souvenir["contredit"] = list(contradictions)

        for identifiant in contradictions:
            ancien = self._trouver(identifiant)
            if ancien is not None and souvenir["id"] not in (
                ancien.get("contredit") or []
            ):
                ancien.setdefault("contredit", []).append(souvenir["id"])

        self.souvenirs.append(souvenir)
        self._ecrire()
        return {
            "souvenir": souvenir, "doublon": False,
            "contradictions": contradictions,
        }

    def mettre_a_jour(
        self, identifiant, contenu=None, fiabilite=None, prive=None
    ):
        """Corrige un souvenir existant ; l'ancien contenu reste trace."""
        souvenir = self._trouver(identifiant)
        if souvenir is None:
            return None
        if fiabilite is not None:
            if fiabilite not in FIABILITES:
                raise ValueError("Fiabilite invalide : %r" % (fiabilite,))
            souvenir["fiabilite"] = fiabilite
        if prive is not None:
            souvenir["prive"] = bool(prive)
        if contenu is not None:
            if len(_normaliser(contenu)) < 3:
                raise ValueError("Le nouveau contenu est vide ou trop court.")
            souvenir.setdefault("historique", []).append({
                "contenu": souvenir.get("contenu"),
                "date": _maintenant().isoformat(timespec="seconds"),
            })
            souvenir["contenu"] = contenu.strip()
            for identifiant_contredit in souvenir.get("contredit", []):
                autre = self._trouver(identifiant_contredit)
                if autre is not None:
                    autre["contredit"] = [
                        x for x in autre.get("contredit", [])
                        if x != identifiant
                    ]
            souvenir["contredit"] = [
                autre["id"]
                for autre in self.souvenirs
                if autre.get("id") != identifiant
                and _normaliser(autre.get("sujet")) == _normaliser(
                    souvenir.get("sujet")
                )
                and self.statut(autre) != OBSOLETE
            ]
        self._ecrire()
        return souvenir

    def resoudre_contradiction(self, identifiant_garde, identifiant_remplace):
        """Rend obsolete le souvenir remplace par une version plus fiable."""
        garde = self._trouver(identifiant_garde)
        remplace = self._trouver(identifiant_remplace)
        if garde is None or remplace is None:
            return None
        remplace["fiabilite"] = OBSOLETE
        remplace["remplace_par"] = identifiant_garde
        remplace["contredit"] = []
        self._ecrire()
        return remplace

    # ------------------------------------------------------------------
    # Lecture qualifiee
    # ------------------------------------------------------------------
    def statut(self, souvenir, maintenant=None):
        """Statut effectif : ``fiable``, ``incertain`` ou ``obsolete``."""
        maintenant = maintenant or _maintenant()
        if souvenir.get("fiabilite") == OBSOLETE:
            return OBSOLETE
        expire_le = souvenir.get("expire_le")
        if expire_le:
            try:
                if datetime.fromisoformat(expire_le) <= maintenant:
                    return OBSOLETE
            except (TypeError, ValueError):
                return OBSOLETE
        return souvenir.get("fiabilite", INCERTAIN)

    def contradictions(self, maintenant=None):
        """Paires de souvenirs actifs qui se contredisent sur un meme sujet."""
        actifs = {}
        for souvenir in self.souvenirs:
            if self.statut(souvenir, maintenant) == OBSOLETE:
                continue
            actifs.setdefault(
                _normaliser(souvenir.get("sujet")), []
            ).append(souvenir["id"])
        return [
            ids for ids in actifs.values() if len(ids) > 1
        ]

    def souvenirs_utilisables(self, maintenant=None):
        return [
            souvenir for souvenir in self.souvenirs
            if self.statut(souvenir, maintenant) != OBSOLETE
        ]

    def rechercher(self, requete, limite=5, maintenant=None):
        """Souvenirs actifs les plus proches de la requete, fiabilite comprise."""
        mots = _mots(requete)
        scores = []
        for souvenir in self.souvenirs_utilisables(maintenant):
            mots_souvenir = _mots(souvenir.get("contenu")) | _mots(
                souvenir.get("sujet")
            )
            communs = mots & mots_souvenir
            if not communs:
                continue
            score = len(communs)
            if self.statut(souvenir, maintenant) == FIABLE:
                score += 1
            scores.append((score, souvenir))
        scores.sort(key=lambda couple: (-couple[0], couple[1]["date_ajout"]))
        return [souvenir for _, souvenir in scores[:limite]]

    def contexte_pour_agent(
        self, agent, requete="", limite=5, maintenant=None
    ):
        """Contexte texte pour un agent, filtre par privileges et fiabilite.

        Les souvenirs prives ne sortent jamais vers un agent autre que
        l'agent memoire ; les souvenirs obsoletes ne sortent jamais.
        """
        souvenirs = self.rechercher(requete, limite=limite * 3, maintenant=maintenant)
        lignes = []
        for souvenir in souvenirs:
            if souvenir.get("prive") and agent not in AGENTS_VOYANT_LES_PRIVES:
                continue
            marqueur = MARQUEUR_FIABILITE.get(
                self.statut(souvenir, maintenant), "[a verifier]"
            )
            texte = "%s %s" % (marqueur, souvenir.get("contenu"))
            if souvenir.get("prive"):
                texte += " (prive)"
            lignes.append(texte)
            if len(lignes) >= limite:
                break
        return lignes


def contexte_memoire_pour_agent(agent, requete, limite=5, memoire=None):
    """Contexte de memoire qualifiee pour un agent, jamais bloquant.

    Retourne une liste vide si la memoire est indisponible : une demande ne
    doit jamais echouer a cause de la memoire.
    """
    try:
        instance = memoire if memoire is not None else MemoireQualifiee()
        return instance.contexte_pour_agent(agent, requete, limite=limite)
    except Exception:
        return []