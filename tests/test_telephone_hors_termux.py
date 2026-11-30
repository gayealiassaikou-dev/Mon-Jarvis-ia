"""Actions telephone hors Termux : message clair au lieu d'une erreur brute."""

import pytest

from core import actions_telephone


MESSAGE_ATTENDU = (
    "Cette action ne marche que sur ton téléphone (dans Termux), pas sur le site."
)


@pytest.fixture
def sans_termux(monkeypatch):
    """Simule un serveur sans aucune commande termux-* installee."""
    monkeypatch.setattr(actions_telephone.shutil, "which", lambda nom: None)


@pytest.mark.parametrize(
    "appel",
    [
        lambda: actions_telephone.lire_batterie(),
        lambda: actions_telephone.regler_volume(5),
        lambda: actions_telephone.lampe_torche("on"),
        lambda: actions_telephone.envoyer_notification("titre", "texte"),
        lambda: actions_telephone.lire_presse_papiers(),
        lambda: actions_telephone.regler_luminosite(128),
        lambda: actions_telephone.lire_wifi(),
        lambda: actions_telephone.lire_notifications(),
    ],
)
def test_message_hors_termux(sans_termux, appel):
    assert appel() == MESSAGE_ATTENDU


def test_batterie_fonctionne_quand_termux_est_present(monkeypatch):
    """Avec la commande presente, le comportement normal est conserve."""
    monkeypatch.setattr(
        actions_telephone.shutil, "which", lambda nom: f"/data/data/com.termux/bin/{nom}"
    )
    monkeypatch.setattr(
        actions_telephone,
        "_run_command",
        lambda cmd: '{"percentage": 80, "plugged": "UNPLUGGED"}',
    )
    assert actions_telephone.lire_batterie() == "Batterie : 80 % sur batterie"