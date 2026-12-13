"""Execution deterministe des actions simples - sans LLM."""
import re
import unicodedata
import os

from core.tool_guard import verifier_execution

# Formes destructives (verbales ou nominales) reconnues ici.
_VERBE_DESTRUCTIF_RE = re.compile(
    r"\b(?:supprime|supprimer|suppression|efface|effacer|effacement|"
    r"purge|purger|detruis|detruire|destruction|reinitialise|reinitialiser|"
    r"vide|vidage|vider|ecrase|ecraser|rm|rmdir|"
    r"nettoie|nettoyer|nettoyage|menage|"
    r"delete|deletes|deleted|remove|removes|removed|erase|erases|"
    r"wipe|wipes|trash|trashes|clean|cleanup)\b"
)

# Une negation ou une question ne doit jamais etre executee comme un ordre.
_NEGATION_DESTRUCTIVE_RE = re.compile(
    r"\bne\s+\w+\s+(?:pas|jamais)\b"
    r"|\bn['\u2019]\s*\w+\s+(?:pas|jamais)\b"
    r"|\bne\s+(?:pas|jamais)\s+\w+"
    r"|\b(?:pas|jamais|sans|aucun|aucune)\s+\w+"
    r"|\b(?:do\s+not|does\s+not|did\s+not|don['\u2019]?t|never|without|not)\s+\w+"
)
_INTERROGATIF_RE = re.compile(
    r"^\s*(?:comment|pourquoi|peux[- ]tu|pouvez[- ]vous|est[- ]?ce que|"
    r"que|quoi|quand|ou|qui|quel|quelle|quels|quelles|combien|"
    r"sais[- ]tu|dis[- ]moi|explique|expliquer)\b|\?\s*$"
)


def _normaliser_demande(texte):
    texte = unicodedata.normalize("NFKD", str(texte or "").lower())
    texte = "".join(
        caractere for caractere in texte
        if not unicodedata.combining(caractere)
    )
    return " ".join(texte.split())


def _instruction_destructive_explicite(objectif):
    """Vrai uniquement pour un ordre de suppression clair et non nie."""
    texte = _normaliser_demande(objectif)
    if _INTERROGATIF_RE.search(texte):
        return False
    if _NEGATION_DESTRUCTIVE_RE.search(texte):
        return False
    return bool(_VERBE_DESTRUCTIF_RE.search(texte))


def _refus_destructif(nom_outil, objectif, autorisation_destructive):
    """Refus structure avant toute suppression non explicitement autorisee."""
    if _instruction_destructive_explicite(objectif) and autorisation_destructive:
        return None

    if not _instruction_destructive_explicite(objectif):
        raison = (
            "Action destructive non executee : la demande n'est pas un ordre "
            "explicite (question, negation ou formulation ambigue)."
        )
        statut = "instruction_non_explicite"
    else:
        raison = (
            "Action destructive non executee : aucune autorisation "
            "explicite n'a ete donnee."
        )
        statut = "autorisation_absente"

    return {
        "ok": False,
        "refuse": True,
        "autorisation_requise": statut == "autorisation_absente",
        "outil": nom_outil,
        "statut": statut,
        "code": statut,
        "erreur": raison,
        "message": raison,
    }


# Liste explicite des outils que le chemin deterministe peut executer.
# Aucun outil hors de cette liste ne peut etre appele ici.
OUTILS_DETERMINISTES = (
    "ecrire_fichier",
    "executer_tests_python",
    "lire_fichier",
    "supprimer_fichier",
    "creer_dossier",
    "supprimer_dossier",
    "lister_fichiers",
    "creer_projet",
    "lister_projets",
    "lister_taches",
    "terminer_tache",
    "lampe_torche",
    "lire_batterie",
    "regler_volume",
    "lire_wifi",
)


def _refus_autorisation(nom_outil, agent, outils_autorises):
    """Retourne un refus structure, ou None si l'outil est autorise.

    Deny-by-default : sans liste explicite, ou sans l'outil dans cette
    liste, aucune execution n'est permise.
    """
    decision = verifier_execution(
        nom_outil,
        outils_autorises,
        agent=agent,
    )
    if decision["autorise"]:
        return None
    return {
        "ok": False,
        "refuse": True,
        "outil": nom_outil,
        "statut": decision["statut"],
        "code": decision["code"],
        "erreur": decision["raison"],
        "message": decision["raison"],
    }


