"""Memoire qualifiee : fiabilite, obsolescence, contradictions, partage.

Aucun reseau, aucune vraie memoire : chaque test utilise un fichier temporaire
ou le dossier memoire isole par ``tests/conftest.py``.
"""
import json

import pytest

from core import chemins
from core.memoire_qualifiee import (
    FIABLE,
    INCERTAIN,
    OBSOLETE,
    MemoireQualifiee,
)


@pytest.fixture
def memoire(tmp_path):
    return MemoireQualifiee(chemin=str(tmp_path / "memoire_qualifiee.json"))


def test_fiabilite_conservee(memoire):
    fiable = memoire.ajouter(
        "Le projet utilise pytest", fiabilite=FIABLE
    )["souvenir"]
    incertain = memoire.ajouter(
        "Le deploiement passe par Velixir", fiabilite=INCERTAIN
    )["souvenir"]

    assert memoire.statut(fiable) == FIABLE
    assert memoire.statut(incertain) == INCERTAIN


def test_fiabilite_invalide_refusee(memoire):
    with pytest.raises(ValueError):
        memoire.ajouter("quelque chose", fiabilite="certaine")


def test_contenu_trop_court_refuse(memoire):
    with pytest.raises(ValueError):
        memoire.ajouter("ok")


def test_doublon_non_ajoute(memoire):
    premier = memoire.ajouter(
        "Le projet utilise pytest", sujet="outils de test"
    )
    second = memoire.ajouter(
        "Le projet utilise pytest", sujet="outils de test"
    )

    assert premier["doublon"] is False
    assert second["doublon"] is True
    assert second["souvenir"]["id"] == premier["souvenir"]["id"]
    assert len(memoire.souvenirs) == 1


def test_validite_expiree_devient_obsolete(memoire):
    memoire.ajouter(
        "La version stable est 0.1", fiabilite=FIABLE,
        duree_validite_jours=-1,
    )

    assert memoire.souvenirs_utilisables() == []
    assert memoire.statut(memoire.souvenirs[0]) == OBSOLETE


def test_contradiction_detectee_et_resolue(memoire):
    ancien = memoire.ajouter(
        "Le serveur est sur le port 3000", fiabilite=INCERTAIN,
        sujet="port du serveur",
    )["souvenir"]
    nouveau = memoire.ajouter(
        "Le serveur est sur le port 8000", fiabilite=FIABLE,
        sujet="port du serveur",
    )

    assert nouveau["contradictions"] == [ancien["id"]]
    assert memoire.contradictions() == [[ancien["id"], nouveau["souvenir"]["id"]]]

    memoire.resoudre_contradiction(nouveau["souvenir"]["id"], ancien["id"])

    assert memoire.statut(ancien) == OBSOLETE
    assert ancien["remplace_par"] == nouveau["souvenir"]["id"]
    assert memoire.contradictions() == []
    contenus = [s["contenu"] for s in memoire.souvenirs_utilisables()]
    assert contenus == ["Le serveur est sur le port 8000"]


def test_mise_a_jour_garde_l_historique(memoire):
    souvenir = memoire.ajouter(
        "Le budget est de 300 appels", fiabilite=INCERTAIN
    )["souvenir"]

    memoire.mettre_a_jour(
        souvenir["id"], "Le budget est de 500 appels", fiabilite=FIABLE
    )

    assert souvenir["contenu"] == "Le budget est de 500 appels"
    assert souvenir["fiabilite"] == FIABLE
    assert souvenir["historique"][0]["contenu"] == "Le budget est de 300 appels"


