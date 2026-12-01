# Phase 2 — décisions humaines à prendre (analyse en lecture seule)

Date : 1er décembre 2026. Aucune donnée n'a été modifiée : toutes les constats
ci-dessous viennent d'une lecture seule de l'espace de travail et de la base
d'index de mémoire.

## 1. Les 53 éléments « a_verifier »

**Constat : le matériau est absent de cet espace de travail.**

- `grep -ril "a_verifier"` sur tout le dépôt (hors `.git`) ne renvoie aucun
  élément de mémoire : les seules occurrences sont du code (`core/tool_guard`,
  `core/tools_fichiers`, etc.), jamais des souvenirs.
- `memory/memory_en_ligne.json` contient 21 éléments au total :
  `souvenirs 0`, `notes 0`, `projets 9`, `decisions 1`, `preferences 6`,
  `connaissances 4`, `erreurs 1`, `historique 0`. Aucun d'eux ne porte de
  marqueur de vérification.
- `memory/memory.json` (le fichier lu par `MemoryManager`) **n'existe pas**
  dans cet espace de travail.

**Recommandation** : je ne peux pas qualifier ces 53 éléments sans les avoir.
Pour que la décision soit possible, il faut fournir le fichier qui les contient
(export de la mémoire réelle ou de Supabase) dans un emplacement de lecture
hors `data/` et `memory/`, par exemple `docs/donnees/`. Je produirai alors un
tableau « élément / source / date / ce qu'il faudrait vérifier / fiabilité
proposée » sans rien écrire dans la mémoire.

## 2. Le candidat de restauration `CANDIDAT_V2.1.json` (183 échanges)

**Constat : le fichier est absent de cet espace de travail.**

- `find` sur tout le dépôt ne trouve aucun fichier `CANDIDAT*` ; le nom
  n'apparaît que dans la demande, jamais dans le code ni les données.

**Point de vigilance mesuré** : l'index de recherche
`memory/memory_index.db` contient **219 échanges** indexés, alors que le
candidat annoncé en contient 183. Il y a donc un écart de 36 échanges entre ce
qui est indexé ici et ce que le candidat prétend restaurer.

Conséquence concrète : restaurer un fichier de 183 échanges à la place d'une
mémoire qui en indexe 219 **ferait perdre 36 échanges** si l'index n'est pas
sauvegardé puis réconcilié. La protection actuelle de `MemoryManager` refuse
d'ailleurs de créer une mémoire vide quand l'index n'est pas vide
(`ETAT_ABSENT_INDEX_NON_VIDE`), précisément pour éviter ce type de perte.

**Recommandation, dans cet ordre :**

1. Ne rien restaurer pour l'instant : ni `memory.json`, ni le candidat.
2. Faire produire un export de contrôle (identifiants + dates + 80 premiers
   caractères) du candidat, et le comparer aux 219 lignes de l'index.
3. Décider explicitement de la cible : conserver les 219, ou fusionner
   183 + index avec dédoublonnage sur (question, réponse, date).
4. Exécuter la restauration avec une sauvegarde préalable de `memory/` et un
   mode lecture seule jusqu'à validation.

Je peux préparer les scripts de comparaison et de fusion à ta demande, mais
aucune écriture ne sera faite sans ton accord explicite.

## 3. Ce qui a été décidé sans toi (à confirmer)

Ces points sont des choix techniques que j'ai tranchés pour livrer la phase 2 ;
ils ne touchent aucune donnée réelle :

- les souvenirs qualifiés vivent dans `memory/memoire_qualifiee.json`
  (nouveau fichier, jamais créé tant qu'aucun souvenir n'est ajouté) ;
- un souvenir marqué `prive` n'est transmis qu'à l'agent mémoire
  (`06_memoire_ia`) ;
- une contradiction ne supprime rien : les deux souvenirs restent, et
  `resoudre_contradiction` marque l'ancien `obsolete` avec le lien
  `remplace_par`.
