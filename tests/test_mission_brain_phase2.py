"""Couverture offline du modèle de compréhension et des états de mission."""
import json

from core.mission_brain import comprendre
from core.mission_manager import MissionManager
from core.mission_planner import _outils_probables


def test_comprendre_conserve_objectif_et_classe_demande_simple(monkeypatch):
    monkeypatch.setattr("core.mission_brain.reasoning.analyser", lambda _: {
        "objectifs": ["Créer le fichier demandé"], "complexite": "simple",
        "contraintes": ["sans autre changement"], "risques": "faible",
    })
    result = comprendre("Créer le fichier demandé sans autre changement")
    assert result["objectif_principal"] == "Créer le fichier demandé"
    assert result["complexite"] == "simple"
    assert result["contraintes"]
    assert result["informations_manquantes"] == []


def test_comprendre_expose_ambiguite_et_info_manquante(monkeypatch):
    monkeypatch.setattr("core.mission_brain.reasoning.analyser", lambda _: {
        "objectifs": ["Envoie"], "complexite": "simple",
        "clarification_necessaire": True,
        "clarification": "À qui faut-il envoyer le message ?",
    })
    result = comprendre("Envoie")
    assert result["ambiguite"] is True
    assert "À qui faut-il envoyer le message ?" in result["informations_manquantes"]


def test_comprendre_mission_complexe_et_dependances_decomposees(monkeypatch):
    monkeypatch.setattr("core.mission_brain.reasoning.analyser", lambda _: {
        "objectifs": ["Analyser le projet", "Corriger le bug", "Lancer les tests"],
        "complexite": "complexe", "contraintes": [],
    })
    result = comprendre("Analyse, corrige puis teste le projet")
    assert result["objectif_principal"] == "Analyser le projet"
    assert len(result["objectifs_secondaires"]) == 2
    assert result["complexite"] == "complexe"


def test_selection_outils_reste_dans_les_permissions_reelles():
    assert _outils_probables("08_testeur_ia", "Lancer pytest") == ["executer_tests_python"]
    assert _outils_probables("08_testeur_ia", "Écrire le fichier report.md") == []


def test_modele_et_persistance_compatibles(tmp_path, monkeypatch):
    monkeypatch.setattr("core.mission_manager.CHEMIN_MISSIONS", str(tmp_path / "missions.json"))
    manager = MissionManager()
    mission = manager.creer_mission("Plan", "Objectif", comprehension={"contraintes": ["hors ligne"]})
    tache = manager.ajouter_sous_tache(
        mission["id"], "01_developpeur", "Lire le projet", [],
        description="Analyse", outils=["lire_fichier"], priorite="haute",
        criteres_reussite=["résultat vérifié"],
    )
    assert tache["outils"] == ["lire_fichier"]
    assert manager.mettre_a_jour_sous_tache(mission["id"], tache["id"], "en_attente_autorisation", "Autorisation requise").endswith("en_attente_autorisation")
    reread = manager.obtenir_mission(mission["id"])
    assert reread["comprehension"]["contraintes"] == ["hors ligne"]
    assert reread["sous_taches"][0]["erreur"] == "Autorisation requise"
    manager.enregistrer_plan(mission["id"], [{"id": tache["id"], "outils": ["lire_fichier"]}], "local")
    loaded = json.loads((tmp_path / "missions.json").read_text())
    assert loaded["missions"][0]["plan"][0]["outils"] == ["lire_fichier"]
    assert loaded["missions"][0]["journal"][-1]["evenement"] == "plan_enregistre"