# Un contenu qui decrit la tache a realiser n'est pas le contenu du fichier.
# Ex. « contenant une fonction qui calcule la moyenne » : ecrire ce texte
# dans le fichier produit une description de tache, jamais le code attendu.
_CONTENU_DESCRIPTION_RE = re.compile(
    r"\b(?:une?|la|le|les|des|du)\s+"
    r"(?:fonction|programme|script|classe|module|rapport|tests?|resultats?|"
    r"contenu|description|tableau|liste de)\b"
    r"|\bqui\s+(?:calcule|calculent|retourne|retournent|affiche|affichent|"
    r"permet|permettent|doit|doivent|prend|prennent|verifie|teste|contient)\b"
    r"|\b(?:a\s+partir|en\s+te\s+basant|selon|d'apres|inspire)\b"
)


def _contenu_est_une_description(contenu):
    """Vrai si le contenu decrit la tache au lieu d'etre son contenu."""
    return bool(_CONTENU_DESCRIPTION_RE.search(_normaliser_demande(contenu)))


def _extraire_chemin_et_contenu(objectif):
    """Detecte 'cree le fichier X contenant/avec contenu Y' -> (X, Y).

    Supporte notamment :
    - "cree le fichier X contenant Y"
    - "ecris le fichier X avec le contenu Y"
    - "ecris le fichier X avec exactement ce contenu : Y"
    Le contenu apres un ':' est conserve tel quel (y compris "puis"),
    sauf les consignes finales du type "Ne fais rien d'autre".

    Un contenu qui decrit la tache (ex. « une fonction qui calcule la
    moyenne ») n'est jamais ecrit : la fonction retourne (chemin, None) et
    la demande part au LLM, seul capable d'ecrire le vrai code.
    """
    verbe = (
        r"(?:cree|créé|creer|créer|ecris|écris|ecrire|écrire|crée|cree)"
    )
    patterns = [
        # "creer le fichier X contenant [exactement la chaine] Y"
        rf"{verbe}\s+(?:un\s+|le\s+)?fichier\s+([^\s]+)\s+contenant\s+(?:exactement\s+)?(?:la\s+)?(?:chaine|chaîne|texte|contenu\s+)?\s*(.+)",
        # "... avec le contenu/texte Y"
        rf"{verbe}\s+(?:un\s+|le\s+)?fichier\s+([^\s]+)\s+avec\s+(?:le\s+)?(?:contenu|texte)\s+(.+)",
        # "... avec [exactement ce/le] contenu : Y"
        rf"{verbe}\s+(?:un\s+|le\s+)?fichier\s+([^\s]+)\s+avec\s+(?:exactement\s+)?(?:ce|le)?\s*contenu\s*[:：]\s*(.+)",
    ]
    for pat in patterns:
        m = re.search(pat, objectif, re.IGNORECASE)
        if m:
            chemin = m.group(1).strip("'\",.;")
            contenu = m.group(2).strip()
            avec_colon = ":" in m.group(0) or "：" in m.group(0)

            # Couper au premier " et " / " puis " / ";" seulement pour les
            # formes sans ':' (fin d'instruction de contenu). Un contenu
            # introduit par ':' peut legitiment contenir "puis".
            if not avec_colon:
                for sep in [" et s", " et v", " et p", " et d", " puis ", ", puis", "; "]:
                    if sep in contenu.lower():
                        contenu = contenu[:contenu.lower().index(sep)]
                        break

            # Retirer une consigne finale explicite, meme apres un ':'.
            for phrase in (
                "ne fais rien d'autre",
                "ne faites rien d'autre",
                "rien d'autre",
            ):
                idx = contenu.lower().find(phrase)
                if idx != -1:
                    contenu = contenu[:idx].strip()
                    break

            # Enlever guillemets et prefixes
            contenu = contenu.strip('"').strip("'").strip()
            contenu = re.sub(
                r'^(?:exactement\s+)?(?:la\s+)?(?:chaine|chaîne)\s+',
                '', contenu, flags=re.IGNORECASE,
            )
            contenu = contenu.strip('"').strip("'").strip().rstrip(".,;")
            if _contenu_est_une_description(contenu):
                return chemin, None
            return chemin, contenu
    return None, None

