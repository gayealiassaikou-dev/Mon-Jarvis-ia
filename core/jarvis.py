import hashlib
import json
import os
import re
import time
import unicodedata

from core import reasoning
from core.agent_manager import AgentManager
from core.command_manager import CommandManager
from core.local_brain import LocalBrain
from core.memory_manager import MemoryManager
from core.skill_manager import SkillManager
from core.brain_manager import BrainManager
from core.logger import Logger
from core.system_checker import SystemChecker
from core.task_manager import TaskManager
from core.project_manager import ProjectManager
from core.data_manager import DataManager
from core.event_manager import EventManager
from core.context_manager import ContextManager
from core.knowledge_manager import KnowledgeManager
from core.decision_engine import DecisionEngine
from core.mission_manager import MissionManager
from core.coordination_manager import CoordinationManager
from core.validation_manager import ValidationManager
from core.voice_manager import VoiceManager
from core.ai_engine import AIEngine
from core.voice_loop import VoiceLoopMixin
from core.startup import StartupMixin
from core.tool_guard import (
    OUTILS_EXECUTION_ARBITRAIRE,
    filtrer_outils_pour_agent,
)
from core.contexte_ia import charger_contexte
from core.paths import PROJECT_ROOT
from core.reprise import sauvegarder_point
from core.tools import _obtenir_nom_projet_actif, lire_etat_projets_taches


# Seuls un "oui" ou un "je confirme" explicites autorisent une action
# sensible. Les reponses ambiguës (ok, go, valide...) ne suffisent jamais.
_CONFIRMATIONS = {"oui", "je confirme", "oui je confirme"}
_CONFIRMATIONS_AMBIGUES = {
    "ok", "okay", "go", "valide", "d accord", "vas y", "confirme",
    "j autorise", "autorise", "c est bon", "oui oui", "dac", "entendu",
}

# Une confirmation ancienne n'est plus valable : la fenetre est courte.
_DUREE_ATTENTE = 300.0

# Outils qu'une demande d'information ne doit jamais recevoir.
OUTILS_DESTRUCTIFS = frozenset({
    "supprimer_fichier", "supprimer_dossier", "supprimer_tache",
    "supprimer_projet",
})


def _empreinte_action(commande):
    """Empreinte stable : lie la confirmation a UNE action precise."""
    return hashlib.sha256(
        _normaliser_reponse(commande).encode("utf-8")
    ).hexdigest()
_REFUS = {
    "non", "non merci", "annule", "annuler", "stop", "arrete",
    "laisse tomber", "pas maintenant", "surtout pas",
}


def _normaliser_reponse(texte):
    texte = unicodedata.normalize("NFKD", str(texte or "").lower())
    texte = "".join(
        caractere for caractere in texte
        if not unicodedata.combining(caractere)
    )
    return re.sub(r"[^a-z0-9 ]+", " ", texte).strip()


def _est_confirmation(texte):
    return _normaliser_reponse(texte) in _CONFIRMATIONS


def _est_refus(texte):
    return _normaliser_reponse(texte) in _REFUS




def _extraire_texte_pulaar(donnees):
    """Extrait un texte lisible d'une reponse Daande Lenol.
    Retourne None si impossible (le caller fera un fallback)."""
    if not isinstance(donnees, dict):
        return None
    t = donnees.get("translation")
    if isinstance(t, str) and t.strip():
        return t.strip()
    pd = donnees.get("primaryDefinition")
    if isinstance(pd, dict):
        txt = pd.get("sensOuTraduction") or pd.get("definition")
        if isinstance(txt, str) and txt.strip():
            return txt.strip()
    results = donnees.get("results")
    if isinstance(results, list) and results:
        r0 = results[0]
        if isinstance(r0, dict):
            txt = r0.get("contenuPertinent") or r0.get("motOuExpression")
            if isinstance(txt, str) and txt.strip():
                return txt.strip()
    ct = donnees.get("correctedText")
    if isinstance(ct, str) and ct.strip():
        return ct.strip()
    hints = donnees.get("matchedHints")
    if isinstance(hints, list) and hints and isinstance(hints[0], dict):
        phon = hints[0].get("phonetique")
        if isinstance(phon, str) and phon.strip():
            return phon.strip()
    return None


def _contient_pulaar(txt):
    """Detecte Pulaar Fouta-Toro (caracteres, mots courants, variantes mal orthographiees)."""
    if not isinstance(txt, str) or not txt.strip():
        return False
    # 1) Caracteres implosifs Fouta-Toro
    if any(c in txt for c in "\u0253\u0257\u01b4\u014b\u0272\u00f1\u0181\u018a\u01b3\u014a\u019d\u00d1"):
        return True
    # 2) Mots Pulaar courants (liste etendue, tolerante aux fautes)
    bas = " " + txt.lower() + " "
    mots = [
        "pulaar", "pular", "pulaaku", "pulagu", "peul", "fulbe",
        "jaboo", "jabomi", "jaraama", "jaaraama", "alhamdulillah", "alhamdulillaahi",
        "mi\u0257o", "mi\u0257on", "hol", "mbele", "ko woni", "ko w\u0257i",
        "waawi", "waa\u00f0i", "nganndu", "yi\u0257i", "yi\u00f0i", "porojeeru",
        "gollude", "wa\u0257en", "wa\u00f0en", "yoon", "jox", "joxe",
        "ada", "ana", "nana", "nani", "nan", "hakkille", "fof",
        "jam tan", "jam hiiri", "jam waali", "e jam", "jam tun",
        "daande", "dannde", "dande", "lenol", "lénol", "daandé",
        "sama", "maa", "men", "en", "ko", "e", "la", "won",
        "bu dëgg", "bu deg", "deg", "dëgg", "waaw", "waa",
        "sahaa", "sahaba", "ja\u014bgude", "janngude", "jangude",
    ]
    for m in mots:
        if (" " + m + " ") in bas or bas.startswith(" " + m + " ") or bas.endswith(" " + m + " "):
            return True
    # 3) Fallback ratio : si >=2 mots parmi une petite liste tres courante
    tres_courants = ["jam", "ko", "mi", "en", "e", "la", "maa", "men"]
    cnt = sum(1 for w in bas.split() if w in tres_courants)
    if cnt >= 2 and len(bas.split()) <= 8:
        return True
    return False


