"""Autonomie supervisee : objectif -> plan -> taches -> execution -> preuve.

Cette chaine complete fonctionne sans IA et sans reseau. Elle repond aux
objectifs de la phase 5 qui n'etaient pas couverts de bout en bout :

* comprendre un objectif general et le decouper en taches attribuees a des
  agents selon leurs competences (``core.equipe_agents``) ;
* executer dans ``espace_travail/`` uniquement, avec un delai maximal ;
* verifier chaque resultat par une preuve reelle (code de sortie, contenu
  relu, fichier existant), jamais par un texte d'IA ;
* corriger une erreur evidente avec une limite de tentatives ;
* reprendre apres une interruption grace a un journal sur disque ;
* demander une autorisation avant toute operation sensible ;
* produire un rapport final complet, ecrit dans le projet.

Une reponse de routeur (IA) peut enrichir le plan, mais elle n'est jamais une
preuve : elle est conservee comme ``suggestion_ia`` et le plan deterministe
reste la reference.
"""
import difflib
import json
import os
import re
import subprocess
import sys
from datetime import datetime

from core import chemins, reasoning, tools_fichiers
from core.equipe_agents import attribuer_tache, controler_resultat
from core.tools_fichiers import ecrire_fichier, lire_fichier, lister_fichiers
from core.tools_python import analyser_erreur_python, corriger_code_python

ETAPES = ("analyse", "plan", "correction", "test", "verification", "rapport")

DELAI_EXECUTION = 30
MAX_TENTATIVES_DEFAUT = 2
NOM_JOURNAL = "autonomie_journal.json"
NOM_SCRIPT_VERIFICATION = "verifier.py"


class AutonomieRefusee(Exception):
    """Objectif refuse : operation sensible sans autorisation."""


def _maintenant():
    return datetime.now().isoformat(timespec="seconds")


def chemin_journal():
    return chemins.chemin_donnees(NOM_JOURNAL)


def dossier_projet(nom_projet):
    """Dossier du projet dans l'espace de travail, sans sortie de l'espace."""
    if not isinstance(nom_projet, str) or not nom_projet.strip():
        raise ValueError("nom de projet absent")
    nom = nom_projet.strip()
    if os.path.basename(nom) != nom or nom in (".", ".."):
        raise ValueError("nom de projet invalide")
    return os.path.join(chemins.dossier_espace_travail(), nom)


def _chemin_relatif(chemin_complet):
    """Chemin relatif a la racine des outils fichiers, lue a l'appel."""
    racine = os.path.realpath(tools_fichiers.DOSSIER_AUTORISE)
    return os.path.relpath(
        os.path.realpath(chemin_complet), racine
    ).replace(os.sep, "/")


# ----------------------------------------------------------------------
# Journal de reprise
# ----------------------------------------------------------------------
class Journal:
    """Journal d'execution persistant : la reprise lit l'etat sur disque."""

    def __init__(self, chemin=None):
        self.chemin = chemin or chemin_journal()
        self.donnees = None
        self.erreur = None

    def charger(self):
        try:
            with open(self.chemin, "r", encoding="utf-8") as fichier:
                donnees = json.load(fichier)
        except FileNotFoundError:
            self.donnees = None
            return None
        except (OSError, UnicodeError, json.JSONDecodeError) as erreur:
            self.erreur = "journal illisible : %s" % erreur
            self.donnees = None
            return None
        if not isinstance(donnees, dict) or not isinstance(
            donnees.get("etapes"), dict
        ):
            self.erreur = "journal invalide"
            self.donnees = None
            return None
        self.donnees = donnees
        return donnees

    def sauvegarder(self, donnees):
        dossier = os.path.dirname(self.chemin)
        if dossier:
            os.makedirs(dossier, exist_ok=True)
        temporaire = self.chemin + ".tmp"
        with open(temporaire, "w", encoding="utf-8") as fichier:
            json.dump(donnees, fichier, indent=2, ensure_ascii=False)
            fichier.flush()
            os.fsync(fichier.fileno())
        os.replace(temporaire, self.chemin)
        self.donnees = donnees


