"""Decompose une mission en sous-taches.

Deux chemins, dans cet ordre :

1. LLM, si un fournisseur est disponible ;
2. repli deterministe local (aucun LLM) fonde sur ``core.reasoning``.

Dans les deux cas le plan est valide avant creation : agents connus,
objectifs non vides, dependances uniquement vers des sous-taches
precedentes (donc aucun cycle), doublons retires.

Aucune sous-tache de verification n'est ajoutee automatiquement : chaque
outil prouve deja son resultat (``verifie=True``) et une sous-tache
"verifier le resultat" sans verificateur reel produirait un faux succes
ou bloquerait la mission. Une vraie verification pourra etre ajoutee
quand un verificateur deterministe existera.
"""
import json
import os
import re
import unicodedata

import requests
from dotenv import load_dotenv

from core import reasoning
from core.mission_manager import MissionManager
from core.agent_permissions import PERMISSIONS_AGENTS

load_dotenv()

MAX_SOUS_TACHES = 8

PROMPT = """Tu es le planificateur de Jarvis. Decoupe la mission en 2 a 5 sous-taches.

Mission: {nom}
Objectif: {objectif}

{analyse}

Agents disponibles: {agents}

Regles :
- Chaque sous-tache a un seul objectif concret et verifiable.
- Respecte l'ordre logique et les dependances (index 0-based, uniquement des sous-taches precedentes).
- Ne cree pas de sous-tache de verification : chaque outil prouve deja son resultat (verifie=True) a l'execution.
- N'invente pas de besoin absent de l'objectif.

Reponds UNIQUEMENT en JSON valide, sans texte autour:
{{"sous_taches":[{{"agent":"01_developpeur","objectif":"...","dependances":[]}}]}}

dependances = liste d'index (0-based) des sous-taches precedentes dont celle-ci depend."""


def _appeler_llm(prompt):
    providers = [
        {"nom": "groq", "url": "https://api.groq.com/openai/v1/chat/completions", "model": "openai/gpt-oss-120b", "env": "GROQ_API_KEY", "type": "openai"},
        {"nom": "mistral", "url": "https://api.mistral.ai/v1/chat/completions", "model": "mistral-small-latest", "env": "MISTRAL_API_KEY", "type": "openai"},
        {"nom": "gemini", "url": "https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-lite-latest:generateContent", "model": "gemini-flash-lite-latest", "env": "GEMINI_API_KEY", "type": "gemini"},
    ]
    erreurs = []
    for p in providers:
        key = os.getenv(p["env"])
        if not key:
            continue
        try:
            if p["type"] == "gemini":
                r = requests.post(f"{p['url']}?key={key}",
                                  json={"contents": [{"parts": [{"text": prompt}]}]},
                                  timeout=(5, 30))
                r.raise_for_status()
                return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            else:
                r = requests.post(p["url"],
                                  headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                                  json={"model": p["model"], "messages": [{"role": "user", "content": prompt}]},
                                  timeout=(5, 30))
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:
            erreurs.append(f"{p['nom']}: {type(e).__name__}")
            continue
    raise RuntimeError("Planner: aucun provider. " + " | ".join(erreurs))


def _nettoyer_json(t):
    t = t.strip()
    if t.startswith("```"):
        t = t.strip("`").strip()
        if t.startswith("json"):
            t = t[4:].strip()
    return t


def _agent_valide(agent, objectif):
    if agent in PERMISSIONS_AGENTS:
        return agent
    return (
        reasoning.agent_recommande(objectif)
        or "00_directeur_ia"
    )


# Verifications generiques sans verificateur reel : elles ne doivent pas
# etre creees (faux succes en ligne, blocage hors ligne).
_VERIFICATION_GENERIQUE_RE = re.compile(
    r"verifier (?:le |la )?(?:resultat|qualite|mission)|"
    r"controle? (?:du |le )?resultat|signaler tout echec|"
    r"tests ou controle"
)


def _sans_accents(texte):
    texte = unicodedata.normalize("NFKD", str(texte or "").lower())
    return "".join(
        caractere for caractere in texte
        if not unicodedata.combining(caractere)
    )


