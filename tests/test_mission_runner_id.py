"""Tests de l'option ``--id`` de ``core/mission_runner``.

Aucune donnee reelle n'est lue ni ecrite : les missions sont ecrites dans un
fichier temporaire (le runner ne change aucun statut en mode ``--dry-run``).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from core import mission_manager, mission_runner

RACINE = Path(__file__).resolve().parent.parent


def _mission(mid, nom="Tache inoffensive", priorite="normale"):
    return {
        "id": mid,
        "nom": nom,
        "objectif": "",
        "agents": [],
        "sous_taches": [],
        "priorite": priorite,
        "statut": "bloquee",
        "date_creation": "2026-12-02T00:00:00",
        "date_maj": "2026-12-02T00:00:00",
    }


def _ecrire_missions(chemin, missions):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump({"missions": missions}, f, indent=4, ensure_ascii=False)


@pytest.fixture
def missions_isolees(tmp_path, monkeypatch):
    """Trois missions a reprendre dans un fichier temporaire."""
    chemin = tmp_path / "data" / "missions.json"
    missions = [
        _mission("aaaaaaaa", "Premiere", "haute"),
        _mission("e48780a6", "Deuxieme"),
        _mission("ffffffff", "Troisieme"),
    ]
    _ecrire_missions(chemin, missions)
    monkeypatch.setattr(mission_manager, "CHEMIN_MISSIONS", str(chemin))
    return chemin


def test_id_execute_seulement_la_mission_demandee(missions_isolees, capsys):
    traitees = mission_runner.executer(
        dry_run=True, mission_id="e48780a6"
    )
    sortie = capsys.readouterr().out

    assert traitees == 1
    assert "e48780a6" in sortie
    assert "aaaaaaaa" not in sortie
    assert "ffffffff" not in sortie
    assert "1 mission(s) en attente" in sortie


def test_id_inconnu_ne_execute_rien(missions_isolees, capsys):
    traitees = mission_runner.executer(dry_run=True, mission_id="zzzzzzzz")
    sortie = capsys.readouterr().out

    assert traitees == 0
    assert "ne correspond a l'identifiant 'zzzzzzzz'" in sortie
    assert "DRY-RUN" not in sortie


def test_id_ambigu_ne_execute_rien(tmp_path, monkeypatch, capsys):
    chemin = tmp_path / "data" / "missions.json"
    _ecrire_missions(
        chemin, [_mission("abcd1111"), _mission("abcd2222")]
    )
    monkeypatch.setattr(mission_manager, "CHEMIN_MISSIONS", str(chemin))

    traitees = mission_runner.executer(dry_run=True, mission_id="abcd")
    sortie = capsys.readouterr().out

    assert traitees == 0
    assert "ambigu" in sortie
    assert "DRY-RUN" not in sortie


def test_prefixe_de_moins_de_huit_caracteres_suffit(
    missions_isolees, capsys
):
    traitees = mission_runner.executer(dry_run=True, mission_id="e4878")
    sortie = capsys.readouterr().out

    assert traitees == 1
    assert "e48780a6" in sortie


def test_sans_id_le_comportement_est_inchange(missions_isolees, capsys):
    traitees = mission_runner.executer(dry_run=True)
    sortie = capsys.readouterr().out

    # Ordre historique : priorite puis ordre du fichier, max 1 par defaut.
    assert traitees == 1
    assert "aaaaaaaa" in sortie
    assert "e48780a6" not in sortie
    assert "3 mission(s) en attente" in sortie


def test_cli_dry_run_avec_id(tmp_path):
    chemin = tmp_path / "data" / "missions.json"
    _ecrire_missions(chemin, [_mission("aaaaaaaa"), _mission("e48780a6")])

    env = dict(os.environ)
    env["JARVIS_DATA_DIR"] = str(tmp_path / "data")
    resultat = subprocess.run(
        [sys.executable, "-m", "core.mission_runner",
         "--dry-run", "--id", "e48780a6"],
        cwd=str(RACINE), env=env, capture_output=True, text=True,
        timeout=120,
    )

    assert resultat.returncode == 0, resultat.stderr
    assert "e48780a6" in resultat.stdout
    assert "aaaaaaaa" not in resultat.stdout
    assert "DRY-RUN" in resultat.stdout
