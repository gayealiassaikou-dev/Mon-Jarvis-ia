"""Verifie que github_lire_fichier a tous ses imports (aucun reseau)."""
import base64
import unittest
from unittest.mock import patch

from core.tools_github import github_lire_fichier


class _FakeReponse:
    status_code = 200

    def json(self):
        return {
            "type": "file",
            "content": base64.b64encode(b"contenu de test").decode("ascii"),
        }


class TestGithubLireFichierImport(unittest.TestCase):
    def test_lit_un_fichier_sans_nameerror(self):
        with patch("core.tools_github.requests.get", return_value=_FakeReponse()):
            resultat = github_lire_fichier("proprietaire/depot", "agent.md")

        self.assertEqual(resultat, "contenu de test")


if __name__ == "__main__":
    unittest.main()
