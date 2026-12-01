"""Outils Git en lecture seule : statut, diff, log.

Un vrai depot temporaire est cree dans le bac a sable des tests (aucun reseau),
et un double de subprocess verifie qu'aucune commande d'ecriture n'est lancee.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

from core import outils_git_lecture

GIT = shutil.which("git")


def _git(*arguments):
    return subprocess.run(
        ["git", "-C", str(Path.cwd())] + list(arguments),
        capture_output=True, text=True, check=False,
    )


@pytest.fixture
def depot():
    if GIT is None:
        pytest.skip("git non installe")
    identite = ["-c", "user.email=test@example.invalid", "-c", "user.name=Test"]
    assert _git("init", "-q").returncode == 0
    (Path.cwd() / "suivi.txt").write_text("version 1\n", encoding="utf-8")
    assert _git(*identite, "add", "suivi.txt").returncode == 0
    commit = _git(*identite, "commit", "-q", "-m", "premier commit")
    if commit.returncode != 0:
        pytest.skip("commit git impossible dans ce bac a sable : " + commit.stderr)
    return Path.cwd()


def test_statut_montre_la_branche(depot):
    sortie = outils_git_lecture.git_statut()

    assert sortie.startswith("GIT STATUT (lecture seule)")
    assert "## " in sortie


def test_diff_montre_une_modification(depot):
    assert outils_git_lecture.git_diff().startswith("GIT DIFF")


def test_diff_detecte_le_fichier_modifie(depot):
    (Path.cwd() / "suivi.txt").write_text("version 2\n", encoding="utf-8")

    sortie = outils_git_lecture.git_diff()

    assert "version 2" in sortie
    assert "1 file changed" in sortie or "suivi.txt" in sortie


def test_log_montre_le_commit(depot):
    sortie = outils_git_lecture.git_log(3)

    assert "premier commit" in sortie


def test_arguments_invalides_refuses(depot):
    assert outils_git_lecture.git_log(0).startswith("Erreur")
    assert outils_git_lecture.git_log(51).startswith("Erreur")
    assert outils_git_lecture.git_log("abc").startswith("Erreur")
    assert outils_git_lecture.git_diff(0).startswith("Erreur")
    assert outils_git_lecture.git_diff(501).startswith("Erreur")


def test_hors_depot_git_message_clair(monkeypatch, tmp_path):
    monkeypatch.setattr(
        outils_git_lecture.tools_fichiers, "DOSSIER_AUTORISE", str(tmp_path)
    )

    assert outils_git_lecture.git_statut().startswith("Erreur")
    assert "depot Git" in outils_git_lecture.git_statut()


@pytest.mark.parametrize(
    "appel",
    [
        lambda: outils_git_lecture.git_statut(),
        lambda: outils_git_lecture.git_diff(),
        lambda: outils_git_lecture.git_log(),
    ],
)
def test_aucune_commande_d_ecriture(monkeypatch, depot, appel):
    appels = []
    vrai_run = subprocess.run

    def double(commande, *args, **kwargs):
        appels.append(list(commande))
        return vrai_run(commande, *args, **kwargs)

    monkeypatch.setattr(outils_git_lecture.subprocess, "run", double)
    appel()

    assert appels
    interdits = {
        "commit", "push", "merge", "reset", "checkout", "clean", "rebase",
        "pull", "fetch", "remote", "add", "rm", "mv", "stash", "tag",
    }
    for commande in appels:
        assert not (set(commande) & interdits), commande


def test_outil_non_versionne_refuse_les_commandes_libres():
    import inspect

    for fonction in (
        outils_git_lecture.git_statut,
        outils_git_lecture.git_diff,
        outils_git_lecture.git_log,
    ):
        parametres = [
            p for p in inspect.signature(fonction).parameters
            if p != "self"
        ]
        assert len(parametres) <= 1