"""Tests hors ligne de l'OCR local et du raccordement web de capture."""

from io import BytesIO
from types import SimpleNamespace

import pytest

from core import vision


PNG = (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR"
       + b"\x00\x00\x00\x01\x00\x00\x00\x01" + b"\x00" * 5)


def test_ocr_local_appelle_tesseract_sans_fichier_et_cache(monkeypatch):
    vision._OCR_CACHE.clear()
    appels = []
    monkeypatch.setattr(vision.shutil, "which", lambda nom: "/usr/bin/tesseract")

    def faux_run(args, **kwargs):
        appels.append((args, kwargs))
        assert kwargs["input"] == PNG
        tsv = (
            "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
            "5\t1\t1\t1\t1\t1\t10\t20\t60\t12\t90\tErreur\n"
            "5\t1\t1\t1\t1\t2\t74\t20\t40\t12\t90\tvisible\n"
        )
        return SimpleNamespace(returncode=0, stdout=tsv.encode(), stderr=b"")

    monkeypatch.setattr(vision.subprocess, "run", faux_run)
    texte = "[zone x=10, y=20, largeur=104, hauteur=12] Erreur visible"
    assert vision.lire_capture_localement(PNG, "image/png") == (texte, False)
    assert vision.lire_capture_localement(PNG, "image/png") == (texte, True)
    assert len(appels) == 1


def test_ocr_signale_absence_du_moteur_et_format_invalide(monkeypatch):
    vision._OCR_CACHE.clear()
    monkeypatch.setattr(vision.shutil, "which", lambda nom: None)
    with pytest.raises(vision.ErreurVision, match="installe Tesseract"):
        vision.lire_capture_localement(PNG, "image/png")
    with pytest.raises(vision.ErreurVision, match="Format d'image"):
        vision.lire_capture_localement(b"bad", "image/png")


def test_route_capture_exige_ticket_valide_et_ne_demande_pas_analyse_distante(monkeypatch, tmp_path):
    import interface.app as module
    from interface.conversation_store import ConversationStore

    monkeypatch.setenv("JARVIS_WEB_PASSWORD", "")
    monkeypatch.setattr(module, "conversation_store", ConversationStore(tmp_path / "conversations.db"))
    monkeypatch.setattr(module, "lire_capture_localement", lambda *a, **k: ("Bonjour écran", False))
    module.app.config["TESTING"] = True
    client = module.app.test_client()
    client.get("/")
    with client.session_transaction() as session:
        csrf = session["csrf"]
    ticket = client.post(
        "/api/ecran/session", json={}, headers={"X-CSRF-Token": csrf}
    ).get_json()["ticket"]
    capture = client.post(
        "/api/ecran/capture", data=PNG,
        headers={"Authorization": "Bearer " + ticket, "Content-Type": "image/png"},
    )
    assert capture.status_code == 200
    assert capture.get_json()["analyse_distante"] is False
    assert client.post(
        "/api/ecran/capture", data=PNG,
        headers={"Authorization": "Bearer " + ticket, "Content-Type": "image/png"},
    ).status_code == 401
    messages = module.conversation_store.obtenir_messages(capture.get_json()["conversation_id"])
    assert messages[-1]["content"] == "Texte reconnu sur l’écran :\n\nBonjour écran"
    appel = {}
    monkeypatch.setattr(
        module.jarvis, "traiter_commande",
        lambda commande, **kwargs: appel.update(kwargs) or "Explication de l'écran.",
    )
    suivi = client.post(
        "/chat",
        json={"message": "Explique ce texte", "conversation_id": capture.get_json()["conversation_id"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert suivi.status_code == 200
    assert "Bonjour écran" in appel["contexte_additionnel"]
    assert client.get(
        "/api/ecran/resultat/" + ticket,
        headers={"X-CSRF-Token": csrf},
    ).get_json()["pret"] is True
    suppression = client.delete(
        "/api/ecran/contexte",
        json={"conversation_id": capture.get_json()["conversation_id"]},
        headers={"X-CSRF-Token": csrf},
    )
    assert suppression.get_json()["ok"] is True
    assert module.conversation_store.obtenir_contexte_image(capture.get_json()["conversation_id"]) is None


def test_ticket_capture_refuse_les_demandes_sans_autorisation_csrf(monkeypatch):
    import interface.app as module
    monkeypatch.setenv("JARVIS_WEB_PASSWORD", "")
    client = module.app.test_client()
    assert client.post("/api/ecran/session", json={}).status_code == 400
    assert client.post("/api/ecran/capture", data=PNG, headers={
        "Authorization": "Bearer invalide", "Content-Type": "image/png",
    }).status_code == 401
