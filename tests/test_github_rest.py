"""Tests hors ligne de l'integration GitHub REST."""
import base64
import json
from unittest.mock import Mock, patch

import requests

from core import tools_github as gh


def response(status=200, data=None, links=None):
    r = Mock(status_code=status, links=links or {})
    r.json.return_value = data
    return r


def test_liste_publique_sans_token_et_detaille(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("GITHUB_USERNAME", "sam")
    data = [{"full_name": "sam/demo", "private": False, "default_branch": "main",
             "html_url": "https://github.com/sam/demo", "description": "demo"}]
    with patch.object(gh.requests, "get", return_value=response(data=data)) as get:
        result = gh.github_lister_repos()
    assert "sam/demo" in result and "public" in result and "main" in result
    assert "Authorization" not in get.call_args.kwargs["headers"]


def test_liste_authentifiee_recupere_prives(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    with patch.object(gh.requests, "get", return_value=response(data=[
        {"full_name": "sam/private", "private": True, "default_branch": "trunk", "html_url": "url"}
    ])) as get:
        result = gh.github_lister_repos()
    assert "prive" in result and "trunk" in result
    assert get.call_args.kwargs["headers"]["Authorization"] == "Bearer test-token"


def test_lecture_publique(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("GITHUB_USERNAME", "sam")
    payload = {"type": "file", "content": base64.b64encode(b"hello").decode()}
    with patch.object(gh.requests, "get", return_value=response(data=payload)):
        assert gh.github_lire_fichier("sam/demo", "README.md") == "hello"


def test_nom_court_resolu_avec_compte_authentifie(monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.delenv("GITHUB_USERNAME", raising=False)
    with patch.object(gh.requests, "get", return_value=response(data={"login": "sam"})) as get:
        repo, token, erreur = gh._github_resoudre_repo("demo")
    assert (repo, token, erreur) == ("sam/demo", "test-token", None)
    assert get.call_args.args[0].endswith("/user")


def test_depot_introuvable_et_fichier_introuvable(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_USERNAME", raising=False)
    with patch.object(gh.requests, "get", return_value=response(404, {"message": "Not Found"})):
        assert "introuvable" in gh.github_depot("sam/absent")
        assert "404" in gh.github_lire_fichier("sam/absent", "missing")


def test_erreur_reseau(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setenv("GITHUB_USERNAME", "sam")
    with patch.object(gh.requests, "get", side_effect=requests.ConnectionError()):
        assert "connexion" in gh.github_lister_repos().lower()


def test_arborescence_recherche_et_commits(monkeypatch):
    monkeypatch.setenv("GITHUB_USERNAME", "sam")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    meta = response(data={"default_branch": "main"})
    tree = response(data={"truncated": False, "tree": [
        {"path": "agents/agent_business_ia.md", "type": "blob"},
        {"path": "agents", "type": "tree"},
    ]})
    with patch.object(gh.requests, "get", side_effect=[meta, tree]):
        result = json.loads(gh.github_arborescence("sam/demo"))
    assert result["branch"] == "main" and len(result["files"]) == 1

    with patch.object(gh, "github_arborescence", return_value=json.dumps({
        "repository": "sam/demo", "files": [{"path": "agents/agent_business_ia.md"}]
    })):
        assert "agent_business_ia.md" in gh.github_rechercher_fichier("sam/demo", "business")

    with patch.object(gh.requests, "get", return_value=response(data=[{
        "sha": "abc", "html_url": "url", "commit": {"message": "initial", "author": {"date": "today"}}
    }])):
        assert "initial" in gh.github_derniers_commits("sam/demo")
