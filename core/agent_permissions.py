import os

TOUS_LES_OUTILS = [
    "lire_fichier", "ecrire_fichier", "supprimer_fichier", "supprimer_dossier",
    "lister_fichiers", "creer_dossier",
    "rechercher_web", "chercher_opportunites", "lire_pdf", "lire_page_web",
    "creer_projet", "ajouter_tache", "lister_projets", "lister_taches",
    "terminer_tache", "supprimer_tache", "supprimer_projet", "modifier_statut_projet",
    "github_lister_repos", "github_lire_fichier", "github_ecrire_fichier", "github_creer_repo",
    "github_compte", "github_depot", "github_arborescence", "github_rechercher_fichier", "github_derniers_commits",
    "lister_capacites_agents",
    "memoriser_info", "rechercher_souvenir", "executer_tests_python",
    "executer_tests_node",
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
        "github_compte", "github_depot", "github_arborescence", "github_rechercher_fichier", "github_derniers_commits",
        "lire_pdf", "lire_page_web", "creer_site_web", "obtenir_projet_actif", "executer_programme_python", "reparer_syntaxe_python", "diagnostiquer_code_python", "analyser_erreur_python", "corriger_code_python",
        "analyser_projet", "git_statut", "git_diff", "git_log"
    ],

    "02_designer": [
        "lire_fichier", "ecrire_fichier", "lister_fichiers", "creer_site_web"
    ],

    "03_recherche": [
        "rechercher_web", "lire_fichier", "lister_fichiers", "lire_pdf", "lire_page_web",
        "github_lister_repos", "github_lire_fichier", "github_compte", "github_depot",
        "github_arborescence", "github_rechercher_fichier", "github_derniers_commits",
    ],

    "04_business": [
        "rechercher_web", "chercher_opportunites", "lire_page_web",
        "lister_projets", "lister_taches", "lire_fichier"
    ],

    "05_architecte_ia": [
        "lire_fichier", "lister_fichiers", "creer_dossier",
        "github_lister_repos", "github_lire_fichier", "obtenir_projet_actif",
        "github_compte", "github_depot", "github_arborescence", "github_rechercher_fichier", "github_derniers_commits",
        "analyser_projet", "generer_documentation", "git_statut", "git_log"
    ],

    "06_memoire_ia": [
        "lire_fichier", "ecrire_fichier", "lister_fichiers",
        "memoriser_info", "rechercher_souvenir"
    ],

    "07_automatisation_ia": [
        "lire_fichier", "ecrire_fichier", "lister_fichiers", "creer_dossier",
        "github_lister_repos", "github_lire_fichier", "github_ecrire_fichier", "github_creer_repo",
        "github_compte", "github_depot", "github_arborescence", "github_rechercher_fichier", "github_derniers_commits",
        "creer_projet", "ajouter_tache",
        "terminer_tache", "supprimer_tache", "supprimer_projet", "modifier_statut_projet"
    ],

    "08_testeur_ia": [
        "lire_fichier", "lister_fichiers", "executer_tests_python",
        "executer_tests_node", "executer_programme_python", "diagnostiquer_code_python", "obtenir_projet_actif",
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
        "executer_tests_python", "executer_tests_node",
        "diagnostiquer_code_python"
        , "lister_capacites_agents"
    ],

    "12_documentation_ia": [
        "lire_fichier", "lister_fichiers", "analyser_projet",
        "generer_documentation", "git_log", "lire_pdf"
    ]
}


# Perimetre d'ecriture par agent : un agent ne modifie que son domaine.
# Un agent absent de ce tableau garde le comportement historique.
EXTENSIONS_CODE = frozenset({
    ".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".htm", ".css",
    ".scss", ".sh", ".bash", ".php", ".java", ".c", ".cpp", ".h",
    ".go", ".rs", ".rb", ".sql",
})

EXTENSIONS_ECRITURE = {
    # Developpeur : code web/Python et fichiers de configuration associes.
    "01_developpeur": EXTENSIONS_CODE | {
        ".json", ".md", ".txt", ".yml", ".yaml", ".ini", ".toml",
    },
    # Designer : uniquement les feuilles de style.
    "02_designer": frozenset({".css", ".scss"}),
    # Memoire : notes et donnees, jamais de code executable.
    "06_memoire_ia": frozenset({".md", ".txt", ".json", ".csv"}),
    # Documentation : README et fichiers markdown.
    "12_documentation_ia": frozenset({".md", ".txt", ".rst"}),
    # Automatisation : scripts et manifestes de workflow.
    "07_automatisation_ia": EXTENSIONS_CODE | {
        ".json", ".yml", ".yaml", ".md", ".txt",
    },
}

NOMS_DOCUMENTATION_SANS_EXTENSION = frozenset({
    "readme", "licence", "license", "changelog", "auteurs", "authors",
})


def extension_autorisee(nom_agent, chemin):
    """Vrai si l'agent peut ecrire un fichier de cette extension."""
    extensions = EXTENSIONS_ECRITURE.get(nom_agent)
    if not extensions:
        return True

    nom = os.path.basename(str(chemin or "")).casefold()
    if not nom:
        return False

    extension = os.path.splitext(nom)[1]
    if extension:
        return extension in extensions

    return nom in NOMS_DOCUMENTATION_SANS_EXTENSION


def verifier_ecriture_agent(nom_agent, chemin):
    """Refus explicite (ou None) pour une ecriture hors du perimetre de l'agent."""
    if extension_autorisee(nom_agent, chemin):
        return None

    permises = ", ".join(sorted(EXTENSIONS_ECRITURE.get(nom_agent, ())))
    return (
        f"Erreur : l'agent {nom_agent} n'est pas autorise a ecrire {chemin} "
        f"(extensions permises : {permises})."
    )


def obtenir_outils_autorises(nom_agent):
    return PERMISSIONS_AGENTS.get(nom_agent, [])


def filtrer_outils(nom_agent, outils_suggeres):
    autorises = obtenir_outils_autorises(nom_agent)
    return [o for o in outils_suggeres if o in autorises]
