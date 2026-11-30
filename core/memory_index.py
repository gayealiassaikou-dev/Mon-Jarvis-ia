"""Index SQLite FTS5 pour recherche pertinence dans memory.json."""
import json
import os
import sqlite3
from datetime import datetime

from core import chemins

CHEMIN_MEMORY = chemins.chemin_memory_json()
CHEMIN_INDEX = chemins.chemin_memory_index()


ETAT_SOURCE_ABSENTE = "absent"
ETAT_SOURCE_VIDE = "vide"
ETAT_SOURCE_JSON_INVALIDE = "json_invalide"
ETAT_SOURCE_ERREUR_LECTURE = "erreur_lecture"
ETAT_SOURCE_VALIDE = "valide"


def _lire_memory():
    """Retourne (etat, echanges) sans creer ni modifier memory.json."""
    if not os.path.exists(CHEMIN_MEMORY):
        return ETAT_SOURCE_ABSENTE, []
    try:
        with open(CHEMIN_MEMORY, "rb") as f:
            brut = f.read()
    except (OSError, ValueError):
        return ETAT_SOURCE_ERREUR_LECTURE, []
    if not brut.strip():
        return ETAT_SOURCE_VIDE, []
    try:
        data = json.loads(brut.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return ETAT_SOURCE_JSON_INVALIDE, []
    if isinstance(data, dict):
        echanges = (
            data.get("echanges")
            or data.get("conversations")
            or data.get("historique", [])
        )
    elif isinstance(data, list):
        echanges = data
    else:
        return ETAT_SOURCE_JSON_INVALIDE, []
    if not isinstance(echanges, list):
        return ETAT_SOURCE_JSON_INVALIDE, []
    return ETAT_SOURCE_VALIDE, echanges


def _charger_memory():
    """Compatibilite : liste des echanges (vide si la source est illisible)."""
    return _lire_memory()[1]


def etat_index():
    """Etat de l'index sans le creer : (etat, nombre d'echanges indexes).

    ``nombre`` vaut ``None`` si l'index existe mais n'a pas pu etre lu.
    """
    if not os.path.exists(CHEMIN_INDEX):
        return "absent", 0
    try:
        if os.path.getsize(CHEMIN_INDEX) == 0:
            return "vide", 0
        uri = "file:%s?mode=ro" % CHEMIN_INDEX
        conn = sqlite3.connect(uri, uri=True, timeout=1)
    except (OSError, sqlite3.Error):
        return "illisible", None
    try:
        nombre = conn.execute("SELECT COUNT(*) FROM echanges").fetchone()[0]
        return "ok", int(nombre)
    except sqlite3.Error:
        return "illisible", None
    finally:
        conn.close()


def _connecter():
    os.makedirs(os.path.dirname(CHEMIN_INDEX), exist_ok=True)
    conn = sqlite3.connect(CHEMIN_INDEX)
    conn.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS echanges
        USING fts5(question, reponse, categorie, timestamp UNINDEXED, tokenize='unicode61')
    """)
    return conn


def indexer_tout(force=False):
    """Reindexe tous les echanges depuis memory.json.

    L'index n'est jamais vide quand la source est illisible ou vide alors
    qu'il contient deja des echanges : une perte de source ne doit pas
    detruire l'index de recherche.
    """
    etat, echanges = _lire_memory()
    conn = _connecter()
    try:
        deja = conn.execute("SELECT COUNT(*) FROM echanges").fetchone()[0]
        if etat != ETAT_SOURCE_VALIDE:
            return {
                "total": 0, "deja": deja, "ajoutes": 0,
                "refuse": True, "etat_source": etat,
                "raison": "memory.json non lisible : l'index n'a pas ete modifie",
            }
        if force and not echanges and deja:
            return {
                "total": 0, "deja": deja, "ajoutes": 0,
                "refuse": True, "etat_source": "vide_alors_qu_indexe",
                "raison": "memory.json ne contient aucun echange alors que "
                          "l'index en contient %d : index conserve" % deja,
            }
        if force:
            conn.execute("DELETE FROM echanges")
            deja = 0
        ajoutes = 0
        for i, e in enumerate(echanges):
            if i < deja and not force:
                continue
            if not isinstance(e, dict):
                continue
            q = str(e.get("question", ""))[:2000]
            r = str(e.get("reponse", ""))[:5000]
            c = str(e.get("categorie", "conversation"))
            ts = str(e.get("timestamp", e.get("date", "")))
            if not q:
                continue
            conn.execute(
                "INSERT INTO echanges (question, reponse, categorie, timestamp) VALUES (?, ?, ?, ?)",
                (q, r, c, ts),
            )
            ajoutes += 1
        conn.commit()
        return {"total": len(echanges), "deja": deja, "ajoutes": ajoutes}
    finally:
        conn.close()


def indexer_echange(question, reponse, categorie="conversation", timestamp=None):
    """Indexe un seul echange (appele apres ajout dans memory.json)."""
    if not question:
        return False
    conn = _connecter()
    try:
        from datetime import datetime
        ts = timestamp or datetime.now().isoformat(timespec="seconds")
        conn.execute(
            "INSERT INTO echanges (question, reponse, categorie, timestamp) VALUES (?, ?, ?, ?)",
            (str(question)[:2000], str(reponse)[:5000], str(categorie), str(ts)),
        )
        conn.commit()
        return True
    except Exception:
        return False
    finally:
        conn.close()


def rechercher(mot_cle, limite=5):
    """Recherche par pertinence (BM25). Retourne liste de dict."""
    if not mot_cle or len(str(mot_cle).strip()) < 2:
        return []
    # Nettoyer la requete pour FTS5 (enlever caracteres speciaux)
    import re
    q = re.sub(r"[^\w\s]", " ", str(mot_cle)).strip()
    if not q:
        return []
    conn = _connecter()
    try:
        cur = conn.execute("""
            SELECT question, reponse, categorie, timestamp, rank
            FROM echanges
            WHERE echanges MATCH ?
            ORDER BY rank
            LIMIT ?
        """, (q, limite))
        resultats = []
        for row in cur.fetchall():
            resultats.append({
                "question": row[0],
                "reponse": row[1],
                "categorie": row[2],
                "timestamp": row[3],
                "pertinence": round(-row[4], 3) if row[4] else 0,
            })
        return resultats
    except sqlite3.OperationalError:
        return []
    finally:
        conn.close()


def etat():
    conn = _connecter()
    try:
        n = conn.execute("SELECT COUNT(*) FROM echanges").fetchone()[0]
        return {"indexes": n, "chemin": CHEMIN_INDEX}
    finally:
        conn.close()


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "rebuild":
        print(indexer_tout(force=True))
    elif len(sys.argv) > 1:
        print("Recherche:", sys.argv[1])
        for r in rechercher(sys.argv[1]):
            print(f"  [{r['pertinence']}] {r['question'][:80]}")
    else:
        print("Etat:", etat())
        print("Index:", indexer_tout())