# Agents qui ecrivent des fichiers : une sous-tache d'ecriture leur revient.
AGENT_ECRITURE_FICHIERS = "01_developpeur"

# Verbe d'ecriture suivi d'un objet a produire (fichier, test, module...).
_ECRITURE_FICHIER_RE = re.compile(
    r"\b(?:ecris|ecrit|ecrire|ecrivez|cree|creer|creez|ajoute|ajouter|ajoutez|"
    r"modifie|modifier|modifiez|genere|generer|generez|implemente|implementer)\b"
    r"[\s\S]{0,80}?"
    r"\b(?:fichiers?|tests?(?:_[A-Za-z0-9_.]*)?)\b"
)


def _rediriger_ecriture_fichier(agent, objectif):
    """Envoie une ecriture de fichier au developpeur, jamais au testeur.

    ``08_testeur_ia`` n'a pas ``ecrire_fichier`` : lui confier une ecriture
    ne peut produire qu'un echec ou un faux succes. Les permissions ne sont
    pas elargies, la sous-tache est seulement reattribuee.
    """
    if agent not in PERMISSIONS_AGENTS:
        return agent
    if "ecrire_fichier" in PERMISSIONS_AGENTS[agent]:
        return agent
    if not _ECRITURE_FICHIER_RE.search(_sans_accents(objectif)):
        return agent
    return AGENT_ECRITURE_FICHIERS


# Une sous-tache qui demande a la fois d'ecrire et d'executer des tests
# exige deux agents : le developpeur ecrit, le testeur execute.
_ECRITURE_TEST_RE = re.compile(
    r"\b(?:ecris|ecrire|ecrit|ecrivez|cree|creer|creez|ajoute|ajouter|"
    r"ajoutez|genere|generer|implemente|implementer|modifie|modifier)\b"
    r"\s+(?:un\s+|une\s+|le\s+|la\s+|les\s+|des\s+|ce\s+|cette\s+)?"
    r"(?:fichiers?|tests?(?:_[A-Za-z0-9_.]*)?)\b"
    r"|\becrire\s+et\s+executer\s+(?:des\s+|les\s+)?tests?\b"
)
_EXECUTION_TEST_RE = re.compile(
    r"\b(?:execute|executer|executez|lance|lancer|lancez|run|"
    r"verifie|verifier|verifiez|valide|valider)\b"
    r"\s+(?:les\s+|le\s+|des\s+|ces\s+)?tests?\b"
)
# Verbe d'execution seul, quand l'objectif ecrit deja des tests.
_EXECUTION_VERBE_RE = re.compile(
    r"\b(?:ex[ée]cute|ex[ée]cuter|ex[ée]cutez|lance|lancer|lancez|run)\b",
    re.IGNORECASE,
)
_CHEMIN_TEST_RE = re.compile(r"([^\s,;:'\"]+\.py)")

# Generation d'un rapport : elle doit suivre les resultats reels.
_GENERATION_RAPPORT_RE = re.compile(
    r"\b(?:genere|generer|generez|produis|produire|redige|rediger|"
    r"ecris|ecrire|ecrit|cree|creer|creez|fais|faire)\b"
    r"[\s\S]{0,60}?\brapport\b"
)


def _rapport_apres_preuve(rapport):
    """Rappelle qu'un rapport exige des resultats reels et verifies."""
    if "resultat" not in _sans_accents(rapport):
        rapport = (
            rapport.rstrip(" .,;")
            + " a partir des resultats reels et verifies des sous-taches "
            "precedentes (sortie pytest incluse) ; n'invente aucun resultat"
        )
    return rapport[:300]


def _separe_generation_rapport(objectif):
    """Isole la generation d'un rapport dans une sous-tache dediee.

    Un rapport melange a la creation du code serait ecrit sans preuve :
    il doit etre produit apres l'execution reelle des tests.
    """
    correspondance = _GENERATION_RAPPORT_RE.search(_sans_accents(objectif))
    if not correspondance:
        return [objectif]

    avant = objectif[:correspondance.start()]
    avant = re.sub(r"[\s,;.\-]*(?:et|puis|ensuite)?[\s,;.\-]*$", "", avant)
    if not avant.strip():
        return [objectif]

    rapport = objectif[correspondance.start():].strip(" ,;.")
    return [avant, _rapport_apres_preuve(rapport)]


