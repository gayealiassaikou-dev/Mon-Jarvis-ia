"""Tests hors ligne du module de vision et de son adaptateur Gemini."""

import pytest
from io import BytesIO

from core.vision import ErreurVision, TAILLE_MAX_IMAGE, analyser_image, detecter_type_image
from interface.conversation_store import ConversationStore


PNG = (
    b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR"
    + b"\x00\x00\x00\x01\x00\x00\x00\x01" + b"\x00" * 5
)


def test_reconnait_signature_png():
    assert detecter_type_image("image/png", PNG) == "image/png"


def test_refuse_mime_non_autorise_ou_signature_invalide():
    with pytest.raises(ErreurVision, match="Format d'image invalide"):
        detecter_type_image("image/svg+xml", b"<svg></svg>")
    with pytest.raises(ErreurVision, match="Format d'image invalide"):
        detecter_type_image("image/png", b"pas une image")


def test_refuse_resolution_png_excessive():
    png = bytearray(PNG)
    png[16:20] = (100_000).to_bytes(4, "big")
    png[20:24] = (100_000).to_bytes(4, "big")
    with pytest.raises(ErreurVision, match="25 mégapixels"):
        detecter_type_image("image/png", bytes(png))


def test_refuse_image_trop_volumineuse_avant_appel_fournisseur():
    with pytest.raises(ErreurVision, match="8 Mo"):
        analyser_image(PNG + b"x" * TAILLE_MAX_IMAGE, "image/png", cle="factice")


def test_transmet_image_au_fournisseur_et_retourne_texte():
    class Reponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "Un écran de connexion."}]}}]}

    class Client:
        def post(self, url, **kwargs):
            assert url.endswith("/gemini-3.5-flash-lite:generateContent")
            assert kwargs["headers"]["x-goog-api-key"] == "cle-factice"
            part = kwargs["json"]["contents"][0]["parts"][1]["inline_data"]
            assert part["mime_type"] == "image/png"
            assert part["data"]
            return Reponse()

    assert analyser_image(PNG, "image/png", cle="cle-factice", session_http=Client()) == "Un écran de connexion."


def test_reponse_vide_et_fournisseur_indisponible_sont_signales():
    class ReponseVide:
        def raise_for_status(self):
            pass

        def json(self):
            return {"candidates": [{"content": {"parts": []}}]}

    class ClientVide:
        def post(self, *args, **kwargs):
            return ReponseVide()

    with pytest.raises(ErreurVision, match="aucune analyse"):
        analyser_image(PNG, "image/png", cle="cle-factice", session_http=ClientVide())

    class ClientHS:
        def post(self, *args, **kwargs):
            raise __import__("requests").Timeout("timeout")

    with pytest.raises(ErreurVision, match="momentanément indisponible"):
        analyser_image(PNG, "image/png", cle="cle-factice", session_http=ClientHS())


def test_route_authentifiee_persiste_resume_sans_image(monkeypatch, tmp_path):
    import interface.app as module

    monkeypatch.setenv("JARVIS_WEB_PASSWORD", "")
    monkeypatch.setattr(module, "conversation_store", ConversationStore(tmp_path / "conv.db"))
    monkeypatch.setattr(module, "analyser_image", lambda *args, **kwargs: "Une fenêtre de connexion avec un bouton Continuer.")
    module.app.config["TESTING"] = True
    client = module.app.test_client()
    client.get("/")
    with client.session_transaction() as session:
        csrf = session["csrf"]

    resultat = client.post(
        "/api/vision/analyser",
        headers={"X-CSRF-Token": csrf},
        data={"image": (BytesIO(PNG), "capture.png", "image/png"), "question": "Que vois-tu ?"},
        content_type="multipart/form-data",
    )
    assert resultat.status_code == 200
    donnees = resultat.get_json()
    assert donnees["reponse"].startswith("Une fenêtre")
    assert module.conversation_store.obtenir_contexte_image(donnees["conversation_id"]) == donnees["reponse"]
    contexte_suivi = module._avec_contexte_image("À quoi sert Continuer ?", donnees["reponse"])
    assert "À quoi sert Continuer ?" in contexte_suivi
    assert donnees["reponse"] in contexte_suivi
    messages = module.conversation_store.obtenir_messages(donnees["conversation_id"])
    assert len(messages) == 2
    assert all("data:image" not in message["content"] for message in messages)

    refuse = client.post("/api/vision/analyser", data={"image": (BytesIO(PNG), "capture.png", "image/png")})
    assert refuse.status_code == 400
