TOUS_LES_OUTILS = [
    "lire_fichier", "ecrire_fichier", "supprimer_fichier", "supprimer_dossier",
    "lister_fichiers", "creer_dossier",
    "rechercher_web", "chercher_opportunites", "lire_pdf", "lire_page_web",
    "creer_projet", "ajouter_tache", "lister_projets", "lister_taches",
    "terminer_tache", "supprimer_tache", "supprimer_projet", "modifier_statut_projet",
    "github_lister_repos", "github_lire_fichier", "github_ecrire_fichier", "github_creer_repo",
    "memoriser_info", "rechercher_souvenir", "executer_tests_python",
    "lire_batterie", "regler_volume", "lampe_torche",
    "envoyer_notification", "lire_presse_papiers",
    "definir_projet_actif", "obtenir_projet_actif", "gerer_musique", "executer_programme_python", "reparer_syntaxe_python", "diagnostiquer_code_python", "analyser_erreur_python", "corriger_code_python", "regler_luminosite", "lire_wifi", "lire_notifications", "creer_site_web",
    "analyser_projet", "generer_documentation",
    "git_statut", "git_diff", "git_log"
]

PERMISSIONS_AGENTS = {
    "00_directeur_ia": TOUS_LES_OUTILS,

    "01_developpeur": [
        "lire_fichier", "ecrire_fichier", "supprimer_fichier", "supprimer_dossier",
        "lister_fichiers", "creer_dossier",
        "github_lister_repos", "github_lire_fichier", "github_ecrire_fichier", "github_creer_repo",
        "lire_pdf", "lire_page_web", "creer_site_web", "obtenir_projet_actif", "executer_programme_python", "reparer_syntaxe_python", "diagnostiquer_code_python", "analyser_erreur_python", "corriger_code_python",
        "analyser_projet", "git_statut", "git_diff", "git_log"
    ],

    "02_designer": [
        "lire_fichier", "ecrire_fichier", "lister_fichiers", "creer_site_web"
    ],

    "03_recherche": [
        "rechercher_web", "lire_fichier", "lister_fichiers", "lire_pdf", "lire_page_web"
    ],

    "04_business": [
        "rechercher_web", "chercher_opportunites", "lire_page_web",
        "lister_projets", "lister_taches", "lire_fichier"
    ],

    "05_architecte_ia": [
        "lire_fichier", "lister_fichiers", "creer_dossier",
        "github_lister_repos", "github_lire_fichier", "obtenir_projet_actif",
        "analyser_projet", "generer_documentation", "git_statut", "git_log"
    ],

    "06_memoire_ia": [
        "lire_fichier", "ecrire_fichier", "lister_fichiers",
        "memoriser_info", "rechercher_souvenir"
    ],

    "07_automatisation_ia": [
        "lire_fichier", "ecrire_fichier", "lister_fichiers", "creer_dossier",
        "github_lister_repos", "github_lire_fichier", "github_ecrire_fichier", "github_creer_repo",
        "creer_projet", "ajouter_tache",
        "terminer_tache", "supprimer_tache", "supprimer_projet", "modifier_statut_projet"
    ],

    "08_testeur_ia": [
        "lire_fichier", "lister_fichiers", "executer_tests_python", "executer_programme_python", "diagnostiquer_code_python", "obtenir_projet_actif",
        "analyser_projet", "git_statut", "git_diff", "git_log"
    ],

    "09_securite_ia": [
        "lire_fichier", "lister_fichiers", "analyser_projet",
        "git_statut", "git_diff", "git_log"
    ],

    "10_assistant_vocal_ia": [
        "lister_projets", "lister_taches", "gerer_musique",
        "lire_batterie", "regler_volume", "lampe_torche", "regler_luminosite", "lire_wifi", "lire_notifications", "envoyer_notification", "lire_presse_papiers"
    ],

    "11_gestionnaire_outils_ia": [
        "lister_projets", "lister_taches", "lire_fichier", "lister_fichiers",
        "memoriser_info", "rechercher_souvenir",
        "executer_tests_python", "diagnostiquer_code_python"
    ],

    "12_documentation_ia": [
        "lire_fichier", "lister_fichiers", "analyser_projet",
        "generer_documentation", "git_log", "lire_pdf"
    ]
}


def obtenir_outils_autorises(nom_agent):
    return PERMISSIONS_AGENTS.get(nom_agent, [])


def filtrer_outils(nom_agent, outils_suggeres):
    autorises = obtenir_outils_autorises(nom_agent)
    return [o for o in outils_suggeres if o in autorises]