def _separe_ecriture_execution_tests(agent, objectif):
    """Separe « ecrire et executer des tests » en deux sous-taches.

    Le testeur n'a pas ``ecrire_fichier`` et le developpeur n'a pas
    ``executer_tests_python`` : une seule sous-tache ne peut pas faire les
    deux sans echouer ou sans demander a l'utilisateur d'agir a sa place.
    """
    texte = _sans_accents(objectif)
    ecrit_tests = _ECRITURE_TEST_RE.search(texte)
    execute_tests = _EXECUTION_TEST_RE.search(texte)
    # « ajoute un test, l'execute » : l'execution suit l'ecriture du test.
    execute_sans_mot_tests = bool(
        ecrit_tests and _EXECUTION_VERBE_RE.search(texte)
    )
    if not (ecrit_tests and (execute_tests or execute_sans_mot_tests)):
        return [(agent, objectif)]

    # Le developpeur n'execute pas : l'execution sort de son objectif.
    avant = objectif
    if execute_sans_mot_tests and not execute_tests:
        execution_originale = _EXECUTION_VERBE_RE.search(objectif)
        if execution_originale:
            avant = objectif[:execution_originale.start()]
            avant = re.sub(
                r"[\s,;.\-]*(?:et|puis|ensuite)?[\s,;.\-]*$",
                "",
                avant,
            )
        if not avant.strip():
            avant = objectif

    # Seul un fichier de test est execute : le programme lui-meme n'est pas
    # un test. Le dernier chemin ``test_*.py`` est prefere.
    chemins = [
        chemin.strip("'\".,;:")
        for chemin in _CHEMIN_TEST_RE.findall(objectif)
    ]
    fichiers_test = [
        chemin for chemin in chemins
        if chemin.replace("\\", "/").rsplit("/", 1)[-1].startswith("test_")
    ]
    if fichiers_test:
        execution = "Executer les tests " + fichiers_test[-1]
    else:
        execution = (
            "Executer les tests ecrits dans la sous-tache precedente "
            "et rapporter la sortie reelle de pytest"
        )

    return [
        (AGENT_ECRITURE_FICHIERS, avant[:300]),
        ("08_testeur_ia", execution[:300]),
    ]


def _decouper_objectif(agent, objectif):
    """Sequence d'etapes (agent, objectif) pour un objectif composite.

    1. la generation d'un rapport devient une etape a part, apres les
       resultats reels ;
    2. l'ecriture et l'execution des tests sont separees entre le
       developpeur et le testeur.
    """
    etapes = []
    for partie in _separe_generation_rapport(objectif):
        agent_partie = (
            agent if partie == objectif else AGENT_ECRITURE_FICHIERS
        )
        etapes.extend(
            _separe_ecriture_execution_tests(agent_partie, partie)
        )
    return etapes


def _est_verification_generique(agent, objectif):
    return (
        agent == "08_testeur_ia"
        and _VERIFICATION_GENERIQUE_RE.search(_sans_accents(objectif)) is not None
    )


