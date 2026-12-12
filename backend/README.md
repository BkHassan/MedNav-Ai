# MedNav AI: backend Flask

API REST du projet : authentification, missions et historique, et worker qui
exécute les missions. Le parser et le planificateur de Soufian peuvent être
branchés ; les autres services externes sont encore des mocks.

## Installation

Python 3.12, depuis la racine du dépôt (PowerShell) :

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend/requirements-dev.txt
Copy-Item .env.example .env   # puis remplacer les valeurs
```

## Base de données

MySQL 8, depuis la racine du dépôt :

```powershell
mysql -u root -p --default-character-set=utf8mb4 -e "source database/setup_dev.sql"
```

Le script crée les bases `mednav` et `mednav_test`, les tables
(`database/schema.sql`), les comptes fictifs (`database/seed.sql`) et le compte
MySQL `mednav`, dont le mot de passe est celui de `.env.example`. Ce compte ne
peut ni modifier ni supprimer les événements de mission.

Si `mednav` existe déjà, le script s'arrête. Pour repartir de zéro (toutes les
données sont perdues), exécuter d'abord `DROP DATABASE mednav;`.

| Compte fictif | Rôle |
|---|---|
| `amina.standard`, `lina.standard` | STANDARD |
| `sara.majeure`, `nora.majeure` | MAJEURE |

Mot de passe commun, pour le développement uniquement : `MedNav-dev-2026`.

Conventions :

- `USR-004` et `MIS-0001` sont calculés à partir de la clé entière `id`.
- Toutes les dates sont en UTC (`DATETIME(6)`).
- Une étape sans statut n'a pas commencé ; `navigation_status` est l'état donné par ROS (contrat D).
- Les quantités en stock restent dans Fuseki.

## Démarrage

```powershell
flask --app backend/wsgi.py run --debug
```

Dans un second terminal, lancer le worker. Sans lui, les missions restent au
statut `CREATED` :

```powershell
python backend/worker.py
```

L'interface des infirmières se lance ensuite depuis `frontend/` : voir
[frontend/README.md](../frontend/README.md).

## Missions

- **Préparation** (`Intake`, `app/orchestration.py`) : LLM, service sémantique,
  planificateur, réservation, puis `QUEUED`. Un refus ou une demande ambiguë
  donne `REJECTED` avec un `reason_code` ; une panne de service donne `FAILED`.
- **Exécution** (`Executor`, même fichier) : une seule mission à la fois.
  `COMPLETED` n'apparaît qu'après le retour confirmé à la base.
- **Échec de navigation** : `FAILED` avant le chargement, `INTERRUPTED` après ;
  `delivered` garde la réalité. Une étape sans résultat échoue après 10 minutes.
- **File en pause** : après un tel échec, aucune mission ne démarre tant que
  personne n'a vérifié le robot puis lancé :

```powershell
python backend/worker.py reset-robot
```

- **Statuts, événements et points non tranchés** : voir
  [le cycle de vie](docs/mission-lifecycle.md).
- **Un seul worker** : un verrou MySQL empêche d'en lancer deux.
- **Stock** : Flask ne modifie aucune quantité ; voir
  [la frontière proposée](docs/semantic-service.md#stock-contrat-e).

## Services externes et mocks

Chaque service est choisi par une variable d'environnement : `mock`, vide (non
connecté) ou le vrai code (`gemini`, `intelligence`, `yahya`). Les réponses
sont validées par les modèles de `app/contracts.py` ; le choix se fait dans
`app/clients.py`, les mocks sont dans `app/mocks.py`.

| Service | Variable | Méthodes | Mock |
|---|---|---|---|
| Parser LLM (Soufian) | `LLM_BACKEND` | `parse` | `MockCommandParser` |
| Service sémantique (Yahya) | `SEMANTIC_BACKEND` | `check`, `list_items` | `MockSemanticService` |
| Planificateur (Soufian) | `PLANNER_BACKEND` | `build_plan` | `MockMissionPlanner` |
| Stock (Yahya) | `SEMANTIC_BACKEND` | `reserve`, `release`, `commit` | `MockStockService` |
| ROS Bridge (Mohammed) | `NAVIGATION_BACKEND` | `send_goal`, `get_goal` | `MockNavigationBridge` |

**Les données des mocks sont fictives, coordonnées comprises.** Leurs libellés
commencent par `[FICTIF]`, leurs objectifs de navigation par `MOCK-`, et la
configuration `production` refuse tout mock. Ne jamais envoyer les poses du
mock sémantique à un vrai ROS Bridge, et ne pas réutiliser une base MySQL
remplie avec des mocks.

### Parser et planificateur de Soufian

`app/clients.py` appelle le code de `intelligence/` sans le modifier :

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
| Commande comprise | Contrat B |
| `needs_clarification`, commande hors livraison, ou JSON invalide deux fois | `REJECTED`, `NEEDS_CLARIFICATION` |
| Article ou destination de plus de 255 caractères | `FAILED`, `INVALID_RESPONSE` |
| Délai dépassé (`LLM_TIMEOUT`, 20 s par défaut, deux appels au plus) | `FAILED`, `SERVICE_TIMEOUT` |
| Gemini injoignable, clé refusée, modèle inconnu ou demande bloquée | `FAILED`, `SERVICE_UNAVAILABLE` |
| Plan différent des lieux vérifiés | `FAILED`, `INVALID_RESPONSE` |

Point à voir avec Soufian : les synonymes dépendent du LLM et du service
sémantique. Le code n'a pas de table, et le prompt demande de recopier les mots
de l'utilisatrice.

Essai avec Gemini (12 commandes françaises, ignoré par défaut). La clé est lue
dans l'environnement, sinon dans `.env` :

```powershell
$env:TEST_LLM_MODEL = "<modèle Gemini>"; pytest tests/backend/test_intelligence.py
```

### Service sémantique de Yahya

`app/clients.py` appelle aussi le code de `semantic/` sans le modifier :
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

La pose de la base du robot n'existe pas encore : le worker utilise la base
fictive des mocks, seulement avec `NAVIGATION_BACKEND=mock` (`build_home`). Un
vrai ROS Bridge ne reçoit jamais de pose inventée. Les tests de bout en bout :

```powershell
$env:FUSEKI_TEST_DATASET = "http://localhost:3030/mednav_test"; pytest tests/backend -k real_modules
```

### Scénarios disponibles avec les mocks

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

### Remplacer un mock par le vrai client

1. Écrire une classe qui a les méthodes du tableau ci-dessus.
2. Donner un délai maximal explicite à chaque appel réseau.
3. Convertir les erreurs : délai dépassé en `ServiceTimeout`, connexion
   impossible ou erreur HTTP en `ServiceUnavailable`.
4. Valider la réponse avec `read_payload(Modele, corps)`. Le planificateur
   passe en plus par `verify_plan`.
5. Ajouter la classe dans `IMPLEMENTATIONS` (`app/clients.py`), puis changer la
   variable d'environnement. Le reste de Flask ne change pas.

Ce qui manque avant d'écrire chaque client :

| Client | À obtenir |
|---|---|
| Sémantique | Branché (`yahya`). Reste la pose de la pharmacie. Voir [le contrat C et le stock](docs/semantic-service.md) |
| ROS Bridge | Le bridge lui-même : `robotics/` est vide. Voir [les points à décider](docs/ros-bridge.md) |
| Pose de la base | `contracts/locations.yaml` ; en attendant, `HOME` dans `app/mocks.py` |

Les éléments marqués `PROVISIONAL` dans le code attendent ces accords. Pour le
stock (contrat E), voir [la frontière proposée](docs/semantic-service.md#stock-contrat-e).

## API

Le contrat complet, avec son schéma JSON, est dans
[`contracts/contract-a`](../contracts/contract-a/README.md). Toutes les routes
exigent une session, sauf `login` et `logout`.

| Route | Résultat |
|---|---|
| `POST /api/auth/login` | `{"username", "password"}` ; ouvre la session et renvoie le compte |
| `GET /api/auth/me` | `user_id`, `username`, `full_name`, `role` |
| `POST /api/auth/logout` | 204 ; la session est supprimée côté serveur |
| `POST /api/missions` | `{"command"}` (300 caractères maximum) ; 201 avec `mission_id`, `status`, `requested_by`. Avec l'en-tête facultatif `Idempotency-Key`, une répétition renvoie la même mission (200) |
| `GET /api/missions?page=1&per_page=20` | Historique commun, du plus récent au plus ancien (`per_page` : 100 maximum). Filtres facultatifs et combinables : `q` (texte cherché dans la commande, l'article, la destination et l'auteur), `status`, `requested_by` (`USR-004`) |
| `GET /api/missions/MIS-0001` | Détail : statut, `is_final`, `current_step_id`, étapes ordonnées, événements, dates |
| `GET /api/inventory` | Stock en lecture seule ; 503 si `SEMANTIC_BACKEND` est vide. **Format provisoire**, à valider avec Yahya |

La session est un jeton aléatoire dans un cookie HttpOnly ; MySQL n'en garde que
l'empreinte. Le rôle est relu dans MySQL à chaque requête. React doit appeler
l'API avec `credentials: "include"` et afficher la connexion à tout code 401.
Une modification dont l'en-tête `Origin` n'est pas `FRONTEND_ORIGIN` est refusée (403).

Limite connue : le nombre d'essais de connexion n'est pas limité.

## Exemples de sortie

Relevés avec les mocks. Création d'une mission (`POST /api/missions`, 201) :

```json
{"mission_id": "MIS-0001", "requested_by": "USR-001", "status": "CREATED"}
```

Même requête avec le même `Idempotency-Key` : même corps, code 200, aucune
deuxième mission.

Détail une fois la mission finie (`GET /api/missions/MIS-0001`, extrait) :

```json
{
  "mission_id": "MIS-0001",
  "status": "COMPLETED",
  "is_final": true,
  "delivered": true,
  "reason_code": null,
  "item_id": "kit_pansement",
  "dropoff_zone_id": "salle_204",
  "steps": [
    {"step_id": "STEP-01", "type": "NAVIGATE_PICKUP", "zone_id": "stock", "status": "SUCCEEDED"},
    {"step_id": "STEP-05", "type": "NAVIGATE_HOME", "zone_id": "base_robot", "status": "SUCCEEDED"}
  ]
}
```

Médicament demandé par une infirmière standard : `"status": "REJECTED"`,
`"reason_code": "NOT_ALLOWED"`, `"steps": []`. Requête venue d'une autre origine :

```json
{"error": {"code": "FORBIDDEN_ORIGIN", "message": "Request sent from an unknown origin."}}
```

## Configuration

| Variable | Rôle |
|---|---|
| `APP_ENV` | `development` (par défaut) ou `production` ; les tests utilisent `testing` |
| `SECRET_KEY` | Signature des sessions : une longue valeur aléatoire |
| `DATABASE_URL` | Connexion MySQL |
| `FRONTEND_ORIGIN` | Seule origine autorisée par CORS, avec cookies |
| `LLM_BACKEND`, `SEMANTIC_BACKEND`, `PLANNER_BACKEND`, `NAVIGATION_BACKEND` | `mock`, vide, ou `gemini` (LLM), `yahya` (sémantique) et `intelligence` (planificateur) ; voir [Services externes](#services-externes-et-mocks) |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Clé et modèle Gemini, obligatoires avec `LLM_BACKEND=gemini` ; la clé reste dans `.env` |
| `LLM_TIMEOUT` | Secondes par appel à Gemini, 20 par défaut |
| `TEST_DATABASE_URL` | Facultative : base MySQL des tests |

Une session dure 8 heures. En production, le cookie de session n'est envoyé
qu'en HTTPS et les mocks sont refusés.

## Erreurs

Toutes les erreurs HTTP ont la même forme :

```json
{"error": {"code": "NOT_FOUND", "message": "..."}}
```

## Tests

```powershell
pytest
```

Sans MySQL, les tests de l'API et des missions utilisent SQLite en mémoire : ils
vérifient la logique, pas `schema.sql` ni les verrous.

Les tests de persistance ne s'exécutent que si `TEST_DATABASE_URL` est défini
(dans l'environnement ou dans `.env`) ; sinon, pytest les ignore. Ils
reconstruisent la base indiquée, dont le nom doit finir par `_test`.

`tests/backend/test_contract_a.py` compare chaque réponse de l'API au schéma
[`contracts/contract-a/schema.json`](../contracts/contract-a/schema.json).