def test_contexte_respecte_la_confidentialite(memoire):
    memoire.ajouter(
        "La cle de deploiement est rangee dans le coffre",
        fiabilite=FIABLE, prive=True, sujet="deploiement prive",
    )
    memoire.ajouter(
        "Le projet utilise Flask", fiabilite=FIABLE, sujet="framework web",
    )

    dev = memoire.contexte_pour_agent(
        "01_developpeur", requete="deploiement projet framework"
    )
    memoire_agent = memoire.contexte_pour_agent(
        "06_memoire_ia", requete="deploiement projet framework"
    )

    assert all("coffre" not in ligne for ligne in dev)
    assert any("coffre" in ligne for ligne in memoire_agent)
    assert any("Flask" in ligne for ligne in dev)


def test_contexte_exclut_les_obsoletes(memoire):
    memoire.ajouter(
        "Le port est 3000", fiabilite=FIABLE, sujet="port",
        duree_validite_jours=-1,
    )
    memoire.ajouter("Le port est 8000", fiabilite=FIABLE, sujet="autre port")

    contexte = memoire.contexte_pour_agent("01_developpeur", requete="port")

    assert contexte == ["[fiable] Le port est 8000"]


def test_contexte_marque_les_incertains(memoire):
    memoire.ajouter(
        "Le client prefere le vendredi", fiabilite=INCERTAIN,
        sujet="jour de livraison",
    )

    contexte = memoire.contexte_pour_agent(
        "00_directeur_ia", requete="jour de livraison"
    )

    assert contexte == ["[a verifier] Le client prefere le vendredi"]


def test_contexte_limite_et_pertinent(memoire):
    memoire.ajouter("Python est le langage principal", sujet="langage")
    memoire.ajouter("Le client habite Dakar", sujet="client")
    memoire.ajouter("Le projet a trois agents", sujet="agents")

    contexte = memoire.contexte_pour_agent(
        "01_developpeur", requete="python langage", limite=1
    )

    assert len(contexte) == 1
    assert "Python" in contexte[0]


def test_fichier_illisible_laisse_intact_et_ecriture_refusee(tmp_path):
    chemin_fichier = tmp_path / "memoire_qualifiee.json"
    chemin_fichier.write_text("{ceci n'est pas du json", encoding="utf-8")

    memoire = MemoireQualifiee(chemin=str(chemin_fichier))

    assert memoire.etat()["ecriture_autorisee"] is False
    with pytest.raises(Exception):
        memoire.ajouter("Une information nouvelle")
    assert chemin_fichier.read_text(encoding="utf-8") == "{ceci n'est pas du json"


def test_persistance_relue(memoire, tmp_path):
    memoire.ajouter("Le projet utilise pytest", fiabilite=FIABLE)

    relue = MemoireQualifiee(chemin=str(tmp_path / "memoire_qualifiee.json"))

    assert [s["contenu"] for s in relue.souvenirs] == [
        "Le projet utilise pytest"
    ]
    assert not (tmp_path / "memoire_qualifiee.json.tmp").exists()


def test_contexte_agent_jamais_bloquant(tmp_path):
    from core.memoire_qualifiee import contexte_memoire_pour_agent

    casse = tmp_path / "casse.json"
    casse.write_text("[", encoding="utf-8")

    assert contexte_memoire_pour_agent(
        "01_developpeur", "projet", memoire=MemoireQualifiee(str(casse))
    ) == []


def test_contexte_agent_filtre_les_prives(memoire):
    from core.memoire_qualifiee import contexte_memoire_pour_agent

    memoire.ajouter(
        "Le mot de passe est dans le coffre", fiabilite=FIABLE, prive=True,
        sujet="coffre interne",
    )

    assert contexte_memoire_pour_agent(
        "01_developpeur", "coffre", memoire=memoire
    ) == []
    assert len(contexte_memoire_pour_agent(
        "06_memoire_ia", "coffre", memoire=memoire
    )) == 1


def test_chemin_par_defaut_dans_la_memoire_isolee():
    memoire = MemoireQualifiee()

    assert memoire.chemin == str(
        chemins.dossier_memoire()
    ) + "/memoire_qualifiee.json"
    assert memoire.chemin.startswith(str(chemins.dossier_memoire()))
    assert json.dumps(memoire.etat())