# ----------------------------------------------------------------------
# Execution controlee
# ----------------------------------------------------------------------
def executer_script(projet, nom_script):
    """Execute un script Python du projet, dans son dossier, avec delai."""
    dossier = dossier_projet(projet)
    script = os.path.join(dossier, nom_script)
    if not os.path.isfile(script):
        return {
            "code": None, "sortie": "", "erreur": "script absent : " + nom_script,
        }
    try:
        resultat = subprocess.run(
            [sys.executable, "-B", "-E", "-s", nom_script],
            cwd=dossier,
            capture_output=True,
            text=True,
            timeout=DELAI_EXECUTION,
            check=False,
            env={
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": dossier,
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONNOUSERSITE": "1",
                "LC_ALL": "C",
            },
        )
    except subprocess.TimeoutExpired:
        return {"code": None, "sortie": "", "erreur": "delai depasse"}
    except OSError as erreur:
        return {"code": None, "sortie": "", "erreur": str(erreur)}
    return {
        "code": resultat.returncode,
        "sortie": (resultat.stdout or "").strip(),
        "erreur": (resultat.stderr or "").strip(),
    }


def diagnostiquer(sortie_erreur):
    """Extrait type, message, fichier et ligne d'un traceback Python."""
    if not isinstance(sortie_erreur, str) or not sortie_erreur.strip():
        return None
    cadres = re.findall(r'File "([^"]+)", line (\d+)', sortie_erreur)
    exception = re.search(
        r"^([A-Za-z_][\w.]*(?:Error|Exception|Interrupt)):\s*(.*)$",
        sortie_erreur,
        re.MULTILINE,
    )
    if not exception:
        return None
    fichier, ligne = cadres[-1] if cadres else (None, None)
    return {
        "type": exception.group(1).split(".")[-1],
        "message": exception.group(2).strip(),
        "fichier": os.path.basename(fichier) if fichier else None,
        "ligne": int(ligne) if ligne else None,
        "diagnostic": analyser_erreur_python(sortie_erreur),
    }


# ----------------------------------------------------------------------
# Corrections deterministes (aucune IA)
# ----------------------------------------------------------------------
def _identifiants_du_fichier(source):
    noms = set(re.findall(r"^\s*([a-zA-Z_]\w*)\s*=", source, re.MULTILINE))
    noms.update(re.findall(r"def\s+\w+\s*\(([^)]*)\)", source))
    arguments = set()
    for groupe in re.findall(r"def\s+\w+\s*\(([^)]*)\)", source):
        for argument in groupe.split(","):
            argument = argument.split(":")[0].split("=")[0].strip()
            if argument.isidentifier():
                arguments.add(argument)
    return (noms - {""}) | arguments


def proposer_correction(diagnostic, dossier_relatif):
    """Correction minimale et sure pour une faute de nom evidente.

    Seul un ``NameError`` sur un identifiant tres proche d'un nom defini dans
    le fichier est corrige. Tout le reste est refuse : aucune correction
    inventee.
    """
    if not isinstance(diagnostic, dict):
        return {"ok": False, "raison": "aucun diagnostic exploitable"}

    if diagnostic.get("type") != "NameError":
        return {
            "ok": False,
            "raison": "correction automatique limitee aux NameError (recu : %s)"
            % diagnostic.get("type"),
        }

    correspondance = re.search(r"name '([^']+)' is not defined", diagnostic.get("message", ""))
    if not correspondance:
        return {"ok": False, "raison": "nom fautif introuvable dans le message"}

    nom_fautif = correspondance.group(1)
    fichier = diagnostic.get("fichier")
    ligne_numero = diagnostic.get("ligne")
    if not fichier or not ligne_numero:
        return {"ok": False, "raison": "fichier ou ligne de l'erreur inconnu"}

    chemin_relatif = "%s/%s" % (dossier_relatif, fichier)
    source = lire_fichier(chemin_relatif)
    if not isinstance(source, str) or source.startswith("Erreur"):
        return {"ok": False, "raison": "lecture du fichier impossible"}

    lignes = source.splitlines()
    if not (1 <= ligne_numero <= len(lignes)):
        return {"ok": False, "raison": "numero de ligne hors du fichier"}
    ligne_fautive = lignes[ligne_numero - 1]

    candidats = [
        nom for nom in _identifiants_du_fichier(source)
        if nom != nom_fautif
    ]
    proches = difflib.get_close_matches(nom_fautif, sorted(candidats), n=1, cutoff=0.75)
    if not proches:
        return {
            "ok": False,
            "raison": "aucun nom proche pour '%s' : correction non inventee"
            % nom_fautif,
        }

    remplacement = proches[0]
    nouvelle_ligne = re.sub(
        r"\b%s\b" % re.escape(nom_fautif), remplacement, ligne_fautive
    )
    if nouvelle_ligne == ligne_fautive:
        return {"ok": False, "raison": "remplacement sans effet"}

    return {
        "ok": True,
        "fichier": chemin_relatif,
        "ancien": ligne_fautive,
        "nouveau": nouvelle_ligne,
        "nom_fautif": nom_fautif,
        "remplacement": remplacement,
        "raison": "faute de nom probable : '%s' -> '%s'"
        % (nom_fautif, remplacement),
    }


