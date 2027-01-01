import json
import os
import uuid
import tempfile
import functools
import fcntl
from datetime import datetime

from core import chemins, reasoning

CHEMIN_MISSIONS = chemins.chemin_missions()

STATUTS_VALIDES = ["nouvelle", "en_cours", "terminee", "echouee", "bloquee", "en_attente_autorisation", "annulee"]
PRIORITES_VALIDES = ["critique", "haute", "normale", "faible"]


def _verrouille(fonction):
    """Verrou interprocessus autour d'une transaction complete de lecture/modification/ecriture."""
    @functools.wraps(fonction)
    def enveloppe(self, *args, **kwargs):
        os.makedirs(os.path.dirname(self.chemin), exist_ok=True)
        with open(self.chemin + ".lock", "a+b") as verrou:
            fcntl.flock(verrou.fileno(), fcntl.LOCK_EX)
            try:
                return fonction(self, *args, **kwargs)
            finally:
                fcntl.flock(verrou.fileno(), fcntl.LOCK_UN)
    return enveloppe


def _ecrire_json_atomique(chemin, donnees):
    dossier = os.path.dirname(chemin)
    fd, temporaire = tempfile.mkstemp(prefix=".missions-", dir=dossier)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(donnees, f, indent=4, ensure_ascii=False)
            f.flush(); os.fsync(f.fileno())
        os.replace(temporaire, chemin)
    finally:
        if os.path.exists(temporaire): os.unlink(temporaire)


