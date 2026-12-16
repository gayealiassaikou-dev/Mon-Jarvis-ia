"""Verificateurs de resultats d'outils pour Jarvis - extrait de ai_engine.py.

``_verifier_resultat_outil`` reste le point d'entree unique : il aiguille vers
une petite methode dediee par outil (ou par famille d'outils). Chaque methode
reprend exactement la branche correspondante de l'ancienne implementation
monolithique ; le fichier ``tests/donnees_verif_resultats.json`` fige ces
sorties et ``tests/test_verif_resultats_gele.py`` les compare.
"""
import os
import re
import unicodedata
from difflib import SequenceMatcher

from core.tools import (
    ecrire_fichier, lire_fichier, github_creer_repo, github_ecrire_fichier,
    github_lire_fichier, github_lister_repos, lire_etat_projets_taches,
    obtenir_projet_actif,
)
from core.outils_telephone import FONCTIONS_TELEPHONE, verifier_action_telephone
from core.verifiers_github import VerifiersGithubMixin

# Outils dont la verification se limite au contrat de lecture.
OUTILS_LECTURE_INTERNE = frozenset({
    "lire_fichier",
    "lister_fichiers",
    "lister_projets",
    "lister_taches",
    "analyser_projet",
    "git_statut",
    "git_diff",
    "git_log",
})

OUTILS_LECTURE_EXTERNE = frozenset({
    "github_lire_fichier",
    "github_lister_repos",
    "github_compte", "github_depot", "github_arborescence",
    "github_rechercher_fichier", "github_derniers_commits",
    "lister_capacites_agents",
    "rechercher_web",
    "lire_pdf",
    "lire_page_web",
})

# Message commun aux outils qui n'ont pas encore de verification dediee.
DETAIL_SANS_VERIFICATION = (
    "Aucune verification specifique disponible pour cet outil."
)


def _racine_projet():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _chemin_physique(chemin):
    """Resout un chemin relatif au projet (comportement historique)."""
    return os.path.realpath(
        os.path.abspath(os.path.join(_racine_projet(), chemin))
    )


def _normaliser_nom(valeur):
    texte = unicodedata.normalize("NFKD", str(valeur or "").strip().casefold())
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    return " ".join(texte.split())


