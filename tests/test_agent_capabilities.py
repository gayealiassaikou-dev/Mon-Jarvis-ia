import json

from core.agent_capabilities import lister_capacites_agents
from core.agent_permissions import PERMISSIONS_AGENTS
from core.tools_schema import FONCTIONS_DISPONIBLES


def test_capacites_reelles_intersectent_permissions_et_registre():
    data = json.loads(lister_capacites_agents())
    assert data["source"] == "registre_local"
    assert set(data["agents"]) == set(PERMISSIONS_AGENTS)
    implementes = set(FONCTIONS_DISPONIBLES) | {"memoriser_info", "rechercher_souvenir"}
    for agent, capacites in data["agents"].items():
        assert set(capacites["outils_executables"]) <= set(PERMISSIONS_AGENTS[agent])
        assert set(capacites["outils_executables"]) <= implementes
        assert not capacites["outils_non_enregistres"]


def test_agent_inconnu_signale():
    assert "agent inconnu" in lister_capacites_agents("imaginaire")
