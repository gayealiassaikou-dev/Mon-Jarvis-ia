"""Persistance de la memoire : cinq etats distincts, aucune reinitialisation muette.

Aucune donnee reelle n'est touchee : ``conftest.py`` redirige ``memory/`` vers
``tmp_path``. Ces tests verifient qu'une absence de fichier est le seul cas qui
autorise une initialisation, et qu'aucune erreur de lecture ni corruption
n'ecrase ou ne remplace un fichier existant.
"""
import json
import os
import stat

import pytest

from core import memory_index
from core import memory_manager as module_memoire
from core.memory_manager import (
    ETAT_ABSENT,
    ETAT_ABSENT_INDEX_NON_VIDE,
    ETAT_ERREUR_LECTURE,
    ETAT_JSON_INVALIDE,
    ETAT_STRUCTURE_INVALIDE,
    ETAT_VALIDE,
    ETAT_VIDE,
    EcritureMemoireRefusee,
    MemoryManager,
    MemoireEndommagee,
)

CATEGORIES = (
    "souvenirs", "notes", "historique", "projets",
    "decisions", "preferences", "connaissances", "erreurs",
)


def chemin_memoire(tmp_path):
    return tmp_path / "memory" / "memory.json"


def ecrire(tmp_path, contenu):
    chemin = chemin_memoire(tmp_path)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(contenu, bytes):
        chemin.write_bytes(contenu)
    else:
        chemin.write_text(contenu, encoding="utf-8")
    return chemin


def memoire_valide(**valeurs):
    donnees = {categorie: [] for categorie in CATEGORIES}
    donnees.update(valeurs)
    return json.dumps(donnees, ensure_ascii=False)


class TestEtatsDeChargement:
    def test_fichier_absent_initialise_et_signale(self, tmp_path, caplog):
        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_ABSENT
        assert gestionnaire.creation_initiale is True
        assert gestionnaire.est_disponible() is True
        assert chemin_memoire(tmp_path).exists()
        assert set(json.loads(chemin_memoire(tmp_path).read_text("utf-8"))) == set(CATEGORIES)
        assert "initialisation d'une memoire" in caplog.text

    def test_fichier_vide_nest_pas_reinitialise(self, tmp_path, caplog):
        chemin = ecrire(tmp_path, b"")

        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_VIDE
        assert gestionnaire.est_disponible() is False
        assert chemin.read_bytes() == b""
        assert "Memoire indisponible" in caplog.text

    def test_fichier_blanc_traite_comme_vide(self, tmp_path):
        chemin = ecrire(tmp_path, b"   \n\t\n")

        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_VIDE
        assert chemin.read_bytes() == b"   \n\t\n"

    def test_json_invalide_preserve_octet_pour_octet(self, tmp_path):
        contenu = b'{"projets": [1, 2,'
        chemin = ecrire(tmp_path, contenu)

        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_JSON_INVALIDE
        assert isinstance(gestionnaire.erreur_chargement, MemoireEndommagee)
        assert chemin.read_bytes() == contenu

    def test_structure_invalide_preservee(self, tmp_path):
        contenu = b'["pas", "un", "objet"]'
        chemin = ecrire(tmp_path, contenu)

        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_STRUCTURE_INVALIDE
        assert chemin.read_bytes() == contenu

    def test_encodage_invalide_est_une_erreur_de_lecture(self, tmp_path):
        contenu = b"\xff\xfe\x00\x01"
        chemin = ecrire(tmp_path, contenu)

        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_ERREUR_LECTURE
        assert chemin.read_bytes() == contenu

    def test_permission_refusee_est_une_erreur_de_lecture(self, tmp_path):
        chemin = ecrire(tmp_path, memoire_valide(projets=["Hale-Bou-Rer"]))
        os.chmod(chemin, 0)
        try:
            gestionnaire = MemoryManager()
            assert gestionnaire.etat_chargement == ETAT_ERREUR_LECTURE
            assert gestionnaire.est_disponible() is False
        finally:
            os.chmod(chemin, stat.S_IRUSR | stat.S_IWUSR)

    def test_memoire_valide_chargee_sans_reecriture(self, tmp_path):
        chemin = ecrire(tmp_path, memoire_valide(projets=["Hale-Bou-Rer"]))
        avant = chemin.stat().st_mtime_ns

        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_VALIDE
        assert gestionnaire.est_disponible() is True
        assert gestionnaire.memoire["projets"] == ["Hale-Bou-Rer"]
        assert chemin.stat().st_mtime_ns == avant

    def test_memoire_valide_incomplete_completee_sans_perte(self, tmp_path):
        chemin = ecrire(tmp_path, json.dumps({"projets": ["Mon-Jarvis-ia"]}))

        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_VALIDE
        assert gestionnaire.memoire["projets"] == ["Mon-Jarvis-ia"]
        donnees = json.loads(chemin.read_text("utf-8"))
        assert set(donnees) == set(CATEGORIES)
        assert donnees["projets"] == ["Mon-Jarvis-ia"]

    def test_memoire_valide_sans_aucun_contenu(self, tmp_path):
        ecrire(tmp_path, memoire_valide())

        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_VALIDE
        assert gestionnaire.est_disponible() is True
        assert gestionnaire.memoire == {categorie: [] for categorie in CATEGORIES}