class VerifiersMixin(VerifiersGithubMixin):
    """Methodes de verification post-execution (fichiers, GitHub, resultats)."""

    def _verificateurs_specifiques(self):
        """Table outil -> methode de verification dediee."""
        return {
            "gerer_musique": self._verifier_musique,
            "github_ecrire_fichier": self._verifier_github_ecrire_fichier,
            "github_creer_repo": self._verifier_github_creer_repo,
            "executer_programme_python": self._verifier_execution_python,
            "executer_tests_python": self._verifier_executer_tests,
            "creer_dossier": self._verifier_creer_dossier,
            "chercher_opportunites": self._verifier_opportunites,
            "creer_site_web": self._verifier_site_web,
            "supprimer_tache": self._verifier_supprimer_tache,
            "supprimer_projet": self._verifier_supprimer_projet,
            "ajouter_tache": self._verifier_ajouter_tache,
            "creer_projet": self._verifier_creer_projet,
            "modifier_statut_projet": self._verifier_modifier_statut_projet,
            "terminer_tache": self._verifier_terminer_tache,
            "supprimer_fichier": self._verifier_supprimer_fichier,
            "supprimer_dossier": self._verifier_supprimer_dossier,
            "definir_projet_actif": self._verifier_definir_projet_actif,
            "ecrire_fichier": self._verifier_ecrire_fichier,
            "generer_documentation": self._verifier_generer_documentation,
        }

    def _verifier_resultat_outil(self, nom_fonction, arguments, resultat):
        """
        Verifie reellement le resultat d'une action executee par un outil.

        Aiguillage uniquement : chaque outil (ou famille d'outils) a sa
        methode ``_verifier_...`` qui porte la logique de verification.
        """

        if nom_fonction in FONCTIONS_TELEPHONE:
            return verifier_action_telephone(nom_fonction, resultat)

        verificateur = self._verificateurs_specifiques().get(nom_fonction)
        if verificateur is not None:
            return verificateur(arguments, resultat)

        if nom_fonction in OUTILS_LECTURE_INTERNE:
            return self._verifier_lecture(
                nom_fonction, resultat, "le contrat de lecture"
            )

        if nom_fonction in OUTILS_LECTURE_EXTERNE:
            return self._verifier_lecture(
                nom_fonction, resultat, "le contrat de lecture externe"
            )

        return {
            "verifie": None,
            "details": DETAIL_SANS_VERIFICATION,
        }

    # ------------------------------------------------------------------
    # Musique
    # ------------------------------------------------------------------
    def _verifier_musique(self, arguments, resultat):
        if not isinstance(resultat, str):
            return {
                "verifie": False,
                "details": "Le resultat de la gestion musicale n'est pas du texte."
            }

        prefixe_local = "Morceau envoyé au lecteur Android : "
        if resultat.startswith(prefixe_local):
            morceau = resultat[len(prefixe_local):].strip()
            if morceau:
                return {
                    "verifie": True,
                    "details": (
                        "Android a accepté la commande d'ouverture du lecteur "
                        "pour le morceau : " + morceau
                    )
                }

            return {
                "verifie": False,
                "details": "Le nom du morceau envoyé au lecteur est absent."
            }

        if resultat.startswith("Recherche de ") and " ouverte avec " in resultat:
            return {
                "verifie": True,
                "details": "La demande d'ouverture de la recherche musicale a été acceptée."
            }

        if resultat.startswith("Erreur") or resultat.startswith("Impossible"):
            return {
                "verifie": False,
                "details": "L'action musicale a échoué : " + resultat
            }

        return {
            "verifie": False,
            "details": "Aucune confirmation valide du lancement musical : " + resultat
        }

    # ------------------------------------------------------------------
    # Execution Python
    # ------------------------------------------------------------------
    def _verifier_execution_python(self, arguments, resultat):
        if not isinstance(resultat, str):
            return {
                "verifie": False,
                "details": "Le resultat de l'execution Python n'est pas du texte."
            }

        premiere_ligne = resultat.splitlines()[0] if resultat.splitlines() else ""

        if premiere_ligne.startswith("SUCCES :") and "code 0" in premiere_ligne:
            return {
                "verifie": True,
                "details": "Le programme Python s'est termine avec le code 0."
            }

        if premiere_ligne.startswith("ECHEC :"):
            return {
                "verifie": False,
                "details": f"Le programme Python a echoue : {premiere_ligne}"
            }

        return {
            "verifie": False,
            "details": "Le resultat de l'execution Python est inattendu."
        }

    def _verifier_executer_tests(self, arguments, resultat):
        """Un succes pytest doit etre prouve par sa sortie reelle."""
        if not isinstance(resultat, str):
            return {
                "verifie": False,
                "details": "Le resultat de pytest n'est pas du texte."
            }

        texte = resultat.lstrip()
        if texte.startswith("SUCCÈS") and "no tests ran" not in texte.lower():
            return {
                "verifie": True,
                "details": "pytest a execute des tests et retourne le code 0."
            }

        premiere = texte.splitlines()[0] if texte.splitlines() else ""
        return {
            "verifie": False,
            "details": f"pytest n'a pas prouve un succes : {premiere[:300]}"
        }

    # ------------------------------------------------------------------
    # Dossiers et fichiers
    # ------------------------------------------------------------------
    def _verifier_creer_dossier(self, arguments, resultat):
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"La creation du dossier a echoue : {resultat}"
            }

        chemin = arguments.get("chemin")

        if not chemin:
            return {
                "verifie": False,
                "details": "Verification impossible : chemin absent des arguments."
            }

        chemin_reel = _chemin_physique(chemin)

        if not os.path.exists(chemin_reel):
            return {
                "verifie": False,
                "details": "Le dossier demande n'existe pas apres sa creation."
            }

        if not os.path.isdir(chemin_reel):
            return {
                "verifie": False,
                "details": "Le chemin existe apres l'action mais ce n'est pas un dossier."
            }

        return {
            "verifie": True,
            "details": "Le dossier a ete verifie physiquement et existe bien."
        }

    def _verifier_supprimer_fichier(self, arguments, resultat):
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"L'action de suppression a echoue : {resultat}"
            }

        chemin = arguments.get("chemin")

        if not chemin:
            return {
                "verifie": False,
                "details": "Verification impossible : chemin absent des arguments."
            }

        if os.path.exists(_chemin_physique(chemin)):
            return {
                "verifie": False,
                "details": "Le fichier existe encore apres la suppression."
            }

        return {
            "verifie": True,
            "details": "Le fichier a ete verifie physiquement et n'existe plus."
        }

    def _verifier_supprimer_dossier(self, arguments, resultat):
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"La suppression du dossier a echoue : {resultat}"
            }

        chemin = arguments.get("chemin")
        if not isinstance(chemin, str) or not chemin.strip():
            return {
                "verifie": False,
                "details": "Verification impossible : chemin du dossier absent."
            }

        if os.path.exists(_chemin_physique(chemin)):
            return {
                "verifie": False,
                "details": "Le dossier existe encore apres la suppression."
            }

        return {
            "verifie": True,
            "details": "La disparition du dossier a ete verifiee physiquement."
        }

    def _verifier_ecrire_fichier(self, arguments, resultat):
        # Si l'action elle-meme a echoue, inutile de tenter une seconde
        # operation de lecture pour verifier son resultat.
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"L'action d'ecriture a echoue : {resultat}"
            }

        chemin = arguments.get("chemin")
        contenu_attendu = arguments.get("contenu")

        if not chemin:
            return {
                "verifie": False,
                "details": "Verification impossible : chemin absent des arguments."
            }

        if contenu_attendu is None:
            return {
                "verifie": False,
                "details": "Verification impossible : contenu absent des arguments."
            }

        contenu_lu = lire_fichier(chemin)

        if contenu_lu.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"Lecture de verification echouee : {contenu_lu}"
            }

        if contenu_lu != contenu_attendu:
            return {
                "verifie": False,
                "details": "Le contenu relu ne correspond pas au contenu demande."
            }

        return {
            "verifie": True,
            "details": "Le fichier a ete relu et son contenu correspond exactement a la demande."
        }

    def _verifier_generer_documentation(self, arguments, resultat):
        """Preuve reelle : le fichier produit est relu et controle."""
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"La generation de documentation a echoue : {resultat}",
            }

        sortie = (arguments or {}).get("sortie") or "espace_travail/DOCUMENTATION.md"
        contenu = lire_fichier(sortie)

        if not isinstance(contenu, str) or contenu.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"Documentation illisible apres generation : {contenu}",
            }

        if "# Documentation technique" not in contenu:
            return {
                "verifie": False,
                "details": "Le fichier produit n'est pas une documentation technique.",
            }

        return {
            "verifie": True,
            "details": (
                "La documentation a ete relue dans %s et son en-tete attendu "
                "est present." % sortie
            ),
        }

    # ------------------------------------------------------------------
    # Lecture (interne et externe)
    # ------------------------------------------------------------------
    def _verifier_lecture(self, nom_fonction, resultat, contrat):
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"{nom_fonction} a retourne une erreur : {resultat}",
            }

        if not isinstance(resultat, str):
            return {
                "verifie": False,
                "details": (
                    f"{nom_fonction} a retourne un type invalide : "
                    f"{type(resultat).__name__}."
                ),
            }

        return {
            "verifie": True,
            "details": (
                f"{nom_fonction} execute avec succes ; "
                f"le resultat respecte {contrat}."
            ),
        }

    # ------------------------------------------------------------------
    # Opportunites et site web
    # ------------------------------------------------------------------
    def _verifier_opportunites(self, arguments, resultat):
        if not isinstance(resultat, dict):
            return {
                "verifie": False,
                "details": f"chercher_opportunites a retourne un type invalide : {type(resultat).__name__}.",
            }
        if resultat.get("ok") is not True:
            return {
                "verifie": False,
                "details": f"chercher_opportunites a retourne une erreur : {resultat.get('erreur', 'inconnue')}",
            }
        sources = resultat.get("sources")
        if not isinstance(sources, list) or not sources:
            return {
                "verifie": False,
                "details": "chercher_opportunites n'a retourne aucune source reelle.",
            }
        return {
            "verifie": True,
            "details": f"chercher_opportunites execute avec succes ; {len(sources)} source(s) reelle(s) retournee(s).",
        }

    def _verifier_site_web(self, arguments, resultat):
        if not isinstance(resultat, str):
            return {
                "verifie": False,
                "details": f"creer_site_web a retourne un type invalide : {type(resultat).__name__}.",
            }
        if resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"creer_site_web a echoue : {resultat}",
            }
        if "cree et verifie" not in resultat:
            return {
                "verifie": False,
                "details": "creer_site_web n'a pas confirme la creation verifiee des fichiers.",
            }
        return {
            "verifie": True,
            "details": resultat[:200],
        }

    # ------------------------------------------------------------------
    # Taches et projets
    # ------------------------------------------------------------------
    def _verifier_supprimer_tache(self, arguments, resultat):
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"L'action de suppression a echoue : {resultat}"
            }

        nom = arguments.get("nom")
        if not isinstance(nom, str) or not nom.strip():
            return {
                "verifie": False,
                "details": "Verification impossible : nom de la tache absent des arguments."
            }

        etat = lire_etat_projets_taches()
        taches = etat.get("taches", [])

        existe = any(
            isinstance(t, dict)
            and t.get("nom", "").strip().lower() == nom.strip().lower()
            for t in taches
        )

        if existe:
            return {
                "verifie": False,
                "details": "La tache existe encore apres la suppression."
            }

        return {
            "verifie": True,
            "details": "La tache a ete verifiee et n'existe plus."
        }

    def _verifier_supprimer_projet(self, arguments, resultat):
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"L'action de suppression a echoue : {resultat}"
            }

        nom = arguments.get("nom")
        if not isinstance(nom, str) or not nom.strip():
            return {
                "verifie": False,
                "details": "Verification impossible : nom du projet absent des arguments."
            }

        etat = lire_etat_projets_taches()
        projets = etat.get("projets", [])

        nom_normalise = _normaliser_nom(nom)
        noms_existants = [
            p.get("nom", "").strip()
            for p in projets
            if isinstance(p, dict) and isinstance(p.get("nom"), str)
        ]

        existe = any(
            _normaliser_nom(nom_existant) == nom_normalise
            for nom_existant in noms_existants
        )

        if existe:
            return {
                "verifie": False,
                "details": "Le projet existe encore apres la suppression."
            }

        ressemblances = [
            nom_existant for nom_existant in noms_existants
            if SequenceMatcher(
                None, nom_normalise, _normaliser_nom(nom_existant)
            ).ratio() >= 0.70
        ]

        if ressemblances:
            return {
                "verifie": False,
                "details": (
                    "Suppression non confirmee : le nom recherche ne correspond "
                    "pas exactement a un projet supprime. Projet(s) ressemblant(s) "
                    "encore present(s) : " + ", ".join(ressemblances)
                )
            }

        return {
            "verifie": True,
            "details": "Le projet a ete verifie et n'existe plus."
        }

    def _verifier_ajouter_tache(self, arguments, resultat):
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"L'ajout de la tache a echoue : {resultat}"
            }

        nom = arguments.get("nom")
        projet = arguments.get("projet", "")

        if not isinstance(nom, str) or not nom.strip():
            return {
                "verifie": False,
                "details": "Verification impossible : nom de la tache absent des arguments."
            }

        etat = lire_etat_projets_taches()
        taches = etat.get("taches", [])

        for tache in taches:
            if not isinstance(tache, dict):
                continue

            meme_nom = tache.get("nom", "").strip().lower() == nom.strip().lower()
            meme_projet = tache.get("projet", "").strip().lower() == projet.strip().lower()

            if meme_nom and meme_projet:
                statut = tache.get("statut", "").strip().lower()

                if statut == "en attente":
                    return {
                        "verifie": True,
                        "details": "La tache a ete relue dans l'etat structure et existe avec le statut 'en attente'."
                    }

                return {
                    "verifie": False,
                    "details": f"La tache existe mais son statut est '{statut}' au lieu de 'en attente'."
                }

        return {
            "verifie": False,
            "details": "La tache n'existe pas lors de la verification apres son ajout."
        }

    def _verifier_creer_projet(self, arguments, resultat):
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"La creation du projet a echoue : {resultat}"
            }

        nom = arguments.get("nom")

        if not isinstance(nom, str) or not nom.strip():
            return {
                "verifie": False,
                "details": "Verification impossible : nom du projet absent des arguments."
            }

        etat = lire_etat_projets_taches()
        projets = etat.get("projets", [])

        for projet in projets:
            if not isinstance(projet, dict):
                continue

            if projet.get("nom", "").strip().lower() == nom.strip().lower():
                statut = projet.get("statut", "").strip().lower()

                if statut == "en cours":
                    return {
                        "verifie": True,
                        "details": "Le projet a ete relu dans l'etat structure et existe avec le statut 'en cours'."
                    }

                return {
                    "verifie": False,
                    "details": f"Le projet existe mais son statut est '{statut}' au lieu de 'en cours'."
                }

        return {
            "verifie": False,
            "details": "Le projet n'existe pas lors de la verification apres sa creation."
        }

    def _verifier_modifier_statut_projet(self, arguments, resultat):
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"La modification du statut a echoue : {resultat}"
            }

        nom = arguments.get("nom")
        nouveau_statut = arguments.get("nouveau_statut")

        if (
            not isinstance(nom, str) or not nom.strip()
            or not isinstance(nouveau_statut, str) or not nouveau_statut.strip()
        ):
            return {
                "verifie": False,
                "details": "Verification impossible : nom ou nouveau statut absent des arguments."
            }

        nom_recherche = nom.strip().lower()
        statut_attendu = nouveau_statut.strip().lower()

        etat = lire_etat_projets_taches()
        projets = etat.get("projets", [])

        for projet in projets:
            if not isinstance(projet, dict):
                continue

            if projet.get("nom", "").strip().lower() == nom_recherche:
                statut = projet.get("statut", "").strip().lower()

                if statut == statut_attendu:
                    return {
                        "verifie": True,
                        "details": "Le projet a ete relu dans l'etat structure et son statut correspond au statut demande."
                    }

                return {
                    "verifie": False,
                    "details": f"Le projet existe mais son statut est '{statut}' au lieu de '{statut_attendu}'."
                }

        return {
            "verifie": False,
            "details": "Le projet est introuvable lors de la verification."
        }

    def _verifier_terminer_tache(self, arguments, resultat):
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"L'action de terminaison a echoue : {resultat}"
            }

        nom = arguments.get("nom")

        if not isinstance(nom, str) or not nom.strip():
            return {
                "verifie": False,
                "details": "Verification impossible : nom de la tache absent des arguments."
            }

        etat = lire_etat_projets_taches()
        taches = etat.get("taches", [])

        for tache in taches:
            if not isinstance(tache, dict):
                continue

            if tache.get("nom", "").strip().lower() == nom.strip().lower():
                statut = tache.get("statut", "").strip().lower()

                if statut == "terminee":
                    return {
                        "verifie": True,
                        "details": "La tache a ete relue dans l'etat structure et son statut est bien terminee."
                    }

                return {
                    "verifie": False,
                    "details": f"La tache existe mais son statut est '{statut}' au lieu de 'terminee'."
                }

        return {
            "verifie": False,
            "details": "La tache est introuvable lors de la verification."
        }

    # ------------------------------------------------------------------
    # Projet actif
    # ------------------------------------------------------------------
    def _verifier_definir_projet_actif(self, arguments, resultat):
        if isinstance(resultat, str) and resultat.startswith("Erreur"):
            return {
                "verifie": False,
                "details": f"La selection du projet a echoue : {resultat}"
            }

        prefixe = "Projet actif selectionne : "
        if not isinstance(resultat, str) or not resultat.startswith(prefixe):
            return {
                "verifie": False,
                "details": "La selection du projet n'a pas retourne de confirmation valide."
            }

        nom_selectionne = resultat[len(prefixe):].rstrip(".").strip()
        if not nom_selectionne:
            return {
                "verifie": False,
                "details": "Le nom du projet selectionne est absent."
            }

        projet_relu = obtenir_projet_actif()
        confirmation_attendue = f"Projet actif : {nom_selectionne}."

        if projet_relu == confirmation_attendue:
            return {
                "verifie": True,
                "details": "Le projet actif a ete relu depuis le fichier et correspond a la selection."
            }

        return {
            "verifie": False,
            "details": f"La verification du projet actif a echoue : {projet_relu}"
        }
