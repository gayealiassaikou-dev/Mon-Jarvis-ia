"""Import de la prononciation Pulaar de Daande-Lenol dans la memoire qualifiee.

Essai a blanc par defaut. Avec --ecrire : sauvegarde puis import.
Tout est importe comme 'incertain' : le statut 'valide' de Daande-Lenol est
conserve dans la source, sans valeur de validation humaine prouvee.
"""
import collections
import json
import os
import shutil
import sys

from core import chemins
from core.memoire_qualifiee import INCERTAIN, MemoireQualifiee

SOURCE = os.path.expanduser("~/Daande-Lenol/docs/pulaar-pronunciation.json")


def convertir(e):
    ident = e.get("id")
    mot = (e.get("mot") or "").strip()
    phon = (e.get("phonetique") or "").strip()
    if not ident or not mot or not phon:
        return None
    variantes = e.get("variantes")
    if not isinstance(variantes, dict):
        variantes = {}
    fouta = any("fouta" in str(k).lower() for k in variantes)
    etiquette = "Prononciation Pulaar du Fouta-Toro" if fouta else (
        "Prononciation Pulaar (variante non confirmee pour le Fouta-Toro)"
    )
    contenu = "%s : %s | %s" % (etiquette, mot, phon)
    note = str(variantes.get("note") or "").strip()
    if note:
        contenu += " | Note : %s" % note
    contexte = (e.get("contexte") or "").strip()
    if contexte:
        contenu += " | Contexte : %s" % contexte
    source = "daande-lenol:pulaar-pronunciation.json#%s | statut Daande-Lenol : %s" % (
        ident, e.get("statut", "?"),
    )
    return {
        "contenu": contenu[:900],
        "categorie": "pulaar_fouta_toro" if fouta else "pulaar_variante_non_confirmee",
        "fiabilite": INCERTAIN,
        "source": source,
        "sujet": "pulaar-pron:%s" % ident,
    }, e.get("statut")


def main():
    ecrire = "--ecrire" in sys.argv
    with open(SOURCE, encoding="utf-8") as f:
        entrees = json.load(f)
    items = [r for r in (convertir(e) for e in entrees) if r]
    print("Entrees lues :", len(entrees), "| convertibles :", len(items))
    print("Statut d'origine :", dict(collections.Counter(i[1] for i in items)))
    print("Classement :", dict(collections.Counter(i[0]["categorie"] for i in items)))
    for i in items[:2]:
        print(" exemple :", i[0]["contenu"][:140], "|", i[0]["source"])
    if not ecrire:
        print("Essai a blanc : rien n'a ete ecrit. Ajouter --ecrire pour importer.")
        return
    cible = os.path.join(chemins.dossier_memoire(), "memoire_qualifiee.json")
    if os.path.exists(cible):
        shutil.copy2(cible, cible + ".avant_pulaar_pron")
        print("Sauvegarde :", cible + ".avant_pulaar_pron")
    memoire = MemoireQualifiee()
    ajoutes = doublons = 0
    for i in items:
        r = memoire.ajouter(**i[0])
        if r["doublon"]:
            doublons += 1
        else:
            ajoutes += 1
    print("Ajoutes :", ajoutes, "| doublons :", doublons)


if __name__ == "__main__":
    main()
