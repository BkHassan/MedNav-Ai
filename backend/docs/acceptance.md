# Recette du backend (CdC §7 à §11)

Revue du 3 décembre 2026, branche `feat/backend-foundation`.

**Le backend n'est pas recevable aujourd'hui.** La logique de Flask est
vérifiée, mais aucun scénario T-01 à T-10 n'a été exécuté avec MySQL et les
vrais services. Le service sémantique et le ROS Bridge n'existent pas encore,
et MySQL n'est pas configuré sur la machine de revue.

## 1. Résultats des tests

| Exécution | Réussis | Échoués | Ignorés |
|---|---|---|---|
| `pytest` (SQLite en mémoire, services simulés) | 280 | 0 | 40 |
| `ACCEPTANCE_DRY_RUN=1 pytest` (contrôle des scénarios, avec mocks) | 293 | 0 | 27 |

Les 40 tests ignorés :

| Nombre | Raison | Ce qui reste non vérifié |
|---|---|---|
| 15 | `TEST_DATABASE_URL` absent | `schema.sql`, contraintes, journal en ajout seul, verrou du worker |
| 13 | Recette T-01 à T-10 : MySQL et vrais services absents | Toute la recette |
| 12 | `TEST_LLM_MODEL` absent | 12 commandes françaises avec un vrai LLM |

La simulation (`ACCEPTANCE_DRY_RUN`) vérifie seulement que les scénarios sont
justes. Elle a d'ailleurs trouvé un défaut, corrigé (D-01). **Ce n'est pas une
recette.**

## 2. Traçabilité

Statuts :

- **Logique** : vérifié par les tests automatiques, sur SQLite avec les services simulés.
- **MySQL** : écrit, mais exige MySQL.
- **Bloqué** : il manque une dépendance d'un autre membre ou une décision.

Fichiers : `test_acceptance.py` (A), `test_orchestration.py` (O),
`test_auth_api.py` (Au), `test_guards.py` (G), `test_missions_api.py` (M),
`test_persistence.py` (P), `test_integrations.py` (I),
`test_intelligence.py` (In), `test_lifecycle.py` (L), `test_app.py` (Ap).

### Scénarios de bout en bout (§11.2)

| Test | Résultat attendu | Test automatique | Statut |
|---|---|---|---|
| T-01 | Stock, salle 204, base ; `COMPLETED` | A `test_t01_…` ; O `test_full_delivery` | Logique ; recette bloquée |
| T-02 | `REJECTED`, aucun déplacement, raison et auteur | A `test_t02_…` ; O `test_refusal_moves_nothing_and_reserves_nothing` | Logique ; recette bloquée |
| T-03 | Majeure : autorisée, livrée, retour | A `test_t03_…` ; O `test_senior_nurse_receives_the_restricted_item` | Logique ; recette bloquée |
| T-04 | Rejet explicite avant départ | A `test_t04_…` (commande à fournir) | Logique ; bloqué : aucun article à stock nul dans `data.ttl` |
| T-05 | Clarification ou rejet sûr, sans coordonnées | A `test_t05_…` (3 cas) ; In `test_intake_with_the_real_parser_and_planner` | Logique ; recette bloquée |
| T-06 | 2ᵉ mission `QUEUED`, jamais deux trajets | A `test_t06_…` ; O `test_second_mission_waits_for_the_first` | Logique ; recette bloquée |
| T-07 | `FAILED`/`INTERRUPTED`, ni succès ni décrément | A `test_t07_…` ; O `test_navigation_failure_keeps_the_real_state` | Logique ; manuel avec Gazebo (§6) |
| T-08 | Les deux infirmières voient auteur, date, détail, statut | A `test_t08_…` ; M `test_history_is_shared_between_accounts_and_paginated` | Logique ; recette MySQL |
| T-09 | Session expirée : création refusée | A `test_t09_…` ; Au `test_expired_session_is_refused_then_login_works_again` | Logique ; recette MySQL |
| T-10 | Incident visible, pas de `COMPLETED` | A `test_t10_…` ; O `test_queue_waits_for_a_reset_after_a_failure` | Logique ; manuel avec Gazebo (§6) |

### Points de la revue et exigences F-01 à F-10

