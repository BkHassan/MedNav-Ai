# Services externes et mocks

Flask ne dépend que des interfaces de ce dossier. Chaque service est choisi par
une variable d'environnement : `mock`, ou vide (non connecté).

| Service | Variable | Interface | Mock |
|---|---|---|---|
| Parser LLM (Soufian) | `LLM_BACKEND` | `llm.py` : `parse` | `MockCommandParser` |
| Service sémantique (Yahya) | `SEMANTIC_BACKEND` | `semantic.py` : `check`, `list_items` | `MockSemanticService` |
| Planificateur (Soufian) | `PLANNER_BACKEND` | `planner.py` : `build_plan` | `MockMissionPlanner` |
| Stock (Yahya) | `SEMANTIC_BACKEND` | `stock.py` : `reserve`, `release`, `commit` | `MockStockService` |
| ROS Bridge (Mohammed) | `NAVIGATION_BACKEND` | `navigation.py` : `send_goal`, `get_goal` | `MockNavigationBridge` |

**Les données des mocks sont fictives, coordonnées comprises.** Leurs libellés
commencent par `[FICTIF]`, leurs objectifs de navigation par `MOCK-`, et la
configuration `production` refuse tout mock. Ne jamais envoyer les poses du
mock sémantique à un vrai ROS Bridge, et ne pas réutiliser une base MySQL
remplie avec des mocks.

## Scénarios disponibles avec les mocks

| Scénario | Comment l'obtenir |
|---|---|
| Livraison acceptée | « Apporte un kit de pansement à la salle 204 » |
| Ambiguïté | « Apporte ça à la salle 204 » |
| Refus d'autorisation | Compte STANDARD : « Apporte un médicament de démonstration à la salle 204 » |
| Stock épuisé | « Apporte des gants à la salle 204 » |
| Lieu inconnu | « Apporte un kit de pansement à la salle 999 » |
| Échec ou annulation de navigation | `bridge.script("STEP-01", NavigationStatus.FAILED)` |
| Délai dépassé | `mock.reply_with(ServiceTimeout())` ou `bridge.fail_next_send(ServiceTimeout())` |
| Réponse invalide | `mock.reply_with({...})` ou `mock.reply_with("texte")` |

Le mock de navigation n'a pas d'horloge : chaque appel à `get_goal` renvoie
l'état suivant. Les tests contrôlent donc la progression sans `sleep`.

## Remplacer un mock par le vrai client

1. Écrire une classe qui respecte l'interface du service.
2. Donner un délai maximal explicite à chaque appel réseau.
3. Convertir les erreurs : délai dépassé en `ServiceTimeout`, connexion
   impossible ou erreur HTTP en `ServiceUnavailable`.
4. Valider la réponse avec `read_payload(Modele, corps)`. Le planificateur
   passe en plus par `verify_plan`.
5. Ajouter la classe dans `IMPLEMENTATIONS` (`services.py`), puis changer la
   variable d'environnement. Le reste de Flask ne change pas.

Ce qui manque avant d'écrire chaque client :

| Client | À obtenir |
|---|---|
| LLM | Imports relatifs dans `intelligence/`. Accord sur `clarification_question` et `intent: "unsupported"`, absents du contrat B et donc refusés ici |
| Planificateur | Mêmes imports. Sa sortie (`PlanResult`) doit entrer dans `contracts/` |
| Sémantique | Format de la requête, transport (HTTP ou Python), liste d'inventaire, codes `reason_code`, sens de `quantity` |
| ROS Bridge | Suivi d'un objectif, noms des champs de réponse, authentification de service, comportement en cas d'objectif répété |
| Pose de la base | `contracts/locations.yaml` ; en attendant, `HOME` dans `mocks.py` |

Les éléments marqués `PROVISIONAL` dans le code attendent ces accords. Pour le
stock (contrat E), voir [la frontière proposée](../../docs/stock-boundary.md).
