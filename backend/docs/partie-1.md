# Partie 1 (Hassan) : état de la livraison

Référence : CdC v1.0, §8.1. Démarche suivie : analyse → contrat → réalisation →
tests → livraison. Une case cochée a une preuve exécutable ou visible.

## Travail attendu (§8.1)

| # | Attendu | Preuve | État |
|---|---|---|---|
| 1 | Page de connexion ; session conservée ; rôle STANDARD / MAJEURE | `frontend/src/pages/LoginPage.jsx`, `tests/frontend/auth.test.jsx`, `tests/backend/test_auth_api.py`, capture 01 | Fait |
| 2 | Dashboard mobile : zone de texte, envoi, progression des étapes, notifications de succès, de refus et d'échec | `DashboardPage.jsx` (tableau des demandes du jour, `GET /api/missions?since=&until=`), `MissionPage.jsx`, `tests/frontend/dashboard.test.jsx`, `mission.test.jsx`, captures 02 à 05 | Fait |
| 3 | Historique commun : auteur, article, destination, statut, date, recherche et filtres | `HistoryPage.jsx`, `GET /api/missions?q=&status=&requested_by=`, `tests/frontend/history.test.jsx`, `test_missions_api.py`, captures 06 et 07 | Fait |
| 4 | Flask : routes, validations, MySQL, journal, file, orchestration | `backend/app/`, 313 tests dans `tests/backend/`, dont les tests MySQL | Fait ; vérifié sur MySQL |
| 5 | Mocks du LLM, du service sémantique et de la navigation | `backend/app/mocks.py` | Fait |
| 6 | Script SQL et comptes fictifs, aucun mot de passe en clair | `database/schema.sql`, `seed.sql` (empreintes scrypt) | Fait |

## Livrables (§8.1)

| Livrable | Emplacement |
|---|---|
| `frontend/` | React 19 + Vite, [README](../../frontend/README.md) |
| `backend/` | Flask, [README](../README.md) |
| `database/schema.sql` | Schéma MySQL 8, plus `seed.sql` et `setup_dev.sql` |
| `.env.example` | Racine du dépôt |
| Tests API | `tests/backend/` (pytest), dont `test_contract_a.py` |
| Captures | [`frontend/docs/captures/`](../../frontend/docs/captures) |
| Démonstration mobile | Procédure dans le README du frontend ; à faire en direct |
| Contrat A | [`contracts/contract-a/`](../../contracts/contract-a/README.md), version 1.1 proposée |

## Définition de terminé

« Une infirmière authentifiée envoie une demande, voit son statut évoluer avec
des mocks et retrouve la mission dans l'historique MySQL. »

| Partie | Vérifié |
|---|---|
| Connexion, envoi, statut qui évolue jusqu'à `COMPLETED`, historique | Oui : Vite → Flask → worker avec les mocks, sur SQLite (captures 01 à 07) |
| Le même parcours sur **MySQL** | Oui, le 6 décembre 2026 (voir ci-dessous) |

Vérification sur MySQL 8, le 6 décembre 2026 :

- `pytest` avec `TEST_DATABASE_URL` : 313 réussis, 0 échec. Les 24 tests ignorés
  exigent les vrais services ou un vrai LLM (recette commune, §11.2).
- Parcours manuel : `amina.standard` envoie « Apporte un kit de pansement à la
  salle 204 » ; la mission `MIS-0001` passe à `COMPLETED` en 13 secondes et
  apparaît dans l'historique.
- Dans la base `mednav` : la mission, avec `requested_by` = `amina.standard` et
  `delivered` = 1, et 30 événements dans `mission_events`. Les 10 statuts vont de
  `CREATED` à `COMPLETED`, avec un seul `STOCK_COMMITTED`.

Commandes de vérification : [backend](../README.md#tests) et
[frontend](../../frontend/README.md#vérifications).

## Ce qui ne dépend pas de Hassan

| Point | Responsables (CdC §8.6) |
|---|---|
| Relecture du contrat A 1.1 | Équipe |
| Contrats B, C, D, E et `locations.yaml` dans `contracts/` | Voir [contracts/README.md](../../contracts/README.md) |
| Service sémantique réel et stock : branchés ; poses de la pharmacie et de la base | Yahya, avec Nizar et Mohammed ([semantic-service.md](semantic-service.md)) |
| ROS Bridge réel et test réseau Windows ↔ VM (§10.2) | Mohammed, avec Hassan ([ros-bridge.md](ros-bridge.md)) |
| Campagne T-01 à T-10 avec les vrais services (§11.2) | Les cinq membres, coordination Mohammed ([acceptance.md](acceptance.md)) |
