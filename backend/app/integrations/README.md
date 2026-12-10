# Services externes et mocks

Flask ne dépend que des interfaces de ce dossier. Chaque service est choisi par
une variable d'environnement : `mock`, vide (non connecté) ou, pour le parser et
le planificateur, le vrai code de Soufian.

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

## Parser et planificateur de Soufian

`intelligence.py` appelle le code de `intelligence/` sans le modifier :

```
LLM_BACKEND=gemini
GEMINI_API_KEY=<clé, seulement dans .env>
GEMINI_MODEL=<modèle Gemini, par exemple celui de .env>
LLM_TIMEOUT=20
PLANNER_BACKEND=intelligence
```

Le parser passe par `GeminiClient` de `intelligence/llm_clients.py`. La clé
part dans l'en-tête `x-goog-api-key`, jamais dans l'URL ni dans les journaux.

| Réponse du code de Soufian | Côté Flask |
|---|---|
| Commande comprise | Contrat B, sans `clarification_question` (absent du contrat) |
| `needs_clarification`, ou JSON invalide deux fois | `REJECTED`, `NEEDS_CLARIFICATION` |
| `intent: "unsupported"` (absent du contrat) | Traité comme une demande à clarifier |
| Article ou destination de plus de 255 caractères | `FAILED`, `INVALID_RESPONSE` |
| Délai dépassé (`LLM_TIMEOUT`, 20 s par défaut, deux appels au plus) | `FAILED`, `SERVICE_TIMEOUT` |
| Gemini injoignable, clé refusée, modèle inconnu ou demande bloquée | `FAILED`, `SERVICE_UNAVAILABLE` |
| Plan différent des lieux vérifiés | `FAILED`, `INVALID_RESPONSE` |

Points à voir avec Soufian :

1. `clarification_question` et `unsupported` : les ajouter au contrat B, ou les
   retirer du parser ? En attendant, la question du LLM n'est pas affichée.
2. `AnthropicClient` n'est pas proposé. Avec le SDK 2.16.0, `temperature`
   provoque un `TypeError`, que `parse_command` prend pour un JSON invalide :
   chaque commande devient « ambiguë ». De plus, `content[0].text` suppose que
   le premier bloc est du texte, ce qui est faux si le modèle réfléchit d'abord.
   Une fois corrigé, il s'ajoute dans `IMPLEMENTATIONS` (`services.py`).
3. Les synonymes dépendent du LLM et du service sémantique : le code n'a pas de
   table, et le prompt demande de recopier les mots de l'utilisatrice.
4. `ParsedCommand` de `schemas.py` n'est pas strict : `"false"` y devient `false`.
5. `README.md` et `requirements.txt` de `intelligence/` sont vides. Les exemples,
   les tests et la comparaison de LLM (CdC §8.2) manquent.

Essai avec Gemini (12 commandes françaises, ignoré par défaut). La clé est lue
dans l'environnement, sinon dans `.env` :

```powershell
$env:TEST_LLM_MODEL = "<modèle Gemini>"; pytest tests/backend/test_intelligence.py
```

## Service sémantique de Yahya

`semantic_client.py` appelle le code de `semantic/` sans le modifier :
`semantic_service.resolve_request` pour le contrat C, `stock_service.py` pour le
stock et l'inventaire. Fuseki doit tourner (voir `semantic/FUSEKI.md`).

```
SEMANTIC_BACKEND=yahya
```

| Côté Flask | Envoyé ou reçu |
|---|---|
| Requête (`contracts/semantic_request.schema.json`) | article, destination (`""` si absente), `user_id` et rôle de la session, `quantity: 1` |
| Réponse acceptée ou refusée | Contrat C, validé comme les autres réponses |
| Lieu sans pose (`DESTINATION_NOT_FOUND`, `POSE_NOT_FOUND`…) | `REJECTED`, avec son code, sans planification |
| Fuseki injoignable | `FAILED`, `SERVICE_UNAVAILABLE` |
| Pas de réponse en 10 s | `FAILED`, `SERVICE_TIMEOUT` |

Le worker refuse encore de démarrer avec `yahya` : la pose de la base du robot
n'existe pas (`build_home`). Les tests de bout en bout s'en passent :

```powershell
$env:FUSEKI_TEST_DATASET = "http://localhost:3030/mednav_test"; pytest tests/backend -k real_modules
```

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
| Sémantique | Branché (`yahya`). Reste la pose de la pharmacie. Voir [ce qui manque](../../docs/semantic-service.md) |
| ROS Bridge | Le bridge lui-même : `robotics/` est vide. Voir [les points à décider](../../docs/ros-bridge.md) |
| Pose de la base | `contracts/locations.yaml` ; en attendant, `HOME` dans `mocks.py` |

Les éléments marqués `PROVISIONAL` dans le code attendent ces accords. Pour le
stock (contrat E), voir [la frontière proposée](../../docs/semantic-service.md#stock-contrat-e).