def _extraire_chemin(objectif, verbe):
    """Detecte 'verbe le fichier X' -> X."""
    pat = rf"(?:{verbe})\s+le\s+fichier\s+([^\s]+)"
    m = re.search(pat, objectif, re.IGNORECASE)
    if m:
        return m.group(1).strip("'\",.;")
    return None


def _sous_espace_travail(chemin):
    """Vrai si le chemin relatif designe un fichier sous espace_travail/."""
    chemin_normalise = str(chemin or "").replace("\\", "/")
    while chemin_normalise.startswith("./"):
        chemin_normalise = chemin_normalise[2:]
    return chemin_normalise.startswith("espace_travail/")


def _erreur_outil(resultat):
    """Vrai si l'outil fichiers a retourne un message d'erreur texte."""
    return isinstance(resultat, str) and resultat.lstrip().startswith("Erreur")


def _execution_tests_echouee(resultat):
    """Vrai si pytest n'a pas prouve un succes reel."""
    if not isinstance(resultat, str):
        return True
    texte = resultat.lstrip()
    return texte.startswith(("Erreur", "ÉCHEC", "ECHEC"))


_TEST_PY_RE = re.compile(
    r"(?:execute|exécute|executer|exécuter|executez|exécutez|lance|lancer|"
    r"lancez|run)\s+(?:les\s+|le\s+)?tests?\s+"
    r"(?:du\s+fichier|de|du|dans|sur|pour)?\s*"
    r"([^\s,;:]+\.py)",
    re.IGNORECASE,
)


def _ecrire_et_relire(chemin, contenu, ecrire, lire):
    """Ecrit puis relit le fichier : retourne (ok, detail ou erreur reelle).

    Un succes n'est jamais deduit de l'appel seul : l'outil doit avoir
    reussi ET la relecture doit rendre exactement le contenu ecrit.
    """
    try:
        resultat = ecrire(chemin, contenu)
    except Exception as e:
        return False, f"ecriture impossible : {type(e).__name__}: {e}"
    if _erreur_outil(resultat):
        return False, resultat.strip()

    try:
        relu = lire(chemin)
    except Exception as e:
        return False, f"relecture impossible : {type(e).__name__}: {e}"
    if _erreur_outil(relu):
        return False, relu.strip()
    if relu != contenu:
        return False, f"relecture differente du contenu ecrit pour {chemin}"
    return True, str(resultat)[:300]


