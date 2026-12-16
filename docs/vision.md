# Vision et lecture d'écran de Sam Sarr

## Lire mon écran : flux local

Le bouton **Lire mon écran** lance le schéma `sam-sarr://capture` de l'application compagnon dans `android-screen-reader/`. Android affiche sa demande système MediaProjection. Refuser ou annuler ne transmet rien. Après acceptation, une notification laisse huit secondes pour afficher manuellement l'application cible ; MediaProjection prend une capture, puis est arrêté.

Le compagnon accepte uniquement un serveur HTTP loopback (`127.0.0.1` ou `localhost`) et un ticket aléatoire à usage unique, valable deux minutes. Il envoie un PNG en mémoire à Termux. Le serveur utilise Tesseract via stdin/stdout, ne crée aucun fichier d'image et ne sollicite aucune IA distante pour la lecture d'écran. Le texte reconnu et les rectangles de ses lignes sont ajoutés à la conversation et servent de contexte visuel à Jarvis pour les questions suivantes. Le cache OCR contient au plus 32 résultats texte et disparaît au redémarrage.

Les clics, saisies et contrôles d'applications ne sont pas implémentés. Les protections Android (fenêtres sécurisées, contenu DRM) restent appliquées et peuvent apparaître noires dans la capture.

## Installation sur le Huawei POT-LX1 / Termux

1. Dans Termux, installer le moteur OCR et les données linguistiques :

   ```sh
   pkg update
   pkg install python tesseract tesseract-data-eng tesseract-data-fra
   python -m pip install -r ~/Mon-Jarvis-ia/requirements.txt
   ```

   Vérifier avec `tesseract --list-langs` que `eng` et `fra` sont listés.

2. Lancer le serveur web Jarvis en écoute locale (`JARVIS_WEB_HOST=127.0.0.1`, valeur par défaut) et ouvrir `http://127.0.0.1:5000` dans le navigateur du même téléphone. Le compagnon ne se connecte pas à un serveur distant ni à une adresse LAN.

3. Construire l'application compagnon sur un ordinateur avec Android Studio/SDK (API 35) et JDK 17 : ouvrir `android-screen-reader/`, synchroniser Gradle, puis construire l'APK `app` en version debug. Aucune bibliothèque tierce n'est ajoutée au compagnon. Copier `app/build/outputs/apk/debug/app-debug.apk` sur le téléphone et l'installer. Sur EMUI, autoriser l'installation pour l'application de fichiers utilisée.

4. Recharger l'interface web. Toucher **Lire mon écran**, choisir l'application « Sam Sarr — Lecture d'écran » si Android le demande, puis accepter la boîte de dialogue système de capture. Le résultat OCR apparaît dans la conversation. Le statut indique erreur si le compagnon, le serveur local ou Tesseract est indisponible.

## Analyse d'image choisie par l'utilisateur

Le flux **Ajouter une pièce jointe → Choisir une image / Prendre une photo** reste distinct. Il valide les JPEG/PNG/WebP (8 Mo et 25 mégapixels maximum), puis appelle l'analyse Gemini configurée par le projet. Cette opération est distante et consomme le quota du fournisseur. Elle n'est jamais utilisée automatiquement comme repli de l'OCR écran. Les captures sensibles ne sont pas sauvegardées par le serveur.

La vision Gemini existante utilise `GEMINI_API_KEY` et `JARVIS_VISION_MODEL`; elle conserve le résumé texte de conversation pour les questions de suivi. La clé reste côté serveur. Aucun service payant n'est ajouté ou rendu obligatoire.

## Limites et vérification

- La compilation Android et l'exécution sur le Huawei doivent être effectuées sur un environnement équipé du SDK puis sur l'appareil ; aucun appareil Android n'est disponible dans cet environnement, donc le fonctionnement matériel n'est pas certifié ici.
- L'accès local exige que navigateur et serveur Termux soient sur le même appareil, avec l'interface en HTTP loopback. Un proxy, un nom de domaine ou une ouverture LAN sont volontairement refusés par l'application compagnon.
- Certains navigateurs peuvent bloquer le schéma personnalisé ; installer le compagnon et autoriser son ouverture est nécessaire.
- Certaines versions EMUI peuvent arrêter Termux en arrière-plan ou restreindre le retour vers le navigateur.
- Les protections de capture Android et des applications peuvent masquer leur contenu. Aucune tentative de contournement n'est réalisée.
- La reconnaissance dépend des paquets de langues Tesseract disponibles pour Termux et de la lisibilité de l'écran.
- Aucune interaction automatique avec les boutons n'est fournie.
