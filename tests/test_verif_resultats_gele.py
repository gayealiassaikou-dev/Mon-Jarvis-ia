"""Comportement fige de ``_verifier_resultat_outil`` (avant decoupage).

Ce fichier contient une matrice de cas representatifs de toutes les branches
du verificateur. L'instantane ``donnees_verif_resultats.json`` a ete genere
depuis l'implementation monolithique d'origine ; le test compare ensuite le
resultat courant, branche par branche, a cet instantane. Le decoupage de
``_verifier_resultat_outil`` doit donc preserver exactement les sorties.

Regeneration volontaire (apres un changement de comportement assume) :
    JARVIS_GENERER_FIXTURE=1 python -m pytest tests/test_verif_resultats_gele.py

Aucun appel reseau, aucune ecriture hors du sandbox de test.
"""
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

import core.ai_engine as moteur
import core.verifiers as verificateurs

INSTANTANE = Path(__file__).resolve().parent / "donnees_verif_resultats.json"

CONTENUS_FICTIFS = {
    "a.txt": "bonjour",
    "autre.txt": "contenu different",
}


def _lire_fichier_fictif(chemin):
    if chemin in CONTENUS_FICTIFS:
        return CONTENUS_FICTIFS[chemin]
    return "Erreur : fichier introuvable."