def _tenter(objectif, agent=None, outils_autorises=None,
           autorisation_destructive=False):
    """Essaie d'executer l'objectif sans LLM. Retourne dict ou None.

    `outils_autorises` est obligatoire pour toute execution : None ou []
    refuse tous les outils. `agent`, lorsqu'il est fourni, doit posseder
    l'outil dans ses permissions declarees.

    `autorisation_destructive` doit valoir True uniquement apres une
    confirmation explicite de l'utilisateur pour CETTE action. Par defaut,
    toute suppression est refusee : une question, une negation ou un mode
    automatise ne peuvent jamais supprimer.
    """
    if not objectif or not isinstance(objectif, str):
        return None
    obj = objectif.strip()

    # Ne pas intercepter les demandes de SCRIPT/PROGRAMME
    # (le LLM doit ecrire le code, puis le fallback l'execute)
    import re as _re_skip
    if _re_skip.search(r"\b(?:script|programme|code\s+python)\b", obj, _re_skip.IGNORECASE):
        return None

    # 1. Creer fichier X contenant Y
    # Un contenu qui decrit la tache n'est pas ecrit ici : il n'y a pas de
    # contenu reel a ecrire, la demande revient au LLM.
    chemin, contenu = _extraire_chemin_et_contenu(obj)
    if chemin and contenu is not None:
        refus = _refus_autorisation("ecrire_fichier", agent, outils_autorises)
        if refus:
            return refus
        if agent:
            from core.agent_permissions import verifier_ecriture_agent
            refus_extension = verifier_ecriture_agent(agent, chemin)
            if refus_extension:
                return {
                    "ok": False,
                    "outil": "ecrire_fichier",
                    "chemin": chemin,
                    "erreur": refus_extension,
                    "message": refus_extension,
                }
        try:
            from core.tools import (
                ecrire_fichier,
                lire_fichier,
                creer_parent_manquant_pour_ecriture,
            )
            # Un seul dossier parent manquant peut etre cree, uniquement sous
            # espace_travail/. Les protections C3 (hors projet, secrets,
            # dossiers sensibles) restent appliquees par cet outil.
            if _sous_espace_travail(chemin):
                try:
                    creer_parent_manquant_pour_ecriture(chemin)
                except Exception:
                    pass  # l'erreur reelle sera retournee par l'ecriture
            ok_ecriture, detail_ecriture = _ecrire_et_relire(
                chemin, contenu, ecrire_fichier, lire_fichier
            )
            if not ok_ecriture:
                return {
                    "ok": False,
                    "outil": "ecrire_fichier",
                    "chemin": chemin,
                    "contenu": contenu,
                    "erreur": detail_ecriture,
                    "message": detail_ecriture,
                }
            return {
                "ok": True,
                "outil": "ecrire_fichier",
                "chemin": chemin,
                "contenu": contenu,
                "resultat": detail_ecriture,
                "message": (
                    f"Fichier {chemin} ecrit et relu "
                    f"({len(contenu)} chars) via execution deterministe."
                ),
            }
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 1bis. Executer les tests d'un fichier precis (pytest reel)
    m = _TEST_PY_RE.search(obj)
    if m:
        chemin_tests = m.group(1).strip("'\",.;")
        refus = _refus_autorisation(
            "executer_tests_python", agent, outils_autorises
        )
        if refus:
            return refus
        try:
            from core.tools import executer_tests_python
            resultat = executer_tests_python(chemin_tests)
            if _execution_tests_echouee(resultat):
                return {
                    "ok": False,
                    "outil": "executer_tests_python",
                    "chemin": chemin_tests,
                    "erreur": str(resultat)[:1000],
                    "message": str(resultat)[:1000],
                }
            return {
                "ok": True,
                "outil": "executer_tests_python",
                "chemin": chemin_tests,
                "resultat": str(resultat)[:2000],
                "message": f"Tests de {chemin_tests} executes : {str(resultat)[:500]}",
            }
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 2. Lire fichier X
    chemin = _extraire_chemin(obj, "lis|lire|lit|affiche|montre")
    if chemin:
        refus = _refus_autorisation("lire_fichier", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.tools import lire_fichier
            resultat = lire_fichier(chemin)
            return {
                "ok": True,
                "outil": "lire_fichier",
                "chemin": chemin,
                "resultat": str(resultat)[:500],
                "message": f"Contenu de {chemin} : {str(resultat)[:8000]}" + (" [... suite tronquee]" if len(str(resultat)) > 8000 else ""),
            }
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 3. Supprimer fichier X
    chemin = _extraire_chemin(obj, "supprime|supprimer")
    if chemin:
        refus = _refus_destructif(
            "supprimer_fichier", obj, autorisation_destructive
        )
        if refus:
            return refus
        refus = _refus_autorisation("supprimer_fichier", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.tools import supprimer_fichier
            resultat = supprimer_fichier(chemin)
            return {
                "ok": True,
                "outil": "supprimer_fichier",
                "chemin": chemin,
                "resultat": str(resultat)[:300],
                "message": f"Fichier {chemin} supprime.",
            }
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 4. Creer un dossier
    m = re.search(r"(?:cree|creer|créé|créer)\s+(?:le\s+|un\s+)?dossier\s+([^\s]+)", obj, re.IGNORECASE)
    if m:
        chemin = m.group(1).strip("'\",.;")
        refus = _refus_autorisation("creer_dossier", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.tools import creer_dossier
            r = creer_dossier(chemin)
            return {"ok": True, "outil": "creer_dossier", "chemin": chemin,
                    "resultat": str(r),
                    "message": f"Dossier {chemin} cree. {str(r)[:200]}"}
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 5. Supprimer un dossier
    m = re.search(r"supprime(?:r)?\s+(?:le\s+|un\s+)?dossier\s+([^\s]+)", obj, re.IGNORECASE)
    if m:
        chemin = m.group(1).strip("'\",.;")
        refus = _refus_destructif(
            "supprimer_dossier", obj, autorisation_destructive
        )
        if refus:
            return refus
        refus = _refus_autorisation("supprimer_dossier", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.tools import supprimer_dossier
            r = supprimer_dossier(chemin)
            return {"ok": True, "outil": "supprimer_dossier", "chemin": chemin,
                    "message": f"Dossier {chemin} supprime. {str(r)[:200]}"}
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 6. Lister un dossier
    m = re.search(r"(?:liste|affiche|montre)\s+(?:les\s+)?(?:fichiers?|contenu)\s+(?:de\s+|du\s+|dans\s+)?([^\s]*)", obj, re.IGNORECASE)
    if m:
        dossier = (m.group(1) or ".").strip("'\",.;") or "."
        refus = _refus_autorisation("lister_fichiers", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.tools import lister_fichiers
            r = lister_fichiers(dossier)
            return {"ok": True, "outil": "lister_fichiers", "dossier": dossier,
                    "message": f"Contenu de {dossier} :\n{str(r)[:500]}"}
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 7. Creer un projet
    m = re.search(r"(?:cree|creer|créé|créer)\s+(?:le\s+|un\s+)?projet\s+(.+)", obj, re.IGNORECASE)
    if m:
        nom = m.group(1).strip("'\",.;")
        refus = _refus_autorisation("creer_projet", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.tools import creer_projet
            r = creer_projet(nom)
            return {"ok": True, "outil": "creer_projet", "nom": nom,
                    "message": f"Projet '{nom}' cree. {str(r)[:200]}"}
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 8. Lister projets
    if re.search(r"(?:liste|affiche|montre)\s+(?:les\s+|mes\s+)?projets", obj, re.IGNORECASE):
        refus = _refus_autorisation("lister_projets", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.tools import lister_projets
            r = lister_projets()
            return {"ok": True, "outil": "lister_projets",
                    "message": f"Projets :\n{str(r)[:800]}"}
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 9. Lister taches
    if re.search(r"(?:liste|affiche|montre)\s+(?:les\s+|mes\s+)?taches", obj, re.IGNORECASE):
        refus = _refus_autorisation("lister_taches", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.tools import lister_taches
            r = lister_taches()
            return {"ok": True, "outil": "lister_taches",
                    "message": f"Taches :\n{str(r)[:800]}"}
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 10. Terminer une tache
    m = re.search(r"(?:termine|terminer|finis|finir)\s+(?:la\s+)?tache\s+(.+)", obj, re.IGNORECASE)
    if m:
        nom = m.group(1).strip("'\",.;")
        refus = _refus_autorisation("terminer_tache", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.tools import terminer_tache
            r = terminer_tache(nom)
            return {"ok": True, "outil": "terminer_tache", "nom": nom,
                    "message": f"Tache '{nom}' terminee. {str(r)[:200]}"}
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 11. Torche
    if _re_skip.search(r"\b(?:allume|active|eteins|eteindre|desactive|toggle).*torche\b|\btorche\b", obj, _re_skip.IGNORECASE):
        refus = _refus_autorisation("lampe_torche", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.actions_telephone import lampe_torche
            _etat_torche = "off" if _re_skip.search(r"\b(?:eteins|eteindre|desactive|coupe|off)\b", obj, _re_skip.IGNORECASE) else "on"
            r = lampe_torche(_etat_torche)
            return {"ok": True, "outil": "lampe_torche", "message": f"Torche: {str(r)[:200]}"}
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 12. Batterie
    if _re_skip.search(r"\bbatterie\b|\bniveau.*batterie\b", obj, _re_skip.IGNORECASE):
        refus = _refus_autorisation("lire_batterie", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.actions_telephone import lire_batterie
            r = lire_batterie()
            return {"ok": True, "outil": "lire_batterie", "message": str(r)[:200]}
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 13. Volume
    m = _re_skip.search(r"\bvolume\b.*?(\d{1,3})|(\d{1,3}).*?\bvolume\b", obj, _re_skip.IGNORECASE)
    if m:
        niveau = int(m.group(1) or m.group(2))
        if 0 <= niveau <= 100:
            refus = _refus_autorisation("regler_volume", agent, outils_autorises)
            if refus:
                return refus
            try:
                from core.actions_telephone import regler_volume
                # Termux : volume 0-15, on convertit depuis 0-100
                _niveau_termux = max(0, min(15, round(niveau * 15 / 100)))
                r = regler_volume(_niveau_termux)
                return {"ok": True, "outil": "regler_volume", "message": f"Volume {niveau}% (niveau {_niveau_termux}/15): {str(r)[:200]}"}
            except Exception as e:
                return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    # 14. Wi-Fi
    if _re_skip.search(r"\bwifi\b|\bwi-fi\b|\breseau\b", obj, _re_skip.IGNORECASE):
        refus = _refus_autorisation("lire_wifi", agent, outils_autorises)
        if refus:
            return refus
        try:
            from core.actions_telephone import lire_wifi
            r = lire_wifi()
            return {"ok": True, "outil": "lire_wifi", "message": f"Wi-Fi: {str(r)[:200]}"}
        except Exception as e:
            return {"ok": False, "erreur": f"{type(e).__name__}: {e}"}

    return None


def tenter(objectif, agent=None, outils_autorises=None,
           autorisation_destructive=False):
    """Retourne un succes uniquement quand le chemin deterministe a une preuve."""
    resultat = _tenter(
        objectif, agent=agent, outils_autorises=outils_autorises,
        autorisation_destructive=autorisation_destructive,
    )
    if not isinstance(resultat, dict):
        return resultat
    sortie_action = str(resultat.get("resultat", resultat.get("message", ""))).lstrip()
    if (
        sortie_action.startswith(("Erreur", "Échec", "ECHEC", "ÉCHEC"))
        or ": Erreur" in sortie_action
        or "\nErreur" in sortie_action
    ):
        resultat.update(ok=False, statut_preuve="echec",
                        erreur=resultat.get("erreur") or sortie_action[:500])
        return resultat
    if resultat.get("ok") is not True:
        resultat.setdefault("statut_preuve", "inconnu" if resultat.get("refuse") else "echec")
        return resultat

    outil = resultat.get("outil")
    if outil == "ecrire_fichier" and resultat.get("resultat"):
        resultat["statut_preuve"] = "succes"
        resultat["preuve"] = "fichier relu et contenu identique"
    elif outil == "creer_dossier" and os.path.isdir(resultat.get("chemin", "")):
        resultat["statut_preuve"] = "succes"
        resultat["preuve"] = "dossier present apres creation"
    elif outil == "supprimer_fichier" and not os.path.exists(resultat.get("chemin", "")):
        resultat["statut_preuve"] = "succes"
        resultat["preuve"] = "fichier absent apres suppression"
    elif outil in {"lire_fichier", "lister_fichiers", "lister_projets", "lister_taches", "lire_batterie", "lire_wifi"}:
        sortie = resultat.get("resultat")
        if sortie is None and outil in {"lister_projets", "lister_taches", "lire_batterie", "lire_wifi"}:
            sortie = resultat.get("message", "").partition(":\n")[-1]
        if sortie is not None and not str(sortie).lstrip().startswith("Erreur"):
            resultat["statut_preuve"] = "succes"
            resultat["preuve"] = "sortie reelle de l'outil de lecture"
        else:
            resultat.update(ok=False, statut_preuve="inconnu",
                            erreur="Aucune sortie exploitable de l'outil de lecture.")
    elif outil == "executer_tests_python":
        sortie = str(resultat.get("resultat", ""))
        if sortie.startswith(("SUCCES :", "SUCCÈS :")) and "passed" in sortie:
            resultat["statut_preuve"] = "succes"
            resultat["preuve"] = "sortie pytest avec tests reussis"
        else:
            resultat.update(ok=False, statut_preuve="echec",
                            erreur="La sortie pytest ne prouve pas la reussite des tests.")
    else:
        resultat.update(ok=False, statut_preuve="inconnu",
                        erreur="Action executee, mais aucune preuve de resultat n'est disponible.")
    return resultat