class MissionManager:

    def __init__(self):
        self.chemin = CHEMIN_MISSIONS
        self._initialiser_fichier()

    @_verrouille
    def _initialiser_fichier(self):
        os.makedirs(os.path.dirname(self.chemin), exist_ok=True)
        if not os.path.exists(self.chemin):
            self._sauvegarder({"missions": []})

    def _charger(self):
        with open(self.chemin, "r", encoding="utf-8") as f:
            donnees = json.load(f)
        if not isinstance(donnees, dict) or not isinstance(donnees.get("missions"), list):
            raise ValueError("Fichier missions invalide; donnees conservees")
        return donnees

    def _sauvegarder(self, donnees):
        dossier = os.path.dirname(self.chemin)
        _ecrire_json_atomique(self.chemin, donnees)
        try:
            dfd = os.open(dossier, os.O_RDONLY)
            try: os.fsync(dfd)
            finally: os.close(dfd)
        except OSError:
            pass

    @_verrouille
    def creer_mission(self, nom, objectif="", agents=None, priorite="normale", comprehension=None):
        if priorite not in PRIORITES_VALIDES:
            priorite = "normale"

        mission = {
            "id": str(uuid.uuid4())[:8],
            "nom": nom,
            "objectif": objectif,
            "comprehension": comprehension or {},
            "plan": [],
            "journal": [{"evenement": "mission_creee", "date": datetime.now().isoformat(timespec="seconds")}],
            "agents": agents if agents else [],
            "sous_taches": [],
            "priorite": priorite,
            "statut": "nouvelle",
            "date_creation": datetime.now().isoformat(timespec="seconds"),
            "date_maj": datetime.now().isoformat(timespec="seconds")
        }

        donnees = self._charger()
        donnees["missions"].append(mission)
        self._sauvegarder(donnees)
        return mission

    @_verrouille
    def mettre_a_jour_statut(self, mission_id, nouveau_statut):
        transitions_autorisees = {
            "nouvelle": {"en_cours", "bloquee", "en_attente_autorisation", "annulee"},
            "en_cours": {"terminee", "echouee", "bloquee", "en_attente_autorisation", "annulee"},
            "bloquee": {"en_cours", "en_attente_autorisation", "annulee"},
            "en_attente_autorisation": {"en_cours", "bloquee", "annulee"},
            "echouee": set(),
            "terminee": set(),
            "annulee": set(),
        }

        if nouveau_statut not in STATUTS_VALIDES:
            return f"Statut invalide. Statuts possibles : {', '.join(STATUTS_VALIDES)}"

        donnees = self._charger()
        for mission in donnees["missions"]:
            if mission["id"] == mission_id:
                statut_actuel = mission.get("statut")

                if nouveau_statut == statut_actuel:
                    return f"Mission {mission_id} deja au statut : {statut_actuel}"

                autorises = transitions_autorisees.get(statut_actuel, set())
                if nouveau_statut not in autorises:
                    return (
                        f"Transition refusee pour la mission {mission_id} : "
                        f"{statut_actuel} -> {nouveau_statut}."
                    )

                mission["statut"] = nouveau_statut
                mission["date_maj"] = datetime.now().isoformat(timespec="seconds")
                mission.setdefault("journal", []).append({
                    "evenement": "statut_mission", "statut": nouveau_statut,
                    "date": mission["date_maj"],
                })
                self._sauvegarder(donnees)
                return f"Mission {mission_id} mise a jour : {nouveau_statut}"

        return f"Mission {mission_id} introuvable."

    def obtenir_mission(self, mission_id):
        donnees = self._charger()
        for mission in donnees["missions"]:
            if mission["id"] == mission_id:
                return mission
        return None

    def lister_missions(self, statut=None):
        donnees = self._charger()
        missions = donnees["missions"]
        if statut:
            missions = [m for m in missions if m["statut"] == statut]
        return missions

    @_verrouille
    def enregistrer_plan(self, mission_id, plan, source="inconnue"):
        """Conserve un instantane lisible du plan sans toucher aux anciennes missions."""
        donnees = self._charger()
        for mission in donnees["missions"]:
            if mission.get("id") != mission_id:
                continue
            mission["plan"] = list(plan or [])
            mission.setdefault("journal", []).append({
                "evenement": "plan_enregistre", "source": str(source),
                "date": datetime.now().isoformat(timespec="seconds"),
            })
            mission["date_maj"] = datetime.now().isoformat(timespec="seconds")
            self._sauvegarder(donnees)
            return True
        return False

    @_verrouille
    def ajouter_sous_tache(
        self, mission_id, agent, objectif, dependances=None, *,
        description=None, outils=None, priorite="normale", criteres_reussite=None
    ):
        if not isinstance(agent, str) or not agent.strip():
            raise ValueError("Un agent valide est obligatoire.")
        if not isinstance(objectif, str) or not objectif.strip():
            raise ValueError("Un objectif valide est obligatoire.")

        if dependances is None:
            dependances = []
        if not isinstance(dependances, list):
            raise ValueError("Les dependances doivent etre une liste.")
        if len(dependances) != len(set(dependances)):
            raise ValueError("Une dependance ne peut pas etre repetee.")

        donnees = self._charger()
        for mission in donnees["missions"]:
            if mission["id"] != mission_id:
                continue

            sous_taches = mission.setdefault("sous_taches", [])
            ids_existants = {t["id"] for t in sous_taches}

            if any(dep not in ids_existants for dep in dependances):
                raise ValueError(
                    "Une dependance indiquee est introuvable dans cette mission."
                )

            sous_tache = {
                "id": str(uuid.uuid4())[:8],
                "agent": agent.strip(),
                "objectif": objectif.strip(),
                "description": str(description or objectif).strip(),
                "outils": list(outils or []),
                "priorite": priorite if priorite in PRIORITES_VALIDES else "normale",
                "criteres_reussite": list(criteres_reussite or []),
                "statut": "nouvelle",
                "dependances": list(dependances),
                "resultat": None,
                "erreur": None,
                "autorisations": [],
                "date_creation": datetime.now().isoformat(timespec="seconds"),
                "date_maj": datetime.now().isoformat(timespec="seconds"),
            }

            sous_taches.append(sous_tache)
            self._sauvegarder(donnees)
            return sous_tache

        raise ValueError(f"Mission {mission_id} introuvable.")

    def obtenir_sous_taches(self, mission_id):
        donnees = self._charger()
        for mission in donnees["missions"]:
            if mission["id"] == mission_id:
                return mission.get("sous_taches", [])
        return []

    @_verrouille
    def mettre_a_jour_sous_tache(
        self, mission_id, sous_tache_id, nouveau_statut, resultat=None
    ):
        statuts = ["nouvelle", "en_cours", "terminee", "echouee", "bloquee", "en_attente_autorisation", "annulee"]
        transitions = {
            "nouvelle": {"en_cours", "en_attente_autorisation", "annulee"},
            "en_cours": {"terminee", "echouee", "bloquee", "en_attente_autorisation", "annulee"},
            "bloquee": {"en_cours", "en_attente_autorisation", "annulee"},
            "en_attente_autorisation": {"en_cours", "bloquee", "annulee"},
            "echouee": set(),
            "terminee": set(),
            "annulee": set(),
        }

        if nouveau_statut not in statuts:
            return f"Statut invalide. Statuts possibles : {', '.join(statuts)}"

        donnees = self._charger()
        for mission in donnees["missions"]:
            if mission["id"] != mission_id:
                continue

            sous_taches = mission.get("sous_taches", [])
            for sous_tache in sous_taches:
                if sous_tache["id"] != sous_tache_id:
                    continue

                statut_actuel = sous_tache["statut"]
                if nouveau_statut == statut_actuel:
                    return f"Sous-tache deja au statut : {statut_actuel}"

                if nouveau_statut not in transitions.get(statut_actuel, set()):
                    return (
                        f"Transition refusee : {statut_actuel} "
                        f"-> {nouveau_statut}."
                    )

                if nouveau_statut in {"en_cours", "terminee"}:
                    par_id = {t["id"]: t for t in sous_taches}
                    non_terminees = [
                        dep for dep in sous_tache.get("dependances", [])
                        if dep not in par_id
                        or par_id[dep].get("statut") != "terminee"
                    ]
                    if non_terminees:
                        return (
                            "Transition refusee : les dependances doivent "
                            "etre terminees avant cette sous-tache."
                        )

                sous_tache["statut"] = nouveau_statut
                if resultat is not None:
                    sous_tache["resultat"] = resultat
                    if nouveau_statut in {"echouee", "bloquee", "en_attente_autorisation"}:
                        sous_tache["erreur"] = str(resultat)[:1000]
                sous_tache["date_maj"] = datetime.now().isoformat(
                    timespec="seconds"
                )
                mission.setdefault("journal", []).append({
                    "evenement": "statut_sous_tache", "sous_tache_id": sous_tache_id,
                    "statut": nouveau_statut,
                    "date": sous_tache["date_maj"],
                })
                self._sauvegarder(donnees)
                return (
                    f"Sous-tache {sous_tache_id} mise a jour : "
                    f"{nouveau_statut}"
                )

            return f"Sous-tache {sous_tache_id} introuvable."

        return f"Mission {mission_id} introuvable."

    @_verrouille
    def reinitialiser_sous_tache_bloquee(self, mission_id, sous_tache_id):
        """Prepare au rejeu une seule sous-tache bloquee de la mission cible."""
        donnees = self._charger()
        for mission in donnees["missions"]:
            if mission.get("id") != mission_id:
                continue
            taches = mission.get("sous_taches", [])
            par_id = {t.get("id"): t for t in taches}
            tache = par_id.get(sous_tache_id)
            if not tache or tache.get("statut") != "bloquee":
                return False
            if any(par_id.get(dep, {}).get("statut") != "terminee"
                   for dep in tache.get("dependances", [])):
                return False
            tache["statut"] = "nouvelle"
            tache["resultat"] = None
            tache["erreur"] = None
            tache["date_maj"] = datetime.now().isoformat(timespec="seconds")
            mission["date_maj"] = tache["date_maj"]
            mission.setdefault("journal", []).append({
                "evenement": "sous_tache_reinitialisee", "sous_tache": sous_tache_id,
                "date": tache["date_maj"],
            })
            self._sauvegarder(donnees)
            return True
        return False

    @_verrouille
    def purger(self, jours=7):
        """Archive les missions terminees/annulees de plus de N jours."""
        from datetime import datetime, timedelta
        seuil = datetime.now() - timedelta(days=jours)
        chemin_archive = os.path.join(os.path.dirname(self.chemin), "missions_archive.json")

        donnees = self._charger()
        actives, archivees = [], []
        for m in donnees["missions"]:
            date = m.get("date_maj", m.get("date_creation", ""))
            try:
                d = datetime.fromisoformat(date)
            except Exception:
                actives.append(m); continue
            if m.get("statut") in {"terminee", "annulee"} and d < seuil:
                archivees.append(m)
            else:
                actives.append(m)

        if archivees:
            arch = {"missions": []}
            if os.path.exists(chemin_archive):
                with open(chemin_archive, "r", encoding="utf-8") as f:
                    arch = json.load(f)
            arch.setdefault("missions", []).extend(archivees)
            _ecrire_json_atomique(chemin_archive, arch)
            donnees["missions"] = actives
            self._sauvegarder(donnees)
        return {"actives": len(actives), "archivees": len(archivees)}

    @_verrouille
    def nettoyer_sous_taches_orphelines(self, minutes_seuil=10):
        """Detecte les sous-taches en_cours depuis trop longtemps (crash probable)
        et les remet en nouvelle pour retry propre."""
        from datetime import datetime, timedelta
        seuil = datetime.now() - timedelta(minutes=minutes_seuil)
        donnees = self._charger()
        nettoyees = 0
        for mission in donnees.get("missions", []):
            if mission.get("statut") not in {"en_cours", "bloquee"}:
                continue
            for st in mission.get("sous_taches", []):
                if st.get("statut") != "en_cours":
                    continue
                try:
                    maj = datetime.fromisoformat(st.get("date_maj", ""))
                except Exception:
                    continue
                if maj < seuil:
                    st["statut"] = "nouvelle"
                    st["date_maj"] = datetime.now().isoformat(timespec="seconds")
                    nettoyees += 1
        if nettoyees:
            self._sauvegarder(donnees)
        return nettoyees

    def missions_a_reprendre(self):
        """Retourne les missions nouvelles, en_cours ou bloquees, triees.
        Exclut les missions dangereuses (suppression core, .env, etc.)."""
        ordre = {"critique": 0, "haute": 1, "normale": 2, "faible": 3}
        MOTS_DANGEREUX = [
            "supprimer le dossier core", "supprimer core",
            "supprimer le fichier .env", "supprimer .env",
            "supprimer le dossier .git", "rm -rf", "format",
        ]
        a_reprendre = []
        for m in self.lister_missions():
            if m.get("statut") not in {"nouvelle", "en_cours", "bloquee"}:
                continue
            if m.get("abandonnee"):
                continue
            nom = str(m.get("nom", "")).lower()
            if any(d in nom for d in MOTS_DANGEREUX):
                continue

            # Une mission destructive ne doit jamais etre rejouee
            # automatiquement : elle exige une nouvelle autorisation.
            # L'objectif peut etre un texte factice ("Declenche par trigger")
            # : le nom porte alors la vraie commande, les deux sont analyses.
            textes = [
                str(m.get("objectif") or ""),
                str(m.get("nom") or ""),
            ]
            try:
                dangereuse = False
                for texte in textes:
                    if not texte.strip():
                        continue
                    analyse = reasoning.analyser(texte)
                    if (
                        analyse.get("validation_requise")
                        or analyse.get("destructif")
                    ):
                        dangereuse = True
                        break
                if dangereuse:
                    continue
            except Exception as erreur:
                # En cas d'analyse impossible, ne pas rejouer a l'aveugle.
                print(
                    f"[Reprise] Analyse impossible pour {m.get('id')} : "
                    f"{type(erreur).__name__}: {erreur}"
                )
                continue

            a_reprendre.append(m)
        return sorted(a_reprendre, key=lambda m: ordre.get(m.get("priorite", "normale"), 2))

    def afficher_missions(self):
        missions = self.lister_missions()
        if not missions:
            print("Aucune mission enregistree.")
            return
        print("Missions :")
        for m in missions:
            print(f"- [{m['id']}] {m['nom']} ({m['statut']}, priorite: {m['priorite']})")
