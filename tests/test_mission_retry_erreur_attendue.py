from core.subtask_executor import _erreur_python_demandee
from core.mission_manager import MissionManager
from core.subtask_executor import executer_mission


def test_zero_division_demandee_est_un_resultat_affichable():
    outils = [{
        "outil": "executer_programme_python",
        "execute": True,
        "statut": "echec_execution",
        "resultat": "ECHEC : Traceback\nZeroDivisionError: division by zero",
    }]
    assert _erreur_python_demandee(
        "Lance le script et affiche l'erreur de 8/0",
        "ZeroDivisionError: division by zero",
        outils,
    )


def test_erreur_python_non_demandee_reste_un_echec():
    outils = [{
        "outil": "executer_programme_python",
        "execute": True,
        "statut": "echec_execution",
        "resultat": "ZeroDivisionError: division by zero",
    }]
    assert not _erreur_python_demandee(
        "Lance le script", "ZeroDivisionError: division by zero", outils
    )


def test_zero_division_demandee_exige_une_execution_python_reelle():
    assert not _erreur_python_demandee(
        "Lance 8/0 et affiche l'erreur",
        "ZeroDivisionError: division by zero",
        [{"outil": "executer_programme_python", "execute": False}],
    )


def test_erreur_volontaire_est_affichee_et_les_etapes_suivantes_continuent(
    tmp_path, monkeypatch
):
    monkeypatch.setattr("core.mission_manager.CHEMIN_MISSIONS", str(tmp_path / "missions.json"))
    gestionnaire = MissionManager()
    mission = gestionnaire.creer_mission("Test erreur attendue", "objectif")
    premiere = gestionnaire.ajouter_sous_tache(
        mission["id"], "01_developpeur",
        "Lance le script fautif et affiche l'erreur",
    )
    suivante = gestionnaire.ajouter_sous_tache(
        mission["id"], "01_developpeur",
        "Remplace 8/0 par 8/2 et relance le script",
        dependances=[premiere["id"]],
    )

    class FauxJarvis:
        def __init__(self):
            self.ai_engine = type("Moteur", (), {"derniers_resultats_outils": []})()
            self.appels = 0

        def traiter_commande(self, objectif, **kwargs):
            self.appels += 1
            if self.appels == 1:
                self.ai_engine.derniers_resultats_outils.append({
                    "outil": "executer_programme_python", "execute": True,
                    "statut": "echec_execution",
                    "resultat": "ECHEC : ZeroDivisionError: division by zero",
                })
                return "Sortie affichée : ZeroDivisionError: division by zero"
            self.ai_engine.derniers_resultats_outils.append({
                "outil": "ecrire_fichier", "execute": True,
                "statut": "succes", "verification": {"verifie": True},
            })
            return "Script corrigé et relancé : 4"

    faux_jarvis = FauxJarvis()
    monkeypatch.setattr("core.jarvis.Jarvis", lambda: faux_jarvis)
    monkeypatch.setattr("core.deterministic_actions.tenter", lambda *a, **k: None)

    resultat = executer_mission(mission["id"], auto_planifier=False)
    etats = gestionnaire.obtenir_sous_taches(mission["id"])

    assert resultat["ok"]
    assert [t["statut"] for t in etats] == ["terminee", "terminee"]
    assert "ZeroDivisionError" in etats[0]["resultat"]
    assert faux_jarvis.appels == 2
    assert etats[1]["id"] == suivante["id"]