class TestRefusDEcriture:
    @pytest.mark.parametrize(
        "contenu, etat",
        [
            (b"", ETAT_VIDE),
            (b'{"projets": [', ETAT_JSON_INVALIDE),
            (b"[]", ETAT_STRUCTURE_INVALIDE),
            (b"\xff\xfe", ETAT_ERREUR_LECTURE),
        ],
    )
    def test_ajout_refuse_et_fichier_intact(self, tmp_path, contenu, etat):
        chemin = ecrire(tmp_path, contenu)

        gestionnaire = MemoryManager()
        assert gestionnaire.etat_chargement == etat

        with pytest.raises(EcritureMemoireRefusee):
            gestionnaire.sauvegarder()
        with pytest.raises(EcritureMemoireRefusee):
            gestionnaire.ajouter_souvenir({"texte": "ne doit jamais etre ecrit"})
        with pytest.raises(EcritureMemoireRefusee):
            gestionnaire.ajouter_echange("question", "reponse")

        assert chemin.read_bytes() == contenu
        assert not os.path.exists(str(chemin) + ".tmp")

    def test_etat_diagnostic_sans_ecriture(self, tmp_path):
        contenu = b"{casse"
        chemin = ecrire(tmp_path, contenu)

        diagnostic = MemoryManager().etat()

        assert diagnostic["etat"] == ETAT_JSON_INVALIDE
        assert diagnostic["ecriture_autorisee"] is False
        assert diagnostic["erreur"]
        assert chemin.read_bytes() == contenu


class TestAbsenceAvecIndex:
    def test_index_non_vide_interdit_la_creation_sur_termux(self, tmp_path, monkeypatch):
        # Sur le telephone, une absence de memory.json avec un index rempli
        # peut signifier une perte locale : on refuse de recreer une memoire.
        monkeypatch.setattr(module_memoire, "_execution_termux", lambda: True)
        assert memory_index.indexer_echange("question reelle", "reponse reelle") is True
        chemin = chemin_memoire(tmp_path)
        assert not chemin.exists()

        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_ABSENT_INDEX_NON_VIDE
        assert gestionnaire.creation_initiale is False
        assert gestionnaire.est_disponible() is False
        assert not chemin.exists()
        with pytest.raises(EcritureMemoireRefusee):
            gestionnaire.ajouter_echange("question", "reponse")
        assert not chemin.exists()

    def test_index_absent_autorise_la_premiere_initialisation(self, tmp_path, caplog):
        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_ABSENT
        # L'initialisation ne cree aucun index : elle ne peut donc rien effacer.
        assert memory_index.etat_index() == ("absent", 0)

    def test_deploiement_neuf_index_versionne_cree_une_memoire_vide(
        self, tmp_path, monkeypatch, caplog
    ):
        # Serveur (Velixir) : memory.json est ignore par Git, memory_index.db
        # est versionne. Aucun fichier de memoire n'existe, on en cree un vide
        # sans effacer ni modifier l'index.
        monkeypatch.setattr(module_memoire, "_execution_termux", lambda: False)
        assert memory_index.indexer_echange("question deja indexee", "reponse") is True
        assert memory_index.etat_index() == ("ok", 1)
        chemin = chemin_memoire(tmp_path)
        assert not chemin.exists()

        gestionnaire = MemoryManager()

        assert gestionnaire.etat_chargement == ETAT_ABSENT
        assert gestionnaire.creation_initiale is True
        assert gestionnaire.est_disponible() is True
        assert set(gestionnaire.memoire) == set(CATEGORIES)
        assert chemin.exists()
        assert memory_index.etat_index() == ("ok", 1)
        assert "initialisation d'une memoire neuve" in caplog.text

        gestionnaire.ajouter_echange("question serveur", "reponse serveur")
        assert memory_index.etat_index() == ("ok", 2)


class TestIndexJamaisEfface:
    def test_index_conserve_si_memory_json_invalide(self, tmp_path):
        memory_index.indexer_echange("premiere question", "premiere reponse")
        memory_index.indexer_echange("seconde question", "seconde reponse")
        assert memory_index.etat_index() == ("ok", 2)
        ecrire(tmp_path, b'{"historique": [')

        resultat = memory_index.indexer_tout(force=True)

        assert resultat["refuse"] is True
        assert resultat["etat_source"] == "json_invalide"
        assert memory_index.etat_index() == ("ok", 2)

    def test_index_conserve_si_memoire_valide_mais_vide(self, tmp_path):
        memory_index.indexer_echange("premiere question", "premiere reponse")
        memory_index.indexer_echange("seconde question", "seconde reponse")
        ecrire(tmp_path, memoire_valide())

        resultat = memory_index.indexer_tout(force=True)

        assert resultat["refuse"] is True
        assert resultat["etat_source"] == "vide_alors_qu_indexe"
        assert memory_index.etat_index() == ("ok", 2)

    def test_reindexation_normale_quand_la_source_est_valide(self, tmp_path):
        echanges = [
            {"question": "q1", "reponse": "r1"},
            {"question": "q2", "reponse": "r2"},
        ]
        ecrire(tmp_path, memoire_valide(historique=echanges))

        resultat = memory_index.indexer_tout(force=True)

        assert resultat.get("refuse") is None
        assert resultat["ajoutes"] == 2
        assert memory_index.etat_index() == ("ok", 2)

    def test_etat_index_ne_cree_rien(self, tmp_path):
        assert memory_index.etat_index() == ("absent", 0)
        assert not (tmp_path / "memory" / "memory_index.db").exists()


class TestEcritureAtomique:
    def test_ajout_puis_relecture(self, tmp_path):
        gestionnaire = MemoryManager()
        resultat = gestionnaire.ajouter_souvenir({"texte": "fait verifie"})

        assert resultat is None or isinstance(resultat, str)
        chemin = chemin_memoire(tmp_path)
        assert not os.path.exists(str(chemin) + ".tmp")
        donnees = json.loads(chemin.read_text("utf-8"))
        assert donnees["souvenirs"] == [{"texte": "fait verifie"}]

        relu = MemoryManager()
        assert relu.etat_chargement == ETAT_VALIDE
        assert relu.memoire["souvenirs"] == [{"texte": "fait verifie"}]
