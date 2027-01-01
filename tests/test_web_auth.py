"""Tests de l'authentification web (C1), sans dependance ni appel reseau."""

import os
import re
import time
import unittest
from unittest.mock import patch

from interface import app as app_module
from interface.app import app

MOT_DE_PASSE = "mot-de-passe-de-test-c1"


def _extraire_csrf(page):
    correspondance = re.search(
        r'name="csrf" value="([^"]+)"',
        page.decode("utf-8"),
    )
    if correspondance is None:
        raise AssertionError("Jeton CSRF absent de la page de connexion.")
    return correspondance.group(1)


class TestWebAuth(unittest.TestCase):
    def setUp(self):
        self._host = app.config.get("JARVIS_WEB_HOST")
        app.config["JARVIS_WEB_HOST"] = "127.0.0.1"
        self.addCleanup(lambda: app.config.__setitem__("JARVIS_WEB_HOST", self._host))
        self._env = patch.dict(os.environ, {"JARVIS_WEB_PASSWORD": MOT_DE_PASSE})
        self._env.start()
        self.addCleanup(self._env.stop)
        app_module._reinitialiser_limite_connexions()
        self.addCleanup(app_module._reinitialiser_limite_connexions)
        self.client = app.test_client()

    def _page_connexion(self):
        reponse = self.client.get("/login")
        self.assertEqual(reponse.status_code, 200)
        return _extraire_csrf(reponse.data)

    def _connecter(self, mot_de_passe=MOT_DE_PASSE):
        jeton = self._page_connexion()
        return self.client.post(
            "/login",
            data={"mot_de_passe": mot_de_passe, "csrf": jeton},
        )

    def test_acces_public_sans_session(self):
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_api_accessible_sans_session(self):
        self.assertEqual(self.client.get("/api/missions").status_code, 200)

    def test_health_reste_public(self):
        reponse = self.client.get("/health")
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data, b"ok")

    def test_login_redirige_vers_accueil(self):
        reponse = self.client.get("/login")
        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(reponse.headers["Location"], "/")

    def test_csrf_reste_obligatoire_sans_authentification(self):
        sans = self.client.post("/activite/demarrer", json={})
        invalide = self.client.post(
            "/activite/demarrer", json={}, headers={"X-CSRF-Token": "bad"}
        )
        self.assertEqual(sans.status_code, 400)
        self.assertEqual(invalide.status_code, 400)

    def test_authentification_desactivee_sans_mot_de_passe(self):
        with patch.dict(os.environ, {"JARVIS_WEB_PASSWORD": ""}):
            self.assertEqual(self.client.get("/").status_code, 200)
            reponse = self.client.get("/login")
            self.assertEqual(reponse.status_code, 302)
            self.assertEqual(reponse.headers["Location"], "/")

    def test_csrf_exige_aussi_en_mode_local_sans_auth(self):
        with patch.dict(os.environ, {"JARVIS_WEB_PASSWORD": ""}):
            self.assertEqual(self.client.post("/activite/demarrer", json={}).status_code, 400)
            page = self.client.get("/")
            csrf = page.data.decode().split('name="csrf-token" content="')[1].split('"')[0]
            reponse = self.client.post("/activite/demarrer", json={}, headers={"X-CSRF-Token": csrf})
        self.assertEqual(reponse.status_code, 200)

    def test_acces_distant_public_sans_mot_de_passe(self):
        with patch.dict(os.environ, {"JARVIS_WEB_PASSWORD": ""}):
            reponse = self.client.get(
                "/", environ_base={"REMOTE_ADDR": "192.0.2.4"}
            )
        self.assertEqual(reponse.status_code, 200)

    def test_post_public_exige_csrf(self):
        page = self.client.get("/")
        csrf = page.data.decode().split(
            'name="csrf-token" content="'
        )[1].split('"')[0]
        sans = self.client.post("/activite/demarrer", json={})
        invalide = self.client.post(
            "/activite/demarrer", json={}, headers={"X-CSRF-Token": "bad"}
        )
        valide = self.client.post(
            "/activite/demarrer", json={}, headers={"X-CSRF-Token": csrf}
        )
        self.assertEqual(sans.status_code, 400)
        self.assertEqual(invalide.status_code, 400)
        self.assertEqual(valide.status_code, 200)


if __name__ == "__main__":
    unittest.main()