| # | Point (exigence) | Tests principaux | Statut |
|---|---|---|---|
| 1 | Authentification et session (F-01) | Au (7 tests), G `test_every_route_is_private_unless_listed` | Logique ; stockage MySQL non vérifié |
| 2 | STANDARD / MAJEURE côté serveur (F-02) | O `test_refusal_…`, `test_senior_nurse_…` ; Au `test_account_changes_apply_to_open_sessions` | Logique ; la politique réelle dépend du service de Yahya (bloqué) |
| 3 | Création et historique commun paginé (F-03, F-04) | M, P `test_history_is_shared_paginated_and_newest_first` | Logique ; MySQL non vérifié. Recherche et filtres : M `test_history_search_…`, `test_history_filters_…` (D-04 corrigé) |
| 4 | Auteur et horodatage UTC | P `test_mission_is_persisted_with_author_and_utc_timestamp`, Au | MySQL |
| 5 | Validation LLM et ambiguïté (F-06) | I (contrat B), In (36 tests) | Logique ; vrai LLM non essayé |
| 6 | Permissions et stock sémantiques | I (contrat C) | Bloqué : `service.py` absent ([semantic-service.md](semantic-service.md)) |
| 7 | Aucun déplacement après un refus (F-06) | O `test_refusal_…`, `test_service_error_fails_safely_…` | Logique |
| 8 | Planification déterministe depuis des poses vérifiées | I `test_plan_with_an_unverified_place_is_refused`, In `test_plan_is_pickup_dropoff_home_and_reproducible` | Logique ; pose de la base fictive (D-02) |
| 9 | Un seul robot, file séquentielle (F-07) | O `test_second_mission_waits_for_the_first`, P `test_only_one_worker_can_run` | Logique ; verrou MySQL non vérifié |
| 10 | ROS Bridge et statuts d'action | I (contrat D), L, O `test_goal_of_another_mission_…` | Bloqué : bridge absent ([ros-bridge.md](ros-bridge.md)) |
| 11 | Réservation idempotente, pas de double décrément (F-10) | O `test_delivery_is_decremented_once_…`, `test_last_unit_is_reserved_once`, `test_crash_after_the_reservation_…` | Logique avec le mock ; bloqué : opérations non acceptées par Yahya |
| 12 | `COMPLETED` après retour confirmé (F-08) | O `test_completed_only_after_the_return_is_confirmed`, L `test_completed_needs_delivery_and_return` | Logique |
| 13 | Échec, interruption, délai (F-09) | O `test_navigation_failure_…`, `test_navigation_without_result_ends_in_timeout` | Logique |
| 14 | Journal et historique cohérents | L, O `test_events_name_who_caused_them`, P `test_events_are_append_only` | Logique ; ajout seul MySQL non vérifié |
| 15 | Erreurs et contrat A | Ap, G, M `test_creation_returns_the_official_response` | Logique |
| — | Notification fin ou échec (F-05) | `is_final` dans l'API ; `tests/frontend/mission.test.jsx` | Logique (React avec Flask simulé) |

## 3. Défauts

| # | Gravité | Défaut | État |
|---|---|---|---|
| D-01 | Moyenne | Après un échec ou un délai de navigation, l'événement d'incident mettait l'étape dans `message` au lieu de `step_id` | **Corrigé** (`transition(..., step_id=)`) ; détecté par T-10 |
| D-02 | Bloquante | La pose de la base est fictive : `build_home` refuse tout service sémantique réel, donc le worker ne peut pas démarrer en réel | Ouvert : attend `contracts/locations.yaml` (Nizar, Yahya, Mohammed) |
| D-03 | Bloquante | Pas de client réel pour le service sémantique, le stock et le ROS Bridge : la production refuse les mocks | Ouvert : services absents du dépôt |
| D-04 | Moyenne | Historique sans recherche ni filtres côté API (CdC §8.1, point 3) : avec la pagination, React ne peut pas filtrer tout l'historique | **Corrigé** : `q`, `status`, `requested_by` (contrat A 1.1) |
| D-05 | Moyenne | `AnthropicClient` de Soufian inutilisable (voir [README des intégrations](../app/integrations/README.md)) | Ouvert : Soufian |
| D-06 | Faible | Les codes `reason_code` et les opérations de stock sont provisoires | Ouvert : équipe |

## 4. Sécurité et fiabilité

