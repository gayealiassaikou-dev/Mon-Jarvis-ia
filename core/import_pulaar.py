"""Import du lexique Pulaar de Daande-Lenol dans la memoire qualifiee.

Lecture seule cote Daande-Lenol. Par defaut : essai a blanc (rien n'est ecrit).
Avec --ecrire : sauvegarde de memoire_qualifiee.json puis import.
"""
import collections
import json
import os
import shutil
import sys

from core import chemins
from core.memoire_qualifiee import FIABLE, INCERTAIN, MemoireQualifiee

SOURCE = os.path.expanduser("~/Daande-Lenol/docs/pulaar-lexique.json")


def convertir(e):
    ident = e.get("id")
    mot = (e.get("mot") or "").strip()
    sens = (e.get("sens") or "").strip()
    if not ident or not mot or not sens:
        return None
    contenu = "Pulaar du Fouta-Toro : %s = %s" % (mot, sens)
    note = (e.get("note") or "").strip()
    if note:
        contenu += " (%s)" % note
    return {
        "contenu": contenu,
        "categorie": "pulaar_fouta_toro",
        "fiabilite": FIABLE if e.get("statut") == "valide" else INCERTAIN,
        "source": "daande-lenol:pulaar-lexique.json#%s (%s)"
        % (ident, e.get("source", "?")),
        "sujet": "pulaar:%s" % ident,
    }


def main():
    ecrire = "--ecrire" in sys.argv
    with open(SOURCE, encoding="utf-8") as f:
        entrees = json.load(f)
    items = [c for c in (convertir(e) for e in entrees) if c]
    repartition = collections.Counter(i["fiabilite"] for i in items)
    print("Entrees lues :", len(entrees), "| convertibles :", len(items))
    print("Fiabilite :", dict(repartition))
    for i in items[:2]:
        print(" exemple :", i["contenu"], "|", i["fiabilite"], "|", i["source"])
    if not ecrire:
        print("Essai a blanc : rien n'a ete ecrit. Ajouter --ecrire pour importer.")
        return
    cible = os.path.join(chemins.dossier_memoire(), "memoire_qualifiee.json")
    if os.path.exists(cible):
        shutil.copy2(cible, cible + ".avant_pulaar")
        print("Sauvegarde :", cible + ".avant_pulaar")
    memoire = MemoireQualifiee()
    ajoutes = doublons = contradictions = 0
    for i in items:
        r = memoire.ajouter(**i)
        if r["doublon"]:
            doublons += 1
        else:
            ajoutes += 1
        contradictions += len(r["contradictions"])
    print("Ajoutes :", ajoutes, "| doublons :", doublons,
          "| contradictions :", contradictions)


if __name__ == "__main__":
    main()