def _normaliser_plan(plan, objectif_mission=""):
    """Valide un plan brut et retourne des sous-taches coherentes.

    - agents inconnus remplaces par une recommandation locale ;
    - objectifs vides retires ;
    - doublons retires (les dependances pointent vers la 1re occurrence) ;
    - dependances uniquement vers des sous-taches precedentes (aucun cycle) ;
    - sous-taches de verification generiques retirees (aucun verificateur
      reel disponible).
    """
    if not isinstance(plan, list):
        return []

    bruts = []
    orig_to_positions = {}
    for index, sous_tache in enumerate(plan):
        if not isinstance(sous_tache, dict):
            continue
        objectif = str(sous_tache.get("objectif", "")).strip()
        if not objectif:
            continue
        agent = _agent_valide(sous_tache.get("agent"), objectif)
        dependances = sous_tache.get("dependances", []) or []
        if not isinstance(dependances, list):
            dependances = []

        deps_positions = []
        for dependance in dependances:
            if not isinstance(dependance, int):
                continue
            for position in orig_to_positions.get(dependance, []):
                if position not in deps_positions:
                    deps_positions.append(position)

        positions = []
        for agent_cible, objectif_cible in _decouper_objectif(agent, objectif):
            agent_cible = _rediriger_ecriture_fichier(
                agent_cible, objectif_cible
            )
            if _est_verification_generique(agent_cible, objectif_cible):
                continue
            positions.append(len(bruts))
            bruts.append({
                "agent": agent_cible,
                "objectif": objectif_cible[:300],
                "deps_positions": list(deps_positions),
            })

        orig_to_positions[index] = positions

        # Chaque etape d'un objectif composite depend de la precedente :
        # les tests s'executent apres leur ecriture, le rapport apres
        # l'execution reelle des tests.
        for position, position_suivante in zip(positions, positions[1:]):
            bruts[position_suivante]["deps_positions"].append(position)

    if not bruts:
        return []

    position_vue = {}
    pos_vers_valide = {}
    valides = []
    for position, item in enumerate(bruts):
        cle = (item["agent"], item["objectif"].casefold())
        if cle in position_vue:
            pos_vers_valide[position] = position_vue[cle]
            continue
        position_vue[cle] = len(valides)
        pos_vers_valide[position] = len(valides)
        valides.append({
            "agent": item["agent"],
            "objectif": item["objectif"],
            "dependances": [],
            "position": position,
        })

    for item in valides:
        dependances = []
        for dep_position in bruts[item["position"]]["deps_positions"]:
            cible = pos_vers_valide.get(dep_position)
            if cible is None or cible >= pos_vers_valide[item["position"]]:
                continue
            if cible not in dependances:
                dependances.append(cible)
        item["dependances"] = dependances

    valides = valides[:MAX_SOUS_TACHES]
    for item in valides:
        item.pop("position", None)

    return valides[:MAX_SOUS_TACHES]


def _plan_local(mission, analyse):
    """Plan deterministe de secours, sans LLM."""
    objectifs = analyse.get("objectifs") or []
    if not objectifs:
        objectifs = [
            mission.get("objectif")
            or mission.get("nom")
            or "realiser la mission"
        ]

    valides = []
    for index, objectif in enumerate(objectifs[:4]):
        objectif_tronque = objectif[:300]
        valides.append({
            "agent": _rediriger_ecriture_fichier(
                _agent_valide(None, objectif_tronque), objectif_tronque
            ),
            "objectif": objectif_tronque,
            "dependances": [index - 1] if index > 0 else [],
        })

    return valides[:MAX_SOUS_TACHES]


def _outils_probables(agent, objectif):
    """Selectionne uniquement des outils catalogue autorises pour l'agent."""
    from core.agent_permissions import PERMISSIONS_AGENTS
    texte = _sans_accents(objectif)
    associations = (
        (("executer_tests_python",), r"\b(?:tests?|pytest)\b"),
        (("executer_tests_node",), r"\b(?:npm test|tests? node)\b"),
        (("analyser_projet",), r"\b(?:analyser|audit|cartographier)\b.*\b(?:projet|depot|repo)\b"),
        (("rechercher_web",), r"\b(?:rechercher|chercher|compar(?:e|er))\b.*\b(?:web|internet|sources?)\b"),
        (("lire_fichier",), r"\b(?:lire|lis|ouvrir|examiner|consulter)\b.*\b(?:fichier|\.py|\.json|\.md)\b"),
        (("ecrire_fichier",), r"\b(?:ecrire|ecris|creer|modifier|ajouter|generer)\b.*\b(?:fichier|module|rapport|test)\b"),
    )
    autorises = set(PERMISSIONS_AGENTS.get(agent, []))
    outils = []
    for candidats, motif in associations:
        if re.search(motif, texte):
            outils.extend(outil for outil in candidats if outil in autorises)
    return list(dict.fromkeys(outils))


