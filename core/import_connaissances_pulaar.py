"""Import des fiches de connaissances de Daande-Lenol dans la memoire qualifiee.

Essai a blanc par defaut. Avec --ecrire : sauvegarde puis import.
Une fiche n'est classee Fouta-Toro que si sa variante le dit explicitement.
"""
import collections
import json
import os
import shutil
import sys

from core import chemins
from core.memoire_qualifiee import FIABLE, INCERTAIN, MemoireQualifiee

SOURCE = os.path.expanduser("~/Daande-Lenol/docs/knowledge-base.json")


def convertir(e):
    ident = e.get("id")
    mot = (e.get("mot_ou_expression") or "").strip()
    if not ident or not mot:
        return None
    variante = (e.get("variante_regionale") or "").strip()
    fouta = variante.lower().startswith("fouta")
    etiquette = "Pulaar du Fouta-Toro" if fouta else (
        "Pulaar (variante non confirmee pour le Fouta-Toro : %s)"
        % (variante or "non precisee")
    )
    traduction = (e.get("traduction") or "").strip()
    definition = (e.get("definition") or "").strip()[:600]
    contenu = "%s : %s" % (etiquette, mot)
    if traduction and traduction != mot:
        contenu += " = %s" % traduction
    if definition:
        contenu += " | %s" % definition
    source = "daande-lenol:knowledge-base.json#%s | %s | %s | %s | licence : %s" % (
        ident, e.get("source_originale", "?"), e.get("url_source", "?"),
        e.get("date_collecte", "?"), e.get("conditions_reutilisation", "?"),
    )
    return {
        "contenu": contenu,
        "categorie": "pulaar_fouta_toro" if fouta else "pulaar_variante_non_confirmee",
        "fiabilite": FIABLE if e.get("statut_validation") == "valide" else INCERTAIN,
        "source": source,
        "sujet": "pulaar-kb:%s" % ident,
    }, variante, e.get("niveau_confiance"), e.get("statut_validation")


def main():
    ecrire = "--ecrire" in sys.argv
    with open(SOURCE, encoding="utf-8") as f:
        fiches = json.load(f)
    items = []
    for e in fiches:
        r = convertir(e)
        if r:
            items.append(r)
            print("-", e.get("mot_ou_expression"), "|", r[1] or "variante non precisee",
                  "|", r[2], "|", r[3], "->", r[0]["categorie"])
    repartition = collections.Counter(i[0]["categorie"] for i in items)
    print("Fiches lues :", len(fiches), "| convertibles :", len(items))
    print("Classement :", dict(repartition))
    if not ecrire:
        print("Essai a blanc : rien n'a ete ecrit. Ajouter --ecrire pour importer.")
        return
    cible = os.path.join(chemins.dossier_memoire(), "memoire_qualifiee.json")
    if os.path.exists(cible):
        shutil.copy2(cible, cible + ".avant_pulaar_kb")
        print("Sauvegarde :", cible + ".avant_pulaar_kb")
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
