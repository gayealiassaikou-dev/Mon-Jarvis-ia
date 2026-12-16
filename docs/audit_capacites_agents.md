# Audit des capacités réellement exécutables des agents

État vérifié dans `core/agent_permissions.py`, `core/tools_schema.py` et
`core/tools.py`. Les nombres ci-dessous sont calculés à partir de
l'intersection permissions × fonctions du registre (mémoire comprise). Ils
décrivent des droits, pas des exécutions garanties. L'outil
`lister_capacites_agents` recalcule l'état courant.

| Agent | Outils autorisés et exécutables | Rôle effectif |
|---|---:|---|
| 00_directeur_ia | 54 | Décision et orchestration; tous les outils sous garde centrale |
| 01_developpeur | 28 | Fichiers, Python, Git local lecture seule et GitHub |
| 02_designer | 4 | Fichiers et génération de site; aucune intégration graphique externe |
| 03_recherche | 12 | Recherche Web, lecture locale et consultation GitHub |
| 04_business | 6 | Recherche Web, opportunités et données de projets |
| 05_architecte_ia | 15 | Analyse locale, documentation et lecture Git/GitHub |
| 06_memoire_ia | 5 | Fichiers et mémoire persistante |
| 07_automatisation_ia | 19 | Outils de projet et écritures locales/GitHub autorisées |
| 08_testeur_ia | 11 | Tests Python/Node, diagnostic et lecture Git |
| 09_securite_ia | 6 | Analyse locale en lecture seule et Git en lecture seule |
| 10_assistant_vocal_ia | 11 | Musique et fonctions Android/Termux exposées |
| 11_gestionnaire_outils_ia | 10 | Outils de consultation et inventaire des capacités |
| 12_documentation_ia | 6 | Lecture locale, analyse et génération de documentation |

## Exécution et coordination

`AgentManager` charge les treize profils Markdown; il n'instancie pas treize
exécutables indépendants. `DecisionEngine` choisit un profil et filtre ses
outils par `PERMISSIONS_AGENTS`. `AIEngine._executer_outil` applique ensuite
la disponibilité, les permissions, la validation d'arguments, l'exécution et
la vérification. `Autonomie` et `equipe_agents` attribuent et contrôlent des
sous-tâches; les profils d'agent restent des instructions de rôle, et les
résultats ne valent pas preuve sans preuve d'outil.

Les noms ChatGPT, Claude, VS Code, Canva, Penpot, Lovable, Hermes et autres
services présents dans d'anciennes descriptions ne sont pas des outils
exécutables par Jarvis en l'absence d'un adaptateur dans le registre. Les
profils Directeur et Gestionnaire des Outils ont été corrigés pour ne plus
les présenter comme intégrations disponibles.

## Sources et preuves

Les entrées d'outil portent une origine (`local`, `github`, `internet`,
`memoire` ou `execution_outil`) en plus du statut d'exécution et de
vérification. Une lecture réussie prouve que l'outil a retourné son résultat;
les actions d'écriture restent soumises aux vérificateurs dédiés. Une valeur
de mémoire ne prouve pas une consultation externe récente.