# (outil, arguments, resultat de l'outil)
CAS = [
    # --- outils telephone ---
    ("lire_batterie", {}, "Batterie : 80%"),
    ("lire_batterie", {}, "Erreur : termux absent"),
    ("lire_wifi", {}, "Wi-Fi : connecte"),
    ("lampe_torche", {}, "Lampe torche : on"),
    # --- musique ---
    ("gerer_musique", {"titre": "x"}, "Morceau envoyé au lecteur Android : x"),
    ("gerer_musique", {"titre": "x"}, "Morceau envoyé au lecteur Android : "),
    ("gerer_musique", {"titre": "x"}, "Recherche de x ouverte avec YouTube"),
    ("gerer_musique", {"titre": "x"}, "Erreur : spotify absent"),
    ("gerer_musique", {"titre": "x"}, "Impossible : rien"),
    ("gerer_musique", {"titre": "x"}, "texte inattendu"),
    ("gerer_musique", {"titre": "x"}, 42),
    # --- github (branches sans appel reseau) ---
    ("github_ecrire_fichier", {"repo": "a/b", "chemin": "x", "contenu": "y"},
     "Erreur : refus"),
    ("github_ecrire_fichier", {}, "ok"),
    ("github_creer_repo", {"nom": "depot", "public": True}, "Erreur : refus"),
    ("github_creer_repo", {}, "ok"),
    ("github_creer_repo", {"nom": "depot", "public": "oui"}, "ok"),
    # --- execution python ---
    ("executer_programme_python", {"chemin": "x.py"}, 42),
    ("executer_programme_python", {"chemin": "x.py"}, "SUCCES : programme termine, code 0"),
    ("executer_programme_python", {"chemin": "x.py"}, "ECHEC : code 1"),
    ("executer_programme_python", {"chemin": "x.py"}, "sortie inattendue"),
    ("executer_programme_python", {"chemin": "x.py"}, ""),
    # --- creation de dossier ---
    ("creer_dossier", {"chemin": "x"}, "Erreur : refus"),
    ("creer_dossier", {}, "Dossier cree."),
    ("creer_dossier", {"chemin": "README.md"}, "Dossier cree."),
    ("creer_dossier", {"chemin": "core"}, "Dossier cree."),
    ("creer_dossier", {"chemin": "dossier_inexistant_xyz"}, "Dossier cree."),
    # --- lecture interne ---
    ("lire_fichier", {"chemin": "x"}, "Erreur : absent"),
    ("lire_fichier", {"chemin": "x"}, 42),
    ("lire_fichier", {"chemin": "x"}, "contenu"),
    ("lister_fichiers", {"dossier": "."}, "Erreur : absent"),
    ("lister_fichiers", {"dossier": "."}, 42),
    ("lister_fichiers", {"dossier": "."}, "contenu"),
    ("lister_projets", {}, "Erreur : absent"),
    ("lister_projets", {}, 42),
    ("lister_projets", {}, "contenu"),
    ("lister_taches", {}, "Erreur : absent"),
    ("lister_taches", {}, 42),
    ("lister_taches", {}, "contenu"),
    # --- lecture externe ---
    ("github_lire_fichier", {"repo": "a/b", "chemin": "x"}, "Erreur : absent"),
    ("github_lire_fichier", {"repo": "a/b", "chemin": "x"}, 42),
    ("github_lire_fichier", {"repo": "a/b", "chemin": "x"}, "contenu"),
    ("github_lister_repos", {}, "Erreur : absent"),
    ("github_lister_repos", {}, 42),
    ("github_lister_repos", {}, "contenu"),
    ("rechercher_web", {"requete": "x"}, "Erreur : absent"),
    ("rechercher_web", {"requete": "x"}, 42),
    ("rechercher_web", {"requete": "x"}, "contenu"),
    ("lire_pdf", {"chemin": "x.pdf"}, "Erreur : absent"),
    ("lire_pdf", {"chemin": "x.pdf"}, 42),
    ("lire_pdf", {"chemin": "x.pdf"}, "contenu"),
    ("lire_page_web", {"url": "https://x.test"}, "Erreur : absent"),
    ("lire_page_web", {"url": "https://x.test"}, 42),
    ("lire_page_web", {"url": "https://x.test"}, "contenu"),
    # --- opportunites ---
    ("chercher_opportunites", {"niche": "code"}, 42),
    ("chercher_opportunites", {"niche": "code"}, {"ok": False, "erreur": "boom"}),
    ("chercher_opportunites", {"niche": "code"}, {"ok": True, "sources": []}),
    ("chercher_opportunites", {"niche": "code"}, {"ok": True, "sources": ["a", "b"]}),
    # --- site web ---
    ("creer_site_web", {"nom": "x"}, 42),
    ("creer_site_web", {"nom": "x"}, "Erreur : nom invalide"),
    ("creer_site_web", {"nom": "x"}, "Site cree"),
    ("creer_site_web", {"nom": "x"},
     "Site 'x' cree et verifie : index.html, style.css, script.js dans espace_travail/x/."),
    # --- taches et projets ---
    ("supprimer_tache", {"nom": "t"}, "Erreur : refus"),
    ("supprimer_tache", {}, "ok"),
    ("supprimer_tache", {"nom": "inexistante"}, "ok"),
    ("supprimer_projet", {"nom": "p"}, "Erreur : refus"),
    ("supprimer_projet", {}, "ok"),
    ("supprimer_projet", {"nom": "inexistant"}, "ok"),
    ("ajouter_tache", {"nom": "t", "projet": ""}, "ok"),
    ("ajouter_tache", {}, "ok"),
    ("ajouter_tache", {"nom": "t"}, "Erreur : refus"),
    ("creer_projet", {"nom": "p"}, "ok"),
    ("creer_projet", {}, "ok"),
    ("creer_projet", {"nom": "p"}, "Erreur : refus"),
    ("modifier_statut_projet", {"nom": "p", "nouveau_statut": "termine"}, "ok"),
    ("modifier_statut_projet", {"nom": "p"}, "ok"),
    ("modifier_statut_projet", {"nom": "p", "nouveau_statut": "termine"}, "Erreur : refus"),
    ("terminer_tache", {"nom": "t"}, "ok"),
    ("terminer_tache", {}, "ok"),
    ("terminer_tache", {"nom": "t"}, "Erreur : refus"),
    # --- suppressions fichiers / dossiers ---
    ("supprimer_fichier", {"chemin": "README.md"}, "Erreur : refus"),
    ("supprimer_fichier", {}, "ok"),
    ("supprimer_fichier", {"chemin": "README.md"}, "ok"),
    ("supprimer_fichier", {"chemin": "nexiste_pas_abc.txt"}, "ok"),
    ("supprimer_dossier", {"chemin": "core"}, "Erreur : refus"),
    ("supprimer_dossier", {}, "ok"),
    ("supprimer_dossier", {"chemin": "core"}, "ok"),
    ("supprimer_dossier", {"chemin": "nexiste_pas_abc"}, "ok"),
    # --- projet actif ---
    ("definir_projet_actif", {"nom": "p"}, "Erreur : refus"),
    ("definir_projet_actif", {"nom": "p"}, "rien"),
    ("definir_projet_actif", {"nom": "p"}, "Projet actif selectionne : p."),
    ("definir_projet_actif", {"nom": "p"}, "Projet actif selectionne : "),
    # --- ecriture de fichier ---
    ("ecrire_fichier", {"chemin": "a.txt", "contenu": "bonjour"}, "Erreur : refus"),
    ("ecrire_fichier", {"contenu": "bonjour"}, "ok"),
    ("ecrire_fichier", {"chemin": "a.txt"}, "ok"),
    ("ecrire_fichier", {"chemin": "a.txt", "contenu": "bonjour"}, "ok"),
    ("ecrire_fichier", {"chemin": "autre.txt", "contenu": "bonjour"}, "ok"),
    ("ecrire_fichier", {"chemin": "absent.txt", "contenu": "bonjour"}, "ok"),
    # --- outil sans verification specifique ---
    ("outil_bidon", {}, "ok"),
]


def collecter():
    """Evalue chaque cas avec le verificateur courant."""
    moteur_instance = moteur.AIEngine()
    resultats = []
    with patch.object(verificateurs, "lire_fichier", _lire_fichier_fictif):
        for outil, arguments, resultat in CAS:
            resultats.append(
                moteur_instance._verifier_resultat_outil(outil, arguments, resultat)
            )
    return resultats


@pytest.mark.skipif(
    os.environ.get("JARVIS_GENERER_FIXTURE") != "1",
    reason="generation volontaire de l'instantane (JARVIS_GENERER_FIXTURE=1)",
)
def test_generer_instantane():
    INSTANTANE.write_text(
        json.dumps(collecter(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def test_comportement_fige():
    resultats = collecter()
    attendus = json.loads(INSTANTANE.read_text(encoding="utf-8"))
    assert len(resultats) == len(attendus) == len(CAS)
    for (outil, arguments, resultat), obtenu, attendu in zip(CAS, resultats, attendus):
        assert obtenu == attendu, (
            f"Comportement modifie pour {outil} "
            f"(arguments={arguments!r}, resultat={resultat!r}) : "
            f"{obtenu!r} != {attendu!r}"
        )