| Gravité | Constat | Recommandation |
|---|---|---|
| Moyenne | Aucune limite d'essais de connexion | Limiter par compte et par adresse IP, par exemple avec un compteur dans MySQL |
| Moyenne | Seules les dépendances directes sont figées : Werkzeug ou urllib3 peuvent changer d'une installation à l'autre | Ajouter un fichier de verrouillage (`pip freeze` ou pip-tools) |
| Faible | `/api/health` ne vérifie ni MySQL ni le worker | Ajouter une route de disponibilité séparée |
| Faible | Le compte MySQL `mednav` a `UPDATE` sur `users`, que l'application n'utilise pas | Retirer ce droit |
| Faible | Les sessions expirées d'un compte ne sont supprimées qu'à sa prochaine connexion | Nettoyage périodique par le worker |
| Info | Le contrat D n'a pas d'annulation : un robot hors délai peut encore rouler | Point 9 de [ros-bridge.md](ros-bridge.md) |

Points vérifiés sans défaut :

- **Comptes** : mots de passe en scrypt salé ; jeton de session aléatoire, dont MySQL ne garde que l'empreinte.
- **Cookie** : HttpOnly, SameSite=Lax, Secure en production. Le contrôle de l'en-tête `Origin` protège contre le CSRF.
- **Droits** : rôle relu dans MySQL à chaque requête. Les champs inconnus (rôle, `user_id`) sont refusés.
- **Erreurs et journaux** : réponses d'erreur sans détail interne. Journaux JSON sans corps de requête ni paramètres d'URL.
- **Secrets** : `.env` exclu de Git. La production exige un `SECRET_KEY` de 32 caractères et refuse les mocks.
- **Dépendances** : `pip-audit` ne signale aucune vulnérabilité connue (3 décembre 2026).

## 5. Démonstration du backend

Avec les services simulés, depuis la racine du dépôt (PowerShell) :

```powershell
python -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r backend/requirements-dev.txt
mysql -u root -p --default-character-set=utf8mb4 -e "source database/setup_dev.sql"
Copy-Item .env.example .env      # puis remplacer SECRET_KEY
pytest                           # avec TEST_DATABASE_URL : les tests MySQL s'exécutent
flask --app backend/wsgi.py run --debug     # terminal 1
python backend/worker.py                    # terminal 2
```

Puis, dans un troisième terminal :

```powershell
$s = New-Object Microsoft.PowerShell.Commands.WebRequestSession
Invoke-RestMethod http://localhost:5000/api/auth/login -Method Post -WebSession $s -ContentType application/json -Body '{"username":"amina.standard","password":"MedNav-dev-2026"}'
Invoke-RestMethod http://localhost:5000/api/missions -Method Post -WebSession $s -ContentType application/json -Body '{"command":"Apporte un kit de pansement à la salle 204"}'
Invoke-RestMethod http://localhost:5000/api/missions/MIS-0001 -WebSession $s
```

Le worker avance d'une étape par seconde : la mission atteint `COMPLETED` en
moins de 30 secondes. Les autres
cas sont dans le [README des intégrations](../app/integrations/README.md).

## 6. Recette réelle

Une fois les services réels branchés et une base `mednav_test` disponible :

```powershell
$env:TEST_DATABASE_URL = "mysql+pymysql://mednav:<mot de passe>@localhost:3306/mednav_test?charset=utf8mb4"
$env:LLM_BACKEND = "ollama"; $env:LLM_MODEL = "<modèle>"; $env:PLANNER_BACKEND = "intelligence"
$env:SEMANTIC_BACKEND = "<client réel>"; $env:NAVIGATION_BACKEND = "<client réel>"
$env:ACCEPTANCE_OUT_OF_STOCK_COMMAND = "<demande d'un article à stock nul>"
pytest tests/backend/test_acceptance.py -rs
```

Le délai par scénario vaut 15 minutes (`ACCEPTANCE_TIMEOUT_MINUTES`).

T-07 et T-10 se font à la main : provoquer, dans Gazebo, l'échec de
l'étape visée pendant le trajet (`STEP-01` ou `STEP-03` pour T-07, `STEP-05`
pour T-10). La méthode est à fixer avec Mohammed et Nizar. Vérifier ensuite
dans `GET /api/missions/<id>` les mêmes points que les tests `test_t07_…` et
`test_t10_…`, puis lancer `python backend/worker.py reset-robot`.
