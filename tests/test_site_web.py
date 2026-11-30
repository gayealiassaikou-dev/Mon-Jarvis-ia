"""Tests de l'outil ``creer_site_web``.

Tout est ecrit dans le sandbox de test (``tmp_path/espace_travail``) grace a
l'isolation automatique de ``tests/conftest.py`` : aucun fichier du depot n'est
touche.
"""
import os
import unittest

import core.ai_engine as moteur
from core.agent_permissions import PERMISSIONS_AGENTS, TOUS_LES_OUTILS
from core.tools_schema import FONCTIONS_DISPONIBLES, OUTILS
from core.tools_site_web import creer_site_web


def _dossier_site(nom):
    return os.path.join("espace_travail", nom)


class TestCreerSiteWeb(unittest.TestCase):
    def test_cree_les_trois_fichiers(self):
        resultat = creer_site_web("mon-site", titre="Ma boutique", description="Vente")

        self.assertIn("cree et verifie", resultat)
        dossier = _dossier_site("mon-site")
        self.assertTrue(os.path.isdir(dossier))
        for nom_fichier in ("index.html", "style.css", "script.js"):
            self.assertTrue(os.path.isfile(os.path.join(dossier, nom_fichier)), nom_fichier)

        html = open(os.path.join(dossier, "index.html"), encoding="utf-8").read()
        self.assertIn("Ma boutique", html)
        self.assertIn("Vente", html)
        self.assertIn('<meta name="viewport"', html)
        self.assertIn('href="style.css"', html)
        self.assertIn('src="script.js"', html)

        css = open(os.path.join(dossier, "style.css"), encoding="utf-8").read()
        # Mise en page qui s'adapte a la largeur du telephone.
        self.assertIn("max-width", css)
        self.assertIn("box-sizing", css)

        js = open(os.path.join(dossier, "script.js"), encoding="utf-8").read()
        self.assertIn("addEventListener", js)

    def test_ecrit_uniquement_dans_espace_travail(self):
        creer_site_web("site-isole")
        self.assertTrue(os.path.isfile(os.path.join(_dossier_site("site-isole"), "index.html")))
        # Aucun fichier parasite a la racine du sandbox.
        self.assertFalse(os.path.exists("index.html"))
        self.assertFalse(os.path.exists("style.css"))
        self.assertFalse(os.path.exists("script.js"))

    def test_refuse_un_nom_invalide(self):
        for nom in ("", "  ", "../evasion", "mon site", "site/autre", "a" * 41, None, 42):
            resultat = creer_site_web(nom)
            self.assertTrue(resultat.startswith("Erreur"), (nom, resultat))
        self.assertFalse(os.path.exists(os.path.join("..", "evasion")))

    def test_refuse_d_ecraser_un_site_existant(self):
        premier = creer_site_web("deja-la", titre="Version 1")
        self.assertIn("cree et verifie", premier)

        second = creer_site_web("deja-la", titre="Version 2")
        self.assertTrue(second.startswith("Erreur"))
        self.assertIn("existe deja", second)

        html = open(os.path.join(_dossier_site("deja-la"), "index.html"), encoding="utf-8").read()
        self.assertIn("Version 1", html)
        self.assertNotIn("Version 2", html)

    def test_verification_independante_du_resultat(self):
        moteur_instance = moteur.AIEngine()
        arguments = {"nom": "verifie"}

        resultat = creer_site_web(**arguments)
        verification = moteur_instance._verifier_resultat_outil(
            "creer_site_web", arguments, resultat
        )
        self.assertIs(verification["verifie"], True)

        echec = moteur_instance._verifier_resultat_outil(
            "creer_site_web", arguments, "Erreur : nom invalide"
        )
        self.assertIs(echec["verifie"], False)


class TestBranchementCreerSiteWeb(unittest.TestCase):
    def test_present_dans_le_schema(self):
        noms = [outil["function"]["name"] for outil in OUTILS]
        self.assertIn("creer_site_web", noms)
        self.assertIn("creer_site_web", FONCTIONS_DISPONIBLES)

    def test_permissions_developpeur(self):
        self.assertIn("creer_site_web", TOUS_LES_OUTILS)
        self.assertIn("creer_site_web", PERMISSIONS_AGENTS["01_developpeur"])

    def test_outil_connu_du_garde_fou(self):
        from core.tool_guard import outil_connu
        self.assertTrue(outil_connu("creer_site_web"))


if __name__ == "__main__":
    unittest.main()