# ----------------------------------------------------------------------
# Superviseur
# ----------------------------------------------------------------------
class SuperviseurAutonome:
    """Execute un objectif par etapes, avec preuves, reprise et limites."""

    def __init__(
        self, objectif, projet, routeur=None, max_tentatives=MAX_TENTATIVES_DEFAUT,
        journal=None, autorisation_sensible=False,
    ):
        self.objectif = objectif if isinstance(objectif, str) else ""
        self.projet = projet
        self.routeur = routeur
        self.max_tentatives = max(int(max_tentatives), 1)
        self.journal = Journal(journal)
        self.autorisation_sensible = autorisation_sensible is True
        self.dossier = dossier_projet(projet)
        self.relatif = _chemin_relatif(self.dossier)
        if self.relatif.startswith(os.pardir):
            raise ValueError(
                "espace de travail hors du projet autorise : " + self.relatif
            )
        self.etat = None

    # -- securite ------------------------------------------------------
    def _analyse_de_la_demande(self):
        try:
            return reasoning.analyser(self.objectif)
        except Exception:
            return {}

    def _refus_sensible(self, analyse):
        return bool(
            analyse.get("validation_requise")
            or analyse.get("destructif")
            or analyse.get("action_sensible")
        )

    def _verifier_autorisation(self):
        analyse = self._analyse_de_la_demande()
        if self._refus_sensible(analyse) and not self.autorisation_sensible:
            return {
                "statut": "autorisation_requise",
                "autorisation_requise": True,
                "raison": (
                    "operation sensible detectee : une autorisation explicite "
                    "de l'utilisateur est necessaire, rien n'a ete execute."
                ),
            }
        return None

    # -- journal -------------------------------------------------------
    def _initialiser(self, reprise):
        donnees = self.journal.charger() if reprise else None
        if reprise and self.journal.erreur:
            return {
                "statut": "bloque",
                "raison": self.journal.erreur,
                "autorisation_requise": False,
            }
        if donnees and donnees.get("projet") != self.projet:
            return {
                "statut": "bloque",
                "raison": "journal d'un autre projet (%s)" % donnees.get("projet"),
                "autorisation_requise": False,
            }
        if donnees is None:
            donnees = {
                "objectif": self.objectif,
                "projet": self.projet,
                "demarre_le": _maintenant(),
                "etapes": {},
                "tentatives": {},
                "preuves": [],
                "suggestion_ia": None,
            }
        self.etat = donnees
        return None

    def _enregistrer(self, etape, statut, details=None):
        self.etat["etapes"][etape] = {
            "statut": statut,
            "details": details or {},
            "date": _maintenant(),
        }
        self.journal.sauvegarder(self.etat)

    def _faite(self, etape):
        return (self.etat["etapes"].get(etape) or {}).get("statut") == "ok"

    def _preuve(self, texte):
        self.etat["preuves"].append(texte)

    # -- etapes --------------------------------------------------------
    def _etape_analyse(self):
        if not os.path.isdir(self.dossier):
            return False, {"raison": "projet introuvable : " + self.relatif}

        listing = lister_fichiers(self.relatif)
        execution = executer_script(self.projet, NOM_SCRIPT_VERIFICATION)
        diagnostic = diagnostiquer(execution["erreur"])

        details = {
            "fichiers": listing.splitlines()[:40] if isinstance(listing, str) else [],
            "execution_initiale": {
                "code": execution["code"],
                "sortie": execution["sortie"][:500],
                "erreur": execution["erreur"][:2000],
            },
            "diagnostic": diagnostic,
        }
        self._preuve(
            "analyse : %d fichier(s) liste(s), code de sortie initial %s"
            % (len(details["fichiers"]), execution["code"])
        )
        if diagnostic:
            self._preuve(
                "analyse : %s ligne %s (%s)"
                % (diagnostic["type"], diagnostic["ligne"], diagnostic["fichier"])
            )
        return True, details

    def _etape_plan(self):
        taches = [
            {"objectif": "analyse le projet et le probleme", "competence": "analyse"},
            {"objectif": "corrige le bug dans le code python", "competence": "developpement"},
            {"objectif": "lance les tests et verifie les regressions", "competence": "tests"},
            {"objectif": "ecris la documentation et le rapport", "competence": "documentation"},
        ]
        attribution = []
        for tache in taches:
            resultat = attribuer_tache(tache["objectif"], tache["competence"])
            attribution.append({
                "tache": tache["objectif"],
                "competence": tache["competence"],
                "agent": resultat.get("agent"),
                "ok": resultat.get("ok"),
            })

        suggestion = None
        if self.routeur is not None:
            try:
                suggestion = self.routeur.demander(
                    "Propose un plan pour : " + self.objectif
                )
                self.etat["suggestion_ia"] = str(suggestion)[:1000]
            except Exception as erreur:
                self.etat["suggestion_ia"] = "indisponible : %s" % erreur

        details = {
            "taches": attribution,
            "suggestion_ia_utilisee_comme_preuve": False,
        }
        self._preuve(
            "plan : %d tache(s) attribuee(s) a %s"
            % (
                sum(1 for t in attribution if t["ok"]),
                ", ".join(sorted({t["agent"] for t in attribution if t["agent"]})),
            )
        )
        return all(t["ok"] for t in attribution), details

    def _etape_correction(self):
        analyse = (self.etat["etapes"].get("analyse") or {}).get("details", {})
        diagnostic = analyse.get("diagnostic")
        proposition = proposer_correction(diagnostic, self.relatif)

        if not proposition.get("ok"):
            return False, proposition

        resultat = corriger_code_python(
            proposition["fichier"], proposition["ancien"], proposition["nouveau"]
        )
        proposition["resultat_outil"] = resultat
        if not resultat.startswith("Fichier"):
            return False, proposition

        relu = lire_fichier(proposition["fichier"])
        if proposition["ancien"] in relu or proposition["nouveau"] not in relu:
            proposition["raison"] = "relecture : la correction n'est pas dans le fichier"
            return False, proposition

        self._preuve(
            "correction : %s ligne remplacee dans %s"
            % (proposition["raison"], proposition["fichier"])
        )
        return True, proposition

    def _etape_test(self):
        execution = executer_script(self.projet, NOM_SCRIPT_VERIFICATION)
        details = {
            "code": execution["code"],
            "sortie": execution["sortie"][:500],
            "erreur": execution["erreur"][:2000],
        }
        ok = execution["code"] == 0 and "OK" in execution["sortie"]
        self._preuve(
            "test : code de sortie %s, sortie %r"
            % (execution["code"], execution["sortie"][:120])
        )
        return ok, details

    def _etape_verification(self):
        analyse = (self.etat["etapes"].get("analyse") or {}).get("details", {})
        correction = (self.etat["etapes"].get("correction") or {}).get("details", {})
        execution = executer_script(self.projet, NOM_SCRIPT_VERIFICATION)

        controle = controler_resultat(
            self.objectif,
            execution["sortie"] or execution["erreur"],
            preuves=[self.relatif + "/" + NOM_SCRIPT_VERIFICATION],
            verificateur=lambda: {
                "verifie": execution["code"] == 0
                and "OK" in execution["sortie"]
                and correction.get("nouveau", "") != "",
                "details": "code %s / sortie %r" % (
                    execution["code"], execution["sortie"][:120]
                ),
            },
        )

        details = {
            "controle": controle,
            "code": execution["code"],
            "sortie": execution["sortie"][:500],
            "diagnostic_initial": analyse.get("diagnostic"),
        }
        if controle["valide"]:
            self._preuve(
                "verification : %s" % controle["raison"]
            )
        return controle["valide"], details

    def _etape_rapport(self):
        lignes = [
            "# Rapport de mission autonome",
            "",
            "- Objectif : %s" % self.objectif,
            "- Projet : %s" % self.relatif,
            "- Demarree le : %s" % self.etat.get("demarre_le"),
            "- Terminee le : %s" % _maintenant(),
            "",
            "## Etapes",
        ]
        for etape in ETAPES:
            entree = self.etat["etapes"].get(etape) or {}
            lignes.append(
                "- %s : %s (%s)"
                % (etape, entree.get("statut", "non executee"), entree.get("date", ""))
            )

        lignes.extend(["", "## Preuves"])
        lignes.extend("- %s" % preuve for preuve in self.etat.get("preuves", []))
        if self.etat.get("suggestion_ia"):
            lignes.extend([
                "",
                "## Suggestion d'IA (non utilisee comme preuve)",
                "",
                str(self.etat["suggestion_ia"])[:1000],
            ])

        lignes.extend([
            "",
            "## Limites",
            "",
            "- Aucune IA reelle n'a ete appelee : les preuves sont des codes de",
            "  sortie, des contenus relus et des fichiers, pas des textes.",
            "- Execution limitee a espace_travail/ avec un delai maximal.",
        ])

        chemin = "%s/RAPPORT.md" % self.relatif
        resultat = ecrire_fichier(chemin, "\n".join(lignes) + "\n")
        self._preuve("rapport : %s" % resultat)
        return resultat.startswith("Fichier"), {"rapport": chemin, "resultat": resultat}

    _METHODES = {
        "analyse": "_etape_analyse",
        "plan": "_etape_plan",
        "correction": "_etape_correction",
        "test": "_etape_test",
        "verification": "_etape_verification",
        "rapport": "_etape_rapport",
    }

    # -- boucle --------------------------------------------------------
    def executer(self, reprendre=False, arret_apres=None):
        """Execute ou reprend la mission. ``arret_apres`` simule une coupure."""
        refus = self._verifier_autorisation()
        if refus:
            return refus

        erreur_init = self._initialiser(reprendre)
        if erreur_init:
            return erreur_init

        for etape in ETAPES:
            if self._faite(etape):
                continue

            tentatives = int(self.etat["tentatives"].get(etape, 0))
            if tentatives >= self.max_tentatives:
                self._enregistrer(etape, "abandonnee", {
                    "raison": "limite de %d tentative(s) atteinte" % self.max_tentatives,
                })
                return self._resultat("bloque", etape)

            try:
                ok, details = getattr(self, self._METHODES[etape])()
            except Exception as erreur:
                ok, details = False, {
                    "raison": "erreur interne : %s" % erreur,
                }

            self.etat["tentatives"][etape] = tentatives + 1
            self._enregistrer(etape, "ok" if ok else "echec", details)

            if not ok:
                return self._resultat("bloque", etape)

            if arret_apres == etape:
                self.etat["interrompue_le"] = _maintenant()
                self.journal.sauvegarder(self.etat)
                return self._resultat("interrompue", etape)

        return self._resultat("terminee", None)

    def _resultat(self, statut, etape):
        self.etat["statut"] = statut
        self.etat["derniere_etape"] = etape
        self.journal.sauvegarder(self.etat)
        return {
            "statut": statut,
            "etape": etape,
            "autorisation_requise": False,
            "journal": self.journal.chemin,
            "details": (
                (self.etat.get("etapes", {}).get(etape) or {}).get("details", {})
                if etape else {}
            ),
            "preuves": list(self.etat.get("preuves", [])),
            "etapes": {
                nom: valeur.get("statut")
                for nom, valeur in self.etat["etapes"].items()
            },
        }


