"""Etat observable des permissions d'agents et outils exécutables."""
import json


def lister_capacites_agents(agent=None):
    """Liste les outils autorisés qui ont aussi un exécuteur opérationnel."""
    from core.agent_permissions import PERMISSIONS_AGENTS
    from core.tools_schema import FONCTIONS_DISPONIBLES

    executables = set(FONCTIONS_DISPONIBLES) | {"memoriser_info", "rechercher_souvenir"}
    agents = [agent] if agent else sorted(PERMISSIONS_AGENTS)
    resultat = {"source": "registre_local", "agents": {}}
    for nom in agents:
        if nom not in PERMISSIONS_AGENTS:
            return f"Erreur : agent inconnu : {nom}."
        autorises = PERMISSIONS_AGENTS[nom]
        resultat["agents"][nom] = {
            "outils_executables": [x for x in autorises if x in executables],
            "outils_non_enregistres": [x for x in autorises if x not in executables],
        }
    return json.dumps(resultat, ensure_ascii=False)
