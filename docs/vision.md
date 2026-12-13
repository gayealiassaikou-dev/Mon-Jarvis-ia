# Vision de Sam Sarr

## Fonctionnement

Le bouton **📷 PHOTO** sélectionne une image dans la galerie ; **Caméra** demande au navigateur Android une capture via l'attribut `capture="environment"` (son affichage dépend du navigateur). L'aperçu peut être remplacé ou supprimé. JPEG, PNG et WebP jusqu'à 8 Mo sont acceptés. L'interface vérifie le type déclaré et le serveur vérifie à nouveau le type, la signature du fichier et la taille.

`POST /api/vision/analyser` suit l'authentification web déjà en place (celle-ci est activée lorsque `JARVIS_WEB_PASSWORD` est défini) et exige toujours son jeton CSRF. Le serveur envoie les octets en mémoire au modèle Gemini par l'API multimodale, limite les requêtes à 10 analyses par minute et par adresse, par processus (configurable), puis libère les octets après la réponse. Aucun fichier temporaire ni image n'est conservé par l'application. La base garde l'échange texte et le résumé d'analyse pour les questions de suivi dans cette conversation.

Le chat texte continue d'utiliser son moteur Jarvis habituel. Lors d'une question ultérieure dans la conversation ayant une analyse, le résumé est fourni à Jarvis comme contexte visuel explicitement non fiable ; l'envoi d'une image ne déclenche aucune action sur le téléphone.

## Fournisseur et coûts

Le module appelle Gemini Developer API avec `GEMINI_API_KEY`, déjà utilisé comme fournisseur texte dans le projet. Le modèle par défaut est `gemini-3.5-flash-lite`; il peut être remplacé par `JARVIS_VISION_MODEL`. La page tarifaire officielle consultée le 13 décembre 2026 liste une offre gratuite pour les entrées texte/image/vidéo et les sorties standard de Gemini 2.5 Flash-Lite. Cette gratuité dépend des quotas, de la disponibilité régionale et de l'éligibilité du compte/projet ; Google signale que certains projets n'ont pas accès au palier gratuit. Le code n'active jamais la facturation payante et n'en a pas besoin pour envoyer une requête, mais il ne peut pas garantir que tout compte obtiendra une clé utilisable gratuitement. N'activez pas une facturation payante pour cette fonction. Google indique aussi que les données du palier gratuit peuvent servir à améliorer ses produits : n'envoyez pas d'image confidentielle sans accepter cette politique.

Sources : [tarifs Gemini API](https://ai.google.dev/gemini-api/docs/pricing), [guide officiel de compréhension multimodale](https://ai.google.dev/gemini-api/docs/get-started).

## Configuration

```env
GEMINI_API_KEY=...             # obligatoire pour l'analyse réelle, conservée côté serveur
JARVIS_VISION_MODEL=gemini-3.5-flash-lite  # facultatif
JARVIS_VISION_MAX_PAR_MINUTE=10             # facultatif
```

La clé doit rester dans l'environnement serveur, jamais dans le navigateur. Sans clé, les conversations textuelles restent disponibles et l'analyse retourne une erreur explicite. Les erreurs du fournisseur n'incluent pas son corps de réponse afin d'éviter la fuite de données sensibles.

## Android

Ouvrir l'interface dans le navigateur Android, se connecter si le mot de passe web est activé, choisir **📷 PHOTO** pour la galerie ou **Caméra** pour demander une capture, prévisualiser l'image et saisir éventuellement une question, puis envoyer avec la flèche. L'accès caméra dépend du navigateur et de ses autorisations ; HTTPS peut être requis pour les fonctions caméra selon le navigateur.

## Limites connues

- Le fournisseur gratuit n'est pas garanti sans quota ni interruption ; aucun test ne contacte réellement Google.
- Le compteur anti-abus est en mémoire et par processus, comme le limiteur de connexion existant ; il ne partage pas son état entre plusieurs workers.
- Une seule image est envoyée par analyse ; le comparatif de deux images n'est pas encore exposé dans l'interface.
- La caméra passe par le sélecteur du navigateur, sans flux caméra personnalisé.
- Le Pulaar Fouta-Toro dépend des capacités linguistiques du modèle multimodal ; aucune qualité spécifique n'est garantie.
- Les fichiers doivent être des JPEG, PNG ou WebP correctement signés ; SVG, GIF, HEIC et PDF ne sont pas pris en charge.
- Le fournisseur reçoit l'image pour l'analyse selon ses conditions de service et de conservation ; le projet ne la stocke pas.