class Jarvis(StartupMixin, VoiceLoopMixin):
    def __init__(self):
        self.config = self.charger_config()
        self.memory_manager = MemoryManager()
        self.agent_manager = AgentManager()
        self.command_manager = CommandManager()
        self.brain_manager = BrainManager()
        self.local_brain = LocalBrain(self.brain_manager)
        self.skill_manager = SkillManager()
        self.logger = Logger()
        self.system_checker = SystemChecker()
        self.task_manager = TaskManager()
        self.project_manager = ProjectManager()
        self.data_manager = DataManager()
        self.event_manager = EventManager()
        self.context_manager = ContextManager()
        self.knowledge_manager = KnowledgeManager()

        self.ai_engine = AIEngine(memory_manager=self.memory_manager, logger=self.logger)
        _ctx = charger_contexte()
        _i = _ctx.find("FAITS VERIFIES SUR SAM SARR")
        _j = _ctx.find("PROFIL_PROGRAMMATION_SAMBA_SARR")
        if 0 <= _i < _j:
            self.contexte = _ctx[:_i] + _ctx[_j:]
            self.contexte_faits = _ctx[_i:_j].strip()
        else:
            self.contexte = _ctx
            self.contexte_faits = ""
        self.decision_engine = DecisionEngine(
            self.brain_manager,
            self.agent_manager,
            self.ai_engine
        )
        self.mission_manager = MissionManager()
        self.coordination_manager = CoordinationManager(self.mission_manager, self.logger)
        self.validation_manager = ValidationManager(self.logger)
        self.ai_engine.validation_manager = self.validation_manager
        self.voice_manager = VoiceManager()

        self.nom = self.config["nom"]
        self.version = self.config["version"]

        # Etat d'autorisation propre a cette instance : jamais global.
        self._action_en_attente = None
        self._action_en_attente_levee = 0.0
        self._action_en_attente_empreinte = ""

    def charger_config(self):
        chemin = PROJECT_ROOT / "config" / "settings.json"

        with open(chemin, "r", encoding="utf-8") as fichier:
            return json.load(fichier)

    @staticmethod
    def _demande_complexe_a_planifier(decision):
        """Vrai pour une demande multi-objectifs jugee complexe."""
        if not isinstance(decision, dict):
            return False
        objectifs = (decision.get("raisonnement") or {}).get("objectifs") or []
        return (
            decision.get("complexite") == "complexe"
            and len(objectifs) >= 2
        )

    @staticmethod
    def _demande_reellement_complexe(commande, decision, analyse_securite):
        """Le LLM ne peut pas transformer une question en mission.

        La création d'une mission automatique exige une demande explicitement
        actionnable et plusieurs objectifs détectés indépendamment du LLM.
        """
        if not Jarvis._demande_complexe_a_planifier(decision):
            return False
        if not isinstance(analyse_securite, dict):
            return False
        if analyse_securite.get("type") != "action":
            return False
        objectifs = analyse_securite.get("objectifs") or []
        return len(objectifs) >= 2

    @staticmethod
    def _demande_execution_explicite(commande):
        """Repere un ordre d'execution/reexecution formule par l'utilisateur."""
        normalisee = _normaliser_reponse(commande)
        if re.search(
            r"\bne\s+(?:l\s+)?(?:execute|executer|reexecute|reexecuter)\b"
            r"(?:\s+\w+){0,3}\s+pas\b",
            normalisee,
        ):
            return False
        return bool(re.search(
            r"\b(?:execute|executer|reexecute|reexecuter|lance|lancer|relance|relancer|"
            r"fais tourner|fais(?:-le| le) tourner|faire tourner|demarre|demarrer|joue|jouer)\b",
            normalisee,
        ))

    @staticmethod
    def _ajouter_erreur_execution_python(reponse, resultats):
        """Ajoute le resultat reel d'un script Python en echec a la reponse."""
        for entree in reversed(resultats or []):
            if (
                isinstance(entree, dict)
                and entree.get("outil") == "executer_programme_python"
                and entree.get("execute") is True
                and isinstance(entree.get("resultat"), str)
                and entree["resultat"].startswith(("ECHEC :", "Erreur :"))
            ):
                return (
                    str(reponse)
                    + "\n\nRésultat réel de l'exécution Python :\n"
                    + entree["resultat"][:3000]
                )
        return reponse

    def _planifier_si_demande_complexe(self, commande, decision):
        """Cree et planifie une mission pour une demande multi-objectifs.

        Une demande explicite d'execution lance uniquement la mission qui
        vient d'etre creee, via ``subtask_executor`` et ses validations.
        Sinon la mission reste en attente. Un echec du planificateur est signale, jamais leve ;
        si l'IA est indisponible, le planificateur bascule sur
        ``mission_planner._plan_local``.
        """
        try:
            from core.mission_manager import MissionManager as _MM
            from core.mission_brain import comprendre as _comprendre
            _mm = _MM()
            comprehension = _comprendre(commande)
            if comprehension.get("informations_manquantes"):
                return (
                    "Pour préparer cette mission sans supposer ta cible, "
                    "précise : " + ", ".join(comprehension["informations_manquantes"]) + "."
                )
            cible = " ".join(str(commande).casefold().split())
            for existante in _mm.lister_missions():
                objectif_existante = " ".join(
                    str(existante.get("objectif") or "").casefold().split()
                )
                if (objectif_existante and objectif_existante == cible
                        and existante.get("statut") in {"nouvelle", "en_cours", "bloquee"}):
                    if (existante.get("statut") == "bloquee"
                            and self._demande_execution_explicite(commande)):
                        from core.mission_manager import MissionManager as _MM
                        for tache in existante.get("sous_taches") or []:
                            if tache.get("statut") == "bloquee":
                                _MM().reinitialiser_sous_tache_bloquee(
                                    existante["id"], tache["id"]
                                )
                        _MM().mettre_a_jour_statut(existante["id"], "en_cours")
                        from core.subtask_executor import executer_mission as _executer
                        resultat = _executer(existante["id"])
                        if resultat.get("ok"):
                            return (f"Mission {existante['id']} reprise et executee "
                                    f"({resultat.get('etapes', 0)} etape(s)).")
                        return (f"Mission {existante['id']} reprise avec echec "
                                f"(statut : {resultat.get('statut')}).")
                    return (
                        f"Cette demande correspond déjà à la mission "
                        f"{existante['id']} (statut : {existante.get('statut')}). "
                        "Aucune nouvelle mission n'a été créée."
                    )
            _mission = _mm.creer_mission(
                nom=(decision.get("analyse") or {}).get("resume") or commande,
                objectif=commande,
                priorite="normale",
                comprehension=comprehension,
            )
            from core.mission_planner import planifier as _planifier
            _plan = _planifier(_mission["id"])
            if _plan.get("ok"):
                if self._demande_execution_explicite(commande):
                    from core.subtask_executor import executer_mission as _executer
                    resultat = _executer(_mission["id"])
                    if resultat.get("ok"):
                        return (
                            f"Mission {_mission['id']} creee, planifiee et "
                            f"executee ({resultat.get('etapes', _plan['nb'])} "
                            "etape(s), statut termine)."
                        )
                    mission_apres = _mm.obtenir_mission(_mission["id"]) or {}
                    taches = mission_apres.get("sous_taches") or []
                    tache_echouee = next(
                        (t for t in taches if t.get("id") == resultat.get("echec_sur")),
                        {},
                    )
                    detail = (
                        resultat.get("erreur")
                        or tache_echouee.get("resultat")
                        or resultat.get("echec_sur")
                        or resultat.get("statut")
                    )
                    return (
                        f"Mission {_mission['id']} executee avec echec "
                        f"(statut : {resultat.get('statut')}) : {detail}."
                    )
                return (
                    f"Mission {_mission['id']} creee et planifiee en "
                    f"{_plan['nb']} sous-taches "
                    f"(statut : en attente, source : {_plan.get('source', 'inconnue')}). "
                    "Aucune execution automatique : lance "
                    "`python -m core.mission_runner --max 1`."
                )
            _mm.mettre_a_jour_statut(_mission["id"], "bloquee")
            return (
                f"Mission {_mission['id']} creee mais "
                f"planification echouee : {_plan.get('erreur')}"
            )
        except Exception as erreur:
            return f"Erreur planification : {type(erreur).__name__}: {erreur}"

    def traiter_commande(self, commande, retourner_reponse=False,
                         activity_tracker=None, demande_id=None,
                         agent_force=None, on_chunk=None,
                         _confirmation=False, historique_conversation=None,
                         contexte_additionnel=""):
        def suivre(message, statut="information"):
            if activity_tracker is not None and demande_id is not None:
                try:
                    activity_tracker.ajouter_etape(demande_id, message, statut)
                except Exception:
                    pass  # Le suivi ne doit jamais bloquer le traitement.

        # Nouvelle commande utilisateur = nouvelle fenêtre de correction automatique.
        self.validation_manager.corrections_utilisees = 0
        _execution_sous_tache = bool(getattr(self, "_execution_sous_tache", False))
        self.logger.enregistrer(f"Commande reçue : {commande}")
        suivre("Analyse de la demande", "en_cours")
        _pulaar_auto = _contient_pulaar(str(commande))

        # Autorisation prealable : une action sensible mise en attente ne
        # s'execute qu'apres un "oui" ou un "je confirme" explicite. La
        # creation d'une mission n'est PAS une autorisation, et une
        # confirmation ne vaut que pour l'action exacte mémorisée.
        attente = getattr(self, "_action_en_attente", None)
        if attente:
            levee = float(getattr(self, "_action_en_attente_levee", 0.0) or 0.0)
            if levee and (time.time() - levee) > _DUREE_ATTENTE:
                self._action_en_attente = None
                self._action_en_attente_levee = 0.0
                self._action_en_attente_empreinte = ""
                self.logger.enregistrer(
                    "[AUTORISATION] Action en attente expiree : "
                    "aucune execution, nouvelle demande requise."
                )
                attente = None

        if attente:
            if _est_confirmation(commande):
                empreinte = getattr(
                    self, "_action_en_attente_empreinte", ""
                )
                if empreinte and empreinte == _empreinte_action(attente):
                    self._action_en_attente = None
                    self._action_en_attente_levee = 0.0
                    self._action_en_attente_empreinte = ""
                    self.logger.enregistrer(
                        "[AUTORISATION] Action sensible confirmee."
                    )
                    return self.traiter_commande(
                        attente,
                        retourner_reponse=retourner_reponse,
                        activity_tracker=activity_tracker,
                        demande_id=demande_id,
                        on_chunk=on_chunk,
                        _confirmation=True,
                        historique_conversation=historique_conversation,
                        contexte_additionnel=contexte_additionnel,
                    )
                # Empreinte incoherente : ne jamais rejouer une autre action.
                message = (
                    "Confirmation invalide : elle ne correspond pas a "
                    "l'action en attente. Aucune execution n'a eu lieu."
                )
                self._action_en_attente = None
                self._action_en_attente_levee = 0.0
                self._action_en_attente_empreinte = ""
                print(message)
                self.logger.enregistrer(
                    "[AUTORISATION] Confirmation incoherente refusee."
                )
                if retourner_reponse:
                    return message
                return
            if _est_refus(commande):
                self._action_en_attente = None
                self._action_en_attente_levee = 0.0
                self._action_en_attente_empreinte = ""
                message = (
                    "Action sensible annulee. Aucune execution n'a eu lieu."
                )
                print(message)
                self.logger.enregistrer(
                    "[AUTORISATION] Action sensible annulee."
                )
                self.memory_manager.ajouter_echange(commande, message)
                if retourner_reponse:
                    return message
                return
            if _normaliser_reponse(commande) in _CONFIRMATIONS_AMBIGUES:
                # "ok", "go" ou "valide" ne confirment jamais une action
                # sensible ; l'attente reste ouverte pour un vrai "oui".
                message = (
                    "Reponse ambigue : l'action sensible reste en attente. "
                    "Reponds 'oui' ou 'je confirme' pour autoriser, "
                    "ou 'non' pour annuler."
                )
                print(message)
                self.logger.enregistrer(
                    "[AUTORISATION] Confirmation ambigue refusee."
                )
                if retourner_reponse:
                    return message
                return
            # Message sans rapport : la demande en attente est abandonnee.
            self._action_en_attente = None
            self._action_en_attente_levee = 0.0
            self._action_en_attente_empreinte = ""

        # Securite avant TOUTE execution, y compris le chemin deterministe
        # (qui sait deja supprimer un fichier) et le mode automatique
        # (missions et sous-taches, sans interaction possible).
        analyse_securite = {}
        historique_recent = list(historique_conversation or [])
        try:
            if not agent_force and historique_conversation is None:
                historique_recent = self.memory_manager.obtenir_historique_recent(8)
            analyse_securite = reasoning.analyser(
                commande, historique_recent
            )
        except Exception as erreur:
            # Echec du raisonnement : ne jamais laisser passer une
            # commande sans controle. On demande l'autorisation.
            print(
                "[Raisonnement] Analyse de securite indisponible : "
                f"{type(erreur).__name__}: {erreur}"
            )
            analyse_securite = {
                "type": "action",
                "validation_requise": True,
                "destructif": True,
                "risques": "inconnu",
                "objectif_principal": commande,
            }

        destructif = bool(analyse_securite.get("destructif"))
        # "ne vide pas le dossier", "sans supprimer de fichier" : une
        # negation ne rend pas la demande inoffensive, elle interdit
        # l'action. Le champ est donc branche sur les protections.
        negation_destructive = bool(
            analyse_securite.get("negation_destructive")
        )
        sensible = bool(analyse_securite.get("validation_requise")) or destructif
        type_securite = analyse_securite.get("type")
        demande_informative = type_securite in (
            "question", "information", "conversation"
        )
        # Toute demande qui n'est pas un ordre positif de destruction reste
        # en lecture seule pour les outils sensibles : ni suppression, ni
        # execution de code arbitraire.
        protection_sans_execution = (
            destructif or negation_destructive or demande_informative
        )

        # Chemin autonome explicite et hors ligne : la chaine supervisee
        # (analyse, plan, correction, test, verification, rapport) est
        # branchee ici, sans IA et sans reseau. Elle garde son propre refus
        # par defaut des operations sensibles : jamais d'execution, jamais
        # de mise en attente rejouable.
        if not agent_force:
            try:
                from core import autonomie_jarvis as _autonomie_jarvis
            except Exception as erreur:
                _autonomie_jarvis = None
                print(
                    "[Autonome] indisponible : "
                    f"{type(erreur).__name__}: {erreur}"
                )
            if (
                _autonomie_jarvis is not None
                and _autonomie_jarvis.est_commande_autonome(commande)
            ):
                try:
                    message = _autonomie_jarvis.executer_commande(commande)
                except Exception as erreur:
                    message = (
                        "Mission autonome interrompue par une erreur interne : "
                        f"{type(erreur).__name__}: {erreur}. "
                        "Aucun resultat n'est presente comme termine."
                    )
                self.logger.enregistrer("[AUTONOME] " + message[:200])
                self.memory_manager.ajouter_echange(commande, message)
                print(message)
                if retourner_reponse:
                    return message
                return

        if agent_force:
            # Aucune confirmation interactive n'existe ici : une action
            # sensible est mise en attente, jamais executee, meme si un
            # appelant simule une confirmation.
            if sensible:
                message = (
                    "[Autorisation requise] Action sensible : "
                    f"{analyse_securite.get('objectif_principal') or commande}. "
                    "Aucune confirmation interactive n'est possible en mode "
                    "automatise : action non executee, mise en attente "
                    "d'une autorisation humaine."
                )
                print(message)
                self.logger.enregistrer(
                    "[AUTORISATION] Mode automatise : action sensible "
                    "refusee sans execution."
                )
                if retourner_reponse:
                    return message
                return
        else:
            execution_immediate = (
                type_securite == "action"
                or (
                    type_securite == "planification"
                    and re.search(
                        r"\b(?:execute|executer|lance|lancer)\b",
                        _normaliser_reponse(commande),
                    )
                )
            )
            if (
                execution_immediate
                and analyse_securite.get("validation_requise")
                and not _confirmation
            ):
                self._action_en_attente = commande
                self._action_en_attente_levee = time.time()
                self._action_en_attente_empreinte = _empreinte_action(commande)
                message = (
                    "[Autorisation requise] Action sensible : "
                    f"{analyse_securite.get('objectif_principal') or commande}. "
                    f"Risques : {analyse_securite.get('risques')}. "
                    "Reponds 'oui' ou 'je confirme' pour autoriser, "
                    "ou 'non' pour annuler."
                )
                print(message)
                self.logger.enregistrer(
                    "[AUTORISATION] Action sensible mise en attente."
                )
                self.memory_manager.ajouter_echange(commande, message)
                if retourner_reponse:
                    return message
                return

        resultat = self.command_manager.traiter(commande)

        # Deterministe (0 LLM) : actions Android simples (torche, batterie, volume, wifi)
        # Une demande d'information sur une suppression ne doit jamais
        # atteindre le chemin qui sait supprimer.
        # Le chemin deterministe refuse lui-meme une negation ou une
        # question ; il reste donc atteint pour produire ce refus explicite
        # plutot qu'une execution ("liste les fichiers" reste possible).
        if "Commande inconnue" in resultat and not (
            destructif and demande_informative
        ):
            try:
                from core import deterministic_actions
                _outils_deterministes = deterministic_actions.OUTILS_DETERMINISTES
                if agent_force:
                    _outils_deterministes = filtrer_outils_pour_agent(
                        agent_force, _outils_deterministes
                    )
                _det = deterministic_actions.tenter(
                    commande,
                    agent=agent_force,
                    outils_autorises=_outils_deterministes,
                    autorisation_destructive=bool(_confirmation) and not agent_force,
                )
                if _det and _det.get("refuse"):
                    _msg = _det.get("message") or _det.get("erreur") or (
                        "Action refusee."
                    )
                    self.logger.enregistrer(
                        f"[DETERMINISTE] Refus : {_det.get('statut')}"
                    )
                    self.memory_manager.ajouter_echange(commande, _msg)
                    print(_msg)
                    if retourner_reponse:
                        return _msg
                    return
                if _det and _det.get("ok"):
                    _msg = _det.get("message", "OK")
                    self.logger.enregistrer(f"[DETERMINISTE] {_det.get('outil')}")
                    self.memory_manager.ajouter_echange(commande, _msg)
                    print(_msg)
                    if retourner_reponse:
                        return _msg
                    return
            except Exception:
                pass

        if "Commande inconnue" in resultat:
            # Les recherches GitHub doivent passer par le moteur de décision,
            # jamais être interceptées par les fiches de connaissances locales.
            demande_normalisee = str(commande).casefold()
            recherche_github = any(mot in demande_normalisee for mot in (
                "github", "git hub", "repository"
            ))
            # Daande Lenol : integration Pulaar en lecture seule.
            # Apres securite et actions deterministes, avant le cerveau local.
            if "Commande inconnue" in resultat and not agent_force:
                import re as _re_pulaar
                import json as _json_pulaar

                _m_pulaar = _re_pulaar.match(
                    r"^\s*(?:pulaar|daand[eé]\s+pulaar)\s+"
                    r"(traduire|traduis|analyse|analyser|définir|definir|"
                    r"orthographe|corriger|rechercher|chercher|"
                    r"prononcer|prononciation)"
                    r"(?:\s+vers\s+(pulaar|français|francais|bilingue))?"
                    r"\s*[:\-]\s*(.+?)\s*$",
                    str(commande),
                    _re_pulaar.IGNORECASE,
                )

                if _m_pulaar:
                    _action = _m_pulaar.group(1).casefold()
                    _cible = _m_pulaar.group(2)
                    _texte_pulaar = _m_pulaar.group(3).strip()

                    try:
                        from core import client_pulaar as _daande

                        if _action in ("traduire", "traduis"):
                            _langues = {
                                "pulaar": "pulaar",
                                "français": "french",
                                "francais": "french",
                                "bilingue": "bilingual",
                            }
                            _args = {}
                            if _cible:
                                _args["targetLanguage"] = _langues[_cible.casefold()]
                            _res_pulaar = _daande.traduire(_texte_pulaar, **_args)
                        elif _action in ("analyse", "analyser"):
                            _res_pulaar = _daande.analyser_phrase(_texte_pulaar)
                        elif _action in ("définir", "definir"):
                            _res_pulaar = _daande.definir_mot(_texte_pulaar)
                        elif _action in ("orthographe", "corriger"):
                            _res_pulaar = _daande.verifier_orthographe(_texte_pulaar)
                        elif _action in ("rechercher", "chercher"):
                            _res_pulaar = _daande.chercher_connaissance(_texte_pulaar)
                        else:
                            _res_pulaar = _daande.prononcer(_texte_pulaar)

                        if not isinstance(_res_pulaar, dict) or not _res_pulaar.get("ok"):
                            _erreur = (
                                _res_pulaar.get("erreur", {}).get("message")
                                if isinstance(_res_pulaar, dict) else None
                            )
                            _msg_pulaar = _erreur or (
                                "Daandé Lénol n'a pas pu traiter cette demande."
                            )
                        elif not _res_pulaar.get("trouve"):
                            _msg_pulaar = (
                                _res_pulaar.get("message")
                                or "Aucune donnée Pulaar validée disponible dans Daandé Lénol."
                            )
                        else:
                            _texte_propre = _extraire_texte_pulaar(
                                _res_pulaar.get("donnees")
                            )
                            if _texte_propre:
                                _msg_pulaar = _texte_propre
                            else:
                                _msg_pulaar = (
                                    "Résultat Daandé Lénol — Pulaar Fouta-Toro :\n"
                                    + _json_pulaar.dumps(
                                        _res_pulaar.get("donnees"),
                                        ensure_ascii=False,
                                        indent=2,
                                    )
                                )

                        self.logger.enregistrer("[DAANDE PULAAR] Demande traitée.")
                    except Exception as _erreur_pulaar:
                        _msg_pulaar = (
                            "Erreur pendant l'appel à Daandé Lénol : "
                            + type(_erreur_pulaar).__name__
                        )
                        self.logger.enregistrer(
                            "[DAANDE PULAAR] Erreur : "
                            + type(_erreur_pulaar).__name__
                        )

                    print(_msg_pulaar)
                    self.memory_manager.ajouter_echange(commande, _msg_pulaar)
                    if retourner_reponse:
                        return _msg_pulaar
                    return

            reponse_locale = (
                None if recherche_github
                else self.local_brain.repondre(commande)
            )
            if reponse_locale is not None:
                print(reponse_locale)
                self.logger.enregistrer(
                    "[LOCAL] Réponse fournie sans fournisseur IA."
                )
                self.memory_manager.ajouter_echange(
                    commande, reponse_locale
                )
                if retourner_reponse:
                    return reponse_locale
                return

            # Interception planification : "planifie X en N etapes"
            import re as _re_plan
            m_plan = _re_plan.match(r"^\s*(?:planifie|planifier|organise|decompose)(?:\s+et\s+(?:execute|executer|lance|lance))?\s+(.+?)(?:\s+en\s+(\d+)\s+(?:etapes?|taches?|sous-taches?))?\s*$", commande, _re_plan.IGNORECASE)
            _do_execute = bool(_re_plan.search(r"\bet\s+(?:execute|executer|lance|lance)\b", commande, _re_plan.IGNORECASE))
            if m_plan and not agent_force and not _execution_sous_tache:
                objectif = m_plan.group(1).strip()
                try:
                    from core.mission_manager import MissionManager as _MM
                    _mm = _MM()
                    cible = " ".join(objectif.casefold().split())
                    _mission = next((m for m in _mm.lister_missions()
                                     if " ".join(str(m.get("objectif") or "").casefold().split()) == cible
                                     and m.get("statut") in {"nouvelle", "en_cours", "bloquee"}), None)
                    if _mission:
                        msg = (f"Cette demande correspond déjà à la mission {_mission['id']} "
                               f"(statut : {_mission.get('statut')}). Aucune nouvelle mission n'a été créée.")
                        if retourner_reponse:
                            return msg
                        return
                    _mission = _mm.creer_mission(nom=objectif, objectif=objectif, priorite="normale")
                    from core.mission_planner import planifier as _planifier
                    _plan = _planifier(_mission["id"])
                    if _plan.get("ok"):
                        msg = f"Mission {_mission['id']} créée et planifiée en {_plan['nb']} sous-tâches (statut : en attente)."
                        if _do_execute:
                            from core.subtask_executor import executer_mission as _exec
                            _res = _exec(_mission["id"])
                            if _res.get("ok"):
                                msg += f" Execution OK ({_res.get('etapes')} etapes, statut {_res.get('statut')})."
                            else:
                                msg += f" Execution echouee : {_res.get('statut')}."
                        else:
                            msg += " Lance `python -m core.mission_runner --max 1` pour executer."
                    else:
                        _mm.mettre_a_jour_statut(_mission["id"], "bloquee")
                        msg = f"Mission {_mission['id']} creee mais planification echouee : {_plan.get('erreur')}"
                except Exception as _e:
                    msg = f"Erreur planification : {type(_e).__name__}: {_e}"
                print(msg)
                self.logger.enregistrer(f"[PLANIFIER] {msg}")
                self.memory_manager.ajouter_echange(commande, msg)
                if retourner_reponse:
                    return msg
                return

            suivre("Choix de l'agent", "en_cours")
            debut_mesure = time.perf_counter()
            if agent_force:
                decision = {"agent": agent_force, "analyse": {"risques": "aucun"}, "outils_suggeres": []}
                self.logger.enregistrer(f"[PERFORMANCE] Agent force : {agent_force}")
            else:
                decision = self.decision_engine.decider(
                    commande,
                    historique_recent,
                )
                self.logger.enregistrer(
                    f"[PERFORMANCE] Choix de l'agent : {time.perf_counter() - debut_mesure:.2f} s"
                )

            # Clarification indispensable : ne jamais inventer une cible absente.
            raisonnement = decision.get("raisonnement") or {}
            if (
                not agent_force
                and raisonnement.get("clarification_necessaire")
                and raisonnement.get("clarification")
            ):
                question = raisonnement["clarification"]
                print(f"[Clarification] {question}")
                self.logger.enregistrer("[CLARIFICATION] Demande ambigue.")
                self.memory_manager.ajouter_echange(commande, question)
                if retourner_reponse:
                    return question
                return

            # Action hors de ses capacites : repondre sans mission ni IA.
            if raisonnement.get("capacite_non_couverte"):
                msg = (
                    "Je ne peux pas faire ça : cette action ne fait pas "
                    "partie de ce que je sais faire. Je peux par contre "
                    "t'aider sur le code et les fichiers du projet, les "
                    "recherches web, la mémoire, les projets et les tâches, "
                    "les missions planifiées, ou les actions du téléphone "
                    "(batterie, torche, volume, Wi-Fi). Dis-moi laquelle et "
                    "je m'en occupe."
                )
                self.logger.enregistrer(
                    "[CAPACITE] Demande hors perimetre : reponse sans action."
                )
                self.memory_manager.ajouter_echange(commande, msg)
                print(msg)
                if retourner_reponse:
                    return msg
                return

            # Demande complexe (plusieurs objectifs distincts) : planifier
            # sans attendre le mot "planifie". La mission n'est jamais
            # executee ici : les validations existantes restent seules
            # maitresses de l'execution (mission_runner / subtask_executor).
            if (
                not agent_force
                and not _execution_sous_tache
                and self._demande_reellement_complexe(
                    commande, decision, analyse_securite
                )
            ):
                msg = self._planifier_si_demande_complexe(commande, decision)
                print(msg)
                self.logger.enregistrer(f"[PLANIFIER] {msg}")
                self.memory_manager.ajouter_echange(commande, msg)
                if retourner_reponse:
                    return msg
                return

            agent = decision["agent"]
            analyse = decision["analyse"]

            # Le raisonnement de securite peut avoir ete plus prudent que le
            # routage local : conserver la validation demandee.
            if analyse_securite.get("validation_requise"):
                analyse["validation_requise"] = True
                if analyse_securite.get("risques") in ("moyen", "eleve"):
                    analyse["risques"] = analyse_securite["risques"]

            self.coordination_manager.preparer(decision, commande)

            mission_id = None
            print(f"[Agent : {agent}]")
            if analyse.get("validation_requise") and not _execution_sous_tache:
                print(f"[Attention : cette action peut avoir un impact important - risques : {analyse.get('risques')}]")
                mission = self.mission_manager.creer_mission(
                    nom=analyse.get("resume", commande),
                    objectif=commande,
                    agents=[agent],
                    priorite="haute" if analyse.get("risques") in ["moyen", "eleve"] else "normale"
                )
                mission_id = mission["id"]
                print(f"[Mission creee : {mission_id}]")
                self.coordination_manager.demarrer_mission(mission_id)

            suivre("Préparation du contexte", "en_cours")
            contexte_agent = self.decision_engine.obtenir_contexte_agent(agent)
            regle_securite = (
                "REGLES DE SECURITE (tous les agents) : ne demande jamais a "
                "l'utilisateur de fournir, coller ou envoyer un jeton (PAT), "
                "une cle API, un mot de passe ou tout autre secret dans la "
                "conversation. Si une action GitHub est impossible, explique "
                "simplement que les outils GitHub fonctionnent depuis la "
                "version Termux (telephone) et pas depuis la version en ligne, "
                "et propose de la faire depuis Termux. Quand on te demande "
                "si tu peux faire quelque chose, reponds par oui ou non et "
                "explique ce qui est possible, sans lancer d'action tant que "
                "la demande n'est pas explicite."
            )
            contexte_complet = (
                self.contexte + (("\n\n" + self.contexte_faits) if self.contexte_faits and any(m in str(commande).casefold() for m in ("sam", "sarr", "outils", "agent", "internet", "web", "modele", "modèle", "memoire", "mémoire", "historique", "capacite", "capacité", "acces", "accès", "connaissance", "peux-tu", "peux tu", "que sais")) else "") + "\n\n" + contexte_agent + "\n\n" + regle_securite
            )
            if contexte_additionnel:
                contexte_complet += "\n\nContexte de cette conversation :\n" + str(contexte_additionnel)[:12000]
            # Projets et tâches : transmettre l'état actuel au moteur IA.
            try:
                etat_projets = lire_etat_projets_taches()
                projets = etat_projets.get("projets", [])
                if isinstance(projets, list) and projets:
                    lignes_projets = [
                        f"- {p.get('nom', '').strip()} (statut : {p.get('statut', 'non précisé')})"
                        for p in projets
                        if isinstance(p, dict) and isinstance(p.get("nom"), str) and p["nom"].strip()
                    ]
                    if lignes_projets:
                        contexte_complet += (
                            "\n\nProjets enregistrés :\n" + "\n".join(lignes_projets)
                        )
            except Exception as e:
                self.logger.warning(f"Impossible de charger les projets dans le contexte : {e}")
            # Mémoire à long terme : souvenirs pertinents pour cette demande.
            try:
                souvenirs = self.memory_manager.rechercher_souvenirs_pertinents(commande, limite=5)
                if souvenirs:
                    contexte_complet += (
                        "\n\nSouvenirs pertinents (mémoire à long terme) :\n"
                        + "\n".join(s[:300] for s in souvenirs)
                    )
            except Exception:
                pass

            # Mémoire qualifiée : fiabilité indiquée et souvenirs privés
            # réservés à l'agent mémoire.
            try:
                from core.memoire_qualifiee import contexte_memoire_pour_agent
                lignes_qualifiees = contexte_memoire_pour_agent(
                    agent, commande, limite=5
                )
                if lignes_qualifiees:
                    contexte_complet += (
                        "\n\nSouvenirs qualifiés (fiabilité indiquée). RÈGLE IMPÉRATIVE : tout contenu Pulaar issu dun souvenir [a verifier] doit commencer par « Non validé : ». Indiquer explicitement que la formulation est provisoire et non confirmée par une personne compétente du Fouta-Toro. Ne jamais présenter une traduction ou une prononciation incertaine comme un fait établi. Les souvenirs [obsolete] ne doivent pas être utilisés comme connaissances actuelles. Si aucune validation nest disponible, le dire clairement.\n"
                        + "\n".join(ligne[:300] for ligne in lignes_qualifiees)
                    )
            except Exception:
                pass

            contexte_complet += "\n\nREGLE FORMAT PULAAR (imperative) : Ne reproduis JAMAIS un JSON brut dans tes reponses. Si un souvenir, un echange anterieur, un outil ou une memoire contient un JSON Daande Lenol, extrais uniquement la valeur utile (translation, sensOuTraduction, traductionOuSens, correctedText) et reponds en texte naturel."

            historique = (
                list(historique_conversation)
                if historique_conversation is not None
                else self.memory_manager.obtenir_historique_recent()
            )

            # Le DecisionEngine choisit les outils nécessaires à cette demande.
            # On applique une seconde fois les permissions de l'agent
            # avant de transmettre les outils à l'AIEngine.
            outils_suggeres = decision.get("outils_suggeres", [])
            # Une demande d'information, interrogee ou niee ne recoit
            # jamais les outils de suppression ni d'execution arbitraire,
            # meme si le modele ou la decision les proposent.
            if protection_sans_execution and not _confirmation:
                outils_suggeres = [
                    outil for outil in outils_suggeres
                    if outil not in OUTILS_DESTRUCTIFS
                    and outil not in OUTILS_EXECUTION_ARBITRAIRE
                ]
            outils_autorises = filtrer_outils_pour_agent(
                agent, outils_suggeres
            )

            if _pulaar_auto:
                contexte_complet += (
                    "\n\nINSTRUCTION LANGUE STRICTE : L'utilisateur t'ecrit en Pulaar. "
                    "Reponds TOUJOURS en Pulaar Fouta-Toro du Senegal et de la Mauritanie. "
                    "Utilise EXCLUSIVEMENT les caracteres implosifs \u0253 \u0257 \u01b4 \u014b \u0272 \u00f1. "
                    "N'utilise JAMAIS les formes Fouta-Djallon (Guinee) : pas de \u00eb, \u00e0, \u00f4, pas de 'jëgg', pas de 'jàngal', pas de 'yoon'. "
                    "Ecris ɓiɗɗo (pas biddo), jam tan (pas djam tan), Pulaaku (pas Pulagu). "
                    "Meme si la phrase est melangee avec du francais, reponds en Pulaar Fouta-Toro authentique."
                )
                try:
                    from core import client_pulaar as _dp_ctx
                    _r_ctx = _dp_ctx.traduire(str(commande), limit=2)
                    if _r_ctx.get("ok") and _r_ctx.get("trouve"):
                        _tr = (_r_ctx.get("donnees") or {}).get("translation")
                        if _tr:
                            contexte_complet += (
                                "\n\nComprehension Pulaar (Daande Lenol) : " + str(_tr)
                            )
                except Exception:
                    pass

            suivre("Appel du moteur IA", "en_cours")
            debut_mesure = time.perf_counter()
            reponse = self.ai_engine.demander(
                commande,
                contexte=contexte_complet,
                historique=historique,
                outils_autorises=outils_autorises,
                mode_action=bool(outils_autorises),
                on_chunk=on_chunk,
                agent=agent,
            )
            self.logger.enregistrer(
                f"[PERFORMANCE] Appel principal du moteur IA : {time.perf_counter() - debut_mesure:.2f} s"
            )
            suivre("Validation de la réponse", "en_cours")
            validation = self.validation_manager.valider(
                reponse, mission_id, self.ai_engine.derniers_resultats_outils,
                outils_attendus=(bool(outils_autorises) or any(
                    isinstance(o, str) and o in str(commande)
                    for o in self.decision_engine.outils_disponibles
                )) and not _pulaar_auto,
            )

            # Le CoordinationManager décide de la suite à donner.
            if not validation["valide"]:
                suite_action = self.coordination_manager.decider_suite_action(
                    self.ai_engine.derniers_resultats_outils,
                    validation,
                    self.validation_manager
                )

                if suite_action["decision"] == "corriger":
                    diagnostic = suite_action.get("diagnostic", {})
                    outil = diagnostic.get("outil")

                    print(
                        f"[Correction automatique : nouvelle tentative unique pour "
                        f"{outil}]"
                    )

                    if outil and self.ai_engine.rejouer_outil_echoue(
                        outil, outils_autorises
                    ):
                        # Le rejeu a réussi : on récupère son résultat vérifié.
                        resultat_correction = None
                        for resultat in reversed(self.ai_engine.derniers_resultats_outils):
                            if resultat.get("outil") == outil:
                                resultat_correction = resultat
                                break

                        verification_correction = (
                            resultat_correction.get("verification", {})
                            if resultat_correction
                            else {}
                        )

                        if verification_correction.get("verifie") is True:
                            print("[Correction automatique reussie]")

                            # Nouvelle réponse du modèle basée sur le résultat corrigé.
                            # Aucun outil n'est transmis ici afin d'éviter une nouvelle
                            # exécution du même outil.
                            contexte_correction = (
                                contexte_complet
                                + "\n\nRésultat de la correction automatique :\n"
                                + str(resultat_correction.get("resultat", ""))
                                + "\nLa vérification de l'action est réussie. "
                                "Réponds maintenant à la demande de l'utilisateur "
                                "en tenant compte de ce résultat, sans exécuter "
                                "d'autre outil."
                            )

                            debut_mesure = time.perf_counter()
                            reponse = self.ai_engine.demander(
                                commande,
                                contexte=contexte_correction,
                                historique=historique,
                                outils_autorises=[]
                            )
                            self.logger.enregistrer(
                                f"[PERFORMANCE] Appel de correction : {time.perf_counter() - debut_mesure:.2f} s"
                            )

                            # Si le modele ne fournit aucune reponse apres
                            # une correction pourtant verifiee, utiliser le
                            # resultat verifie de l'outil comme secours local.
                            if not reponse or not reponse.strip():
                                reponse = (
                                    "Correction automatique réussie et vérifiée. "
                                    + str(resultat_correction.get("resultat", ""))
                                )

                            validation = self.validation_manager.valider(
                                reponse,
                                mission_id,
                                self.ai_engine.derniers_resultats_outils
                            )
                        else:
                            self.logger.enregistrer(
                                "[Correction] Rejeu effectué mais vérification toujours échouée."
                            )
                    else:
                        self.logger.enregistrer(
                            "[Correction] Rejeu impossible."
                        )

                elif suite_action["decision"] == "bloquer":
                    correction = suite_action.get("correction", {})
                    self.logger.enregistrer(
                        f"[Correction] Refusee : "
                        f"{correction.get('raison', 'Correction non autorisee.')}"
                    )

            # VERROU : un échec réel ne doit jamais être présenté comme une réussite.
            if not validation["valide"]:
                avertissement = validation.get(
                    "avertissement",
                    "L'action n'a pas pu être validée."
                )

                print(f"[Validation echouee : {avertissement}]")

                if mission_id:
                    self.mission_manager.mettre_a_jour_statut(
                        mission_id, "bloquee"
                    )

                reponse = (
                    "Je n'ai pas pu confirmer la réussite de cette action. "
                    f"Raison : {avertissement}"
                )
                # L'outil Python renvoie deja stdout/stderr rediges des secrets.
                # Le resume de validation ne suffit pas a expliquer un traceback.
                reponse = self._ajouter_erreur_execution_python(
                    reponse,
                    getattr(self.ai_engine, "derniers_resultats_outils", []),
                )

            elif validation.get("avertissement"):
                print(
                    f"[Avertissement : {validation['avertissement']}]"
                )

            # Reprise : uniquement apres validation d'une action reelle.
            if validation.get("valide") is True:
                resultats = getattr(self.ai_engine, "derniers_resultats_outils", []) or []
                resultat = next(
                    (r for r in reversed(resultats)
                     if isinstance(r, dict)
                     and r.get("execute") is True
                     and r.get("statut") == "succes"
                     and isinstance(r.get("verification"), dict)
                     and r["verification"].get("verifie") is True
                     and r.get("outil") not in {
                         "definir_projet_actif", "obtenir_projet_actif"
                     }),
                    None,
                )
                if resultat is not None:
                    try:
                        projet = _obtenir_nom_projet_actif()
                        if projet:
                            source = sauvegarder_point(
                                projet,
                                derniere_action="Action verifiee : " + str(resultat.get("outil", "outil")),
                                derniere_etape="Execution et verification reussies",
                                prochaine_action="A determiner a la prochaine reprise",
                                fichiers=[],
                                contexte="Action confirmee par le moteur d'execution de Sam Sarr.",
                            )
                            self.logger.enregistrer(
                                f"[Reprise] Point sauvegarde ({source})."
                            )
                    except Exception as erreur:
                        try:
                            self.logger.enregistrer(
                                "[Reprise] Sauvegarde ignoree : " + type(erreur).__name__
                            )
                        except Exception:
                            pass

            self.coordination_manager.superviser_resultat(
                reponse,
                mission_id,
                validation=validation
            )
            reponse = self.coordination_manager.livrer(reponse, mission_id)

            print(reponse)
            if isinstance(reponse, str) and not reponse.startswith("Erreur IA") and not reponse.startswith("Toutes les IA sont indisponibles") and validation.get("valide") is True and not validation.get("avertissement"):
                reponse_a_memoriser = reponse.replace("[Secours Gemini] ", "").strip()
                self.memory_manager.ajouter_echange(commande, reponse_a_memoriser)

            if retourner_reponse:
                return reponse

        else:
            print(resultat)
            if retourner_reponse:
                return resultat