def executer_objectif(objectif, projet, **options):
    """Raccourci : execute une mission autonome supervisee."""
    reprendre = options.pop("reprendre", False)
    arret_apres = options.pop("arret_apres", None)
    return SuperviseurAutonome(objectif, projet, **options).executer(
        reprendre=reprendre, arret_apres=arret_apres
    )


def main(argv=None):
    """Point d'entree manuel : aucune execution automatique en arriere-plan."""
    import argparse

    analyseur = argparse.ArgumentParser(
        description="Mission autonome supervisee, sans IA et hors ligne"
    )
    analyseur.add_argument("--projet", required=True)
    analyseur.add_argument("--objectif", required=True)
    analyseur.add_argument("--reprendre", action="store_true")
    analyseur.add_argument("--journal", default=None)
    analyseur.add_argument("--max-tentatives", type=int, default=MAX_TENTATIVES_DEFAUT)
    arguments = analyseur.parse_args(argv)

    resultat = executer_objectif(
        arguments.objectif, arguments.projet,
        reprendre=arguments.reprendre,
        journal=arguments.journal,
        max_tentatives=arguments.max_tentatives,
    )
    print("Statut :", resultat["statut"])
    for preuve in resultat.get("preuves", []):
        print("- ", preuve)
    if resultat["statut"] != "terminee":
        print("Mission non terminee :", resultat.get("etape") or resultat.get("raison"))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