def planifier(mission_id):
    mm = MissionManager()
    mission = mm.obtenir_mission(mission_id)
    if not mission:
        return {"erreur": "mission introuvable"}
    if mission.get("sous_taches"):
        return {"erreur": "deja planifiee", "nb": len(mission["sous_taches"])}

    objectif_mission = mission.get("objectif") or mission.get("nom") or ""
    analyse = reasoning.analyser(objectif_mission)

    agents = list(PERMISSIONS_AGENTS.keys())
    prompt = PROMPT.format(
        nom=mission["nom"],
        objectif=mission.get("objectif", ""),
        analyse=reasoning.formater_pour_prompt(analyse),
        agents=", ".join(agents),
    )

    source = "local"
    erreur_llm = None
    plan_valide = []

    raw = None
    try:
        raw = _appeler_llm(prompt)
    except Exception as e:
        erreur_llm = f"LLM: {type(e).__name__}: {str(e)[:150]}"

    if raw is not None:
        # 1. Erreur du fournisseur / de la reponse : repli local autorise.
        try:
            data = json.loads(_nettoyer_json(raw))
            if not isinstance(data, dict):
                raise ValueError("objet JSON attendu")
            plan_brut = data.get("sous_taches", [])
            if not isinstance(plan_brut, list):
                raise ValueError("sous_taches doit etre une liste")
        except Exception as e:
            erreur_llm = f"LLM: reponse inexploitable ({type(e).__name__})"
            print(
                "[Planner] Reponse LLM inexploitable : "
                f"{type(e).__name__}: {e}"
            )
        else:
            # 2. Erreur interne de normalisation : distincte d'une erreur
            # LLM, elle ne doit jamais etre masquee par un repli local.
            try:
                plan_valide = _normaliser_plan(plan_brut, objectif_mission)
            except Exception as e:
                print(
                    "[Planner] Erreur interne de normalisation : "
                    f"{type(e).__name__}: {e}"
                )
                return {
                    "ok": False,
                    "erreur": (
                        "normalisation interne: "
                        f"{type(e).__name__}: {str(e)[:150]}"
                    ),
                }
            if plan_valide:
                source = "llm"
            elif not erreur_llm:
                erreur_llm = "plan LLM vide ou invalide"

    if not plan_valide:
        plan_valide = _plan_local(mission, analyse)
        source = "local"
        if erreur_llm:
            print(f"[Planner] Repli local : {erreur_llm}")

    if not plan_valide:
        return {"erreur": erreur_llm or "plan vide"}

    ids = []
    echecs = []
    for sous_tache in plan_valide:
        dependances = [
            ids[dependance]
            for dependance in sous_tache.get("dependances", [])
            if isinstance(dependance, int)
            and 0 <= dependance < len(ids)
            and ids[dependance]
        ]
        try:
            creee = mm.ajouter_sous_tache(
                mission_id,
                sous_tache["agent"],
                sous_tache["objectif"],
                dependances,
                description=sous_tache["objectif"],
                outils=_outils_probables(sous_tache["agent"], sous_tache["objectif"]),
                priorite=mission.get("priorite", "normale"),
                criteres_reussite=[
                    "Le résultat est conservé et les preuves réelles des outils sont contrôlées.",
                    "Aucun succès n'est déclaré sans vérification disponible.",
                ],
            )
            ids.append(creee["id"])
        except Exception as e:
            ids.append(None)
            echecs.append(
                f"{sous_tache.get('agent')}: {type(e).__name__}: {str(e)[:120]}"
            )
            print(f"[Planner] Creation de sous-tache echouee : {echecs[-1]}")
            break

    crees = [identifiant for identifiant in ids if identifiant]
    if crees:
        creees = mm.obtenir_sous_taches(mission_id)
        mm.enregistrer_plan(mission_id, [
            {cle: t.get(cle) for cle in (
                "id", "objectif", "description", "dependances", "outils",
                "priorite", "criteres_reussite", "statut",
            )} for t in creees
        ], source=source)
    if echecs:
        return {
            "ok": False,
            "nb": len(crees),
            "ids": ids,
            "source": source,
            "partiel": bool(crees),
            "erreur": "creation de sous-tache echouee",
            "echecs": echecs,
        }

    return {
        "ok": True,
        "nb": len(crees),
        "ids": ids,
        "source": source,
        **({"avertissement": erreur_llm} if erreur_llm and source == "local" else {}),
    }


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m core.mission_planner <mission_id>")
        sys.exit(1)
    print(json.dumps(planifier(sys.argv[1]), indent=2, ensure_ascii=False))
