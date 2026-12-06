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

`GET http://localhost:5000/api/health` renvoie `{"status": "ok"}`. Cette route
indique que Flask répond ; elle ne teste ni MySQL ni les autres services.

Dans un second terminal, lancer le worker. Sans lui, les missions restent au
statut `CREATED` :

```powershell
python backend/worker.py
```

L'interface des infirmières se lance ensuite depuis `frontend/` : voir
[frontend/README.md](../frontend/README.md).

## Missions

- **Préparation** (`app/orchestration/intake.py`) : LLM, service sémantique,
  planificateur, réservation, puis `QUEUED`. Un refus ou une demande ambiguë
  donne `REJECTED` avec un `reason_code` ; une panne de service donne `FAILED`.
- **Exécution** (`app/orchestration/executor.py`) : une seule mission à la fois.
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
  [la frontière proposée](docs/stock-boundary.md).

## API

Le contrat complet, avec son schéma JSON, est dans
[`contracts/contract-a`](../contracts/contract-a/README.md). Toutes les routes
exigent une session, sauf `health`, `login` et `logout`.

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
| `SECRET_KEY` | Signature des sessions ; 32 caractères minimum en production |
| `DATABASE_URL` | Connexion MySQL |
| `FRONTEND_ORIGIN` | Seule origine autorisée par CORS, avec cookies |
| `SESSION_HOURS` | Facultative : durée de session en heures (8 par défaut) |
| `LLM_BACKEND`, `SEMANTIC_BACKEND`, `PLANNER_BACKEND`, `NAVIGATION_BACKEND` | `mock`, vide, ou `ollama` (LLM) et `intelligence` (planificateur) ; voir [Services externes](app/integrations/README.md) |
| `LLM_MODEL` | Modèle Ollama, obligatoire avec `LLM_BACKEND=ollama` |
| `TEST_DATABASE_URL` | Facultative : base MySQL des tests |

En production, le cookie de session n'est envoyé qu'en HTTPS.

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
