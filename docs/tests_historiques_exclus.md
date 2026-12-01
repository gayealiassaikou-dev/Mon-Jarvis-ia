# Tests historiques et fichiers exclus de la collecte pytest

Ce document fixe le statut des fichiers de test qui ne font plus partie de la
collecte normale (`testpaths = tests` dans `pytest.ini`) mais qui sont
**conserves** dans le depot. Aucun fichier n'a ete deplace ni supprime.

## Pourquoi une liste blanche de collecte

Plusieurs repertoires contiennent des copies historiques ou des scripts
manuels portant les memes noms de modules que les tests actifs
(`test_bout_en_bout_outils.py`, `test_routeur_double_execution.py`,
`test_routeur_lecture_seule.py`). Python ne peut pas charger deux modules du
meme nom dans une meme execution : la collecte echouait avec
`import file mismatch`. Certains scripts executes a l'import declenchaient en
plus des appels reseau (routeur reel, test de charge Velixir).

La collecte est donc limitee a `tests/`, via `testpaths` et `norecursedirs`.
Les repertoires ci-dessous restent sur le disque et restent consultables.

## Statut des fichiers

| Fichier | Statut | Raison de l'exclusion |
| --- | --- | --- |
| `archive/legacy_20261115/test_orchestrator.py` | Historique, archive | Importe `core.orchestrator`, module supprime du code actif (`ModuleNotFoundError`). |
| `archive/legacy_20261115/test_orchestrator_execution.py` | Historique, archive | Meme dependance a `core.orchestrator` disparu. |
| `backups/isolation_http_20261108_124613/test_bout_en_bout_outils.py` | Sauvegarde | Copie d'une version anterieure de `tests/test_bout_en_bout_outils.py`; conflit de nom de module. |
| `backups/isolation_http_20261108_124613/ai_engine.py` | Sauvegarde | Ancienne version monolithique du moteur, importee par erreur via `sys.path` dans l'ancien `tests/test_routeur.py`. |
| `memory/sauvegardes_tests_routeur/test_routeur_double_execution.py` | Sauvegarde (donnees memoire) | Copie de sauvegarde; conflit de nom avec le test actif. Ne jamais modifier. |
| `memory/sauvegardes_tests_routeur/test_routeur_lecture_seule.py` | Sauvegarde (donnees memoire) | Copie de sauvegarde; conflit de nom avec le test actif. Ne jamais modifier. |
| `scripts/test_charge_velixir.py` | Script manuel | Test de charge reseau sur une URL externe ; importable sans effet de bord depuis la correction (`principal()`), mais pas un test unitaire. |
| `scripts/legacy/connecter_routeur.py` | Script manuel | Outil de reecriture de source, pas un test. |
| `scripts/legacy/mode_vocal.py` | Script manuel | Test vocal interactif (micro), pas un test automatise. |
| `core/test_router_local.py` | Script manuel | Lance un vrai appel au routeur IA a l'import. |
| `core/test_voice.py` | Script manuel | Ouvre le microphone et transcrit a l'import. |
| `.patches/avant_correction_imports_*/core/test_*.py` | Sauvegardes de patchs | Repertoire de patches (deja ignore par pytest car prefixe d'un point). |

## Fichier `scripts/legacy/test_assemblyai.py`

Ce fichier **n'existe pas** dans le depot et n'a jamais ete suivi par Git
(`git log -- scripts/legacy/test_assemblyai.py` est vide). L'erreur de collecte
reelle rencontree etait celle de `scripts/test_charge_velixir.py`
(`ValueError: invalid literal for int() with base 10: '-q'`), desormais
corrigee. Aucun test AssemblyAI actif ne depend d'un fichier audio externe :
les tests vocaux automatises (`tests/test_normalisation_stt.py`) utilisent des
mocks, et la transcription AssemblyAI de `core/voice_manager.py` reste
reservee a l'usage reel.

## Retour a l'execution manuelle

Un fichier archive peut toujours etre execute explicitement, par exemple :

```bash
python -m pytest archive/legacy_20261115/test_orchestrator.py
```

Il echouera tant que `core.orchestrator` n'existe pas : c'est le constat
documente, pas une regression.
