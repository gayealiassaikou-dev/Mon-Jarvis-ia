import re
from datetime import datetime

class CommandManager:

    # Verbe media sans ambiguite : "joue ..." lance toujours la lecture.
    VERBES_MEDIA_PURS = re.compile(r"\b(?:joue|joues|jouer|play)\b")

    # Verbes ambigus : ils ne lancent la lecture que si un mot media est present.
    VERBES_MEDIA_AMBIGUS = re.compile(
        r"\b(?:lance|lancent|lancer|mets|met|mettre|ecoute|écoute|ecouter|écouter"
        r"|cherche|trouve)\b"
    )

    # Mots qui designent explicitement un contenu media.
    # "titre" est volontairement absent : trop courant ("le titre du document").
    MOTS_MEDIA = re.compile(
        r"\b(?:musique|musiques|chanson|chansons|morceau|morceaux"
        r"|clip|clips|vidéo|vidéos|video|videos|playlist|playlists|album|albums"
        r"|youtube|you tube)\b"
    )

    @classmethod
    def _est_demande_media(cls, commande):
        """Vrai seulement si la phrase demande vraiment un contenu media.

        "joue" suffit a lui seul ; "lance", "mets" et "ecoute" sont trop
        courants ("lance les tests", "mets a jour", "ecoute le rapport") et
        exigent donc un mot media dans la phrase.
        """
        commande = str(commande).lower()
        if cls.VERBES_MEDIA_PURS.search(commande):
            return True
        if not cls.MOTS_MEDIA.search(commande):
            return False
        return bool(cls.VERBES_MEDIA_AMBIGUS.search(commande))

    def traiter(self, commande):
        commande = commande.lower().strip()
        commande = commande.replace("’", "'")
        commande = re.sub(r"\b((s|qu)'il (te|vous) pla[iî]t|svp|stp)\b", " ", commande)
        commande = re.sub(r"[?!.,;:]+", " ", commande)
        commande = re.sub(r"\s+", " ", commande).strip()

        if commande in ["bonjour", "salut", "hello"]:
            return "Bonjour, je suis Sam Sarr. Systeme operationnel."

        elif commande in ["qui es tu", "qui es-tu", "présente toi"]:
            return "Je suis Sam Sarr, ton assistant IA personnel."

        elif commande == "agents":
            return "13 agents disponibles : Directeur IA, Développeur, Designer, Recherche, Business, Architecte IA, Mémoire, Automatisation, Testeur, Sécurité, Assistant vocal, Gestionnaire d'outils, Documentation."

        elif commande == "memoire":
            return "La memoire de Sam Sarr est active."

        elif commande == "version":
            return "Sam Sarr version 0.1."

        elif commande == "heure":
            return f"Il est {datetime.now().strftime('%H:%M')}."

        elif commande in [
            "quelle heure est-il",
            "quelle heure il est",
            "il est quelle heure",
            "il fait quelle heure",
            "il fait quel heure",
            "il fait quel heur",
            "il fait quelle heur",
            "quelle heure est il",
            "quelle heur est il",
            "quel heure est il",
            "quel heur est il",
            "donne moi l'heure",
            "donne-moi l'heure",
            "donne l'heure",
        ]:
            return f"Il est {datetime.now().strftime('%H:%M')}."

        elif commande == "date":
            return f"Nous sommes le {datetime.now().strftime('%d/%m/%Y')}."

        elif commande in [
            "quelle est la date",
            "quelle date sommes-nous",
            "quelle date sommes nous",
            "on est quel jour",
            "quel jour sommes-nous",
            "quel jour sommes nous",
        ]:
            return f"Nous sommes le {datetime.now().strftime('%d/%m/%Y')}."

        elif commande in [
            "il fait quelle heure et la date aujourd'hui",
            "il fait quelle heure et la date aujourd hui",
            "quelle heure et quelle date aujourd'hui",
            "quelle heure et quelle date aujourd hui",
            "donne moi l'heure et la date",
            "donne-moi l'heure et la date",
            "donne l'heure et la date",
        ]:
            maintenant = datetime.now()
            return (
                f"Il est {maintenant.strftime('%H:%M')} "
                f"et nous sommes le {maintenant.strftime('%d/%m/%Y')}."
            )

        elif commande == "aide":
            return "Commandes disponibles : bonjour, qui es-tu, agents, memoire, version, heure, date, aide. Je sais aussi calculer (ex : combien font 12 fois 7). Pour la musique et les vidéos, vous pouvez dire : 'joue [titre]', 'mets la musique [titre]', 'cherche la vidéo [titre]', etc. Ajoutez 'populaire' pour des résultats tendances."

        elif self._est_demande_media(commande):
            # Retirer le verbe et les mots medias pour extraire la query
            q = re.sub(
                r"^.*?\b(?:joue|joues|jouer|play|lance|lancent|lancer|mets|met|mettre"
                r"|ecoute|écoute|ecouter|écouter|cherche|trouve)\b",
                "",
                commande,
                count=1,
            )
            q = re.sub(
                r"\b(?:moi|une|la|le|les|des|du|de|musique|musiques|chanson|chansons"
                r"|morceau|morceaux|titre|titres|clip|clips|vidéo|vidéos|video|videos"
                r"|playlist|playlists|album|albums|youtube|you|tube|sur)\b",
                " ",
                q,
            )
            q = re.sub(r"\s+", " ", q).strip(" ,.!?;:-")
            if q:
                return self._traiter_media(q)
            return "Commande media invalide."

        else:
            return "Commande inconnue. Tape aide pour voir les commandes."

    def _traiter_media(self, query):
        import os, subprocess
        racine = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        # Determine if it's a music or video request
        is_video = any(word in query.lower() for word in ["vidéo", "clip", "youtube", "vidéo musicale"])

        script_name = "jouer_video.sh" if is_video else "jouer_musique.sh"
        script = os.path.join(racine, script_name)

        if not os.path.exists(script) or not os.path.exists("/data/data/com.termux"):
            return f"La lecture de {'vidéos' if is_video else 'musique'} marche seulement sur le téléphone (Termux)."

        # Add --populaire flag if the query seems to ask for popular content
        if any(word in query.lower() for word in ["populaire", "tendance", "tendances", "hit", "hits"]):
            query = "--populaire " + query

        try:
            r = subprocess.run(["bash", script, query], capture_output=True, text=True, timeout=40)
        except Exception as e:
            return f"Impossible de lancer {'la vidéo' if is_video else 'la musique'} : " + str(e)

        if r.returncode != 0:
            return f"Je n'ai pas trouvé {'cette vidéo' if is_video else 'cette musique'}."

        return "Je lance : " + query + "."
