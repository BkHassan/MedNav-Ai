# Contrat A — React ↔ Flask, version 1.1

| | |
|---|---|
| Référence | CdC v1.0, §7.2 (version 1.0 de ce contrat) |
| Propriétaire | Hassan, propriétaire intégral de l'interface React ↔ Flask (CdC §8.6) |
| Statut | **Proposé**, en attente de relecture par l'équipe (CdC §9.2.2) |
| Schéma | [`schema.json`](schema.json) (JSON Schema 2020-12) |
| Vérification | `tests/backend/test_contract_a.py` compare chaque réponse de Flask au schéma |

La version 1.1 **ajoute** des champs et des paramètres. Elle ne retire et ne
renomme rien : un client écrit pour la version 1.0 fonctionne toujours.

## Règles communes

- Corps en JSON UTF-8. Un champ inconnu dans une requête est refusé (400).
- **Session** : après `login`, un cookie HttpOnly `mednav_session` (chemin
  `/api`). React appelle l'API avec les cookies (`credentials`) et ne lit jamais
  le jeton.
- Une requête qui modifie quelque chose (`POST`) et dont l'en-tête `Origin`
  n'est pas l'origine configurée de React est refusée (403).
- Identifiants : `USR-004`, `MIS-0001`, `STEP-01`.
- Dates : ISO 8601 en UTC, par exemple `2026-12-06T09:30:00.123456+00:00`.
  React les affiche à l'heure locale.
- Les rôles sont vérifiés par le serveur à chaque requête (CdC §2.4). Masquer un
  bouton dans React ne sécurise rien.

## Routes

| Route | Corps envoyé | Réponse |
|---|---|---|
| `POST /api/auth/login` | `LoginRequest` | 200 `User`, et le cookie de session |
| `GET /api/auth/me` | — | 200 `User` |
| `POST /api/auth/logout` | — | 204 ; la session est supprimée côté serveur |
| `POST /api/missions` | `MissionRequest` ; en-tête facultatif `Idempotency-Key` | 201 `MissionCreated` ; 200 si la clé a déjà servi pour la même commande |
| `GET /api/missions` | paramètres `HistoryQuery` | 200 `MissionPage`, du plus récent au plus ancien |
| `GET /api/missions/:id` | — | 200 `MissionDetail` |
| `GET /api/inventory` | — | 200 `InventoryPage` (**format provisoire**, à valider avec Yahya) |

Toutes les routes exigent une session, sauf `login` et `logout`.

### Historique : recherche et filtres (CdC §8.1, point 3)

| Paramètre | Effet |
|---|---|
| `page`, `per_page` | Pagination : 20 par page par défaut, 100 au plus |
| `q` | Texte cherché dans la commande, l'article, la destination et le nom de l'auteur ; 100 caractères au plus. `%` et `_` sont cherchés tels quels |
| `status` | Un des 13 statuts du CdC §6.3 |
| `requested_by` | Missions d'une seule personne, par exemple `USR-004` |
| `since`, `until` | Missions créées à partir de `since` et avant `until`, avec fuseau (`Z` ou `+01:00`). React envoie les bornes de la journée locale : c'est le tableau du jour |

Les filtres se combinent. Un paramètre inconnu ou une valeur invalide donne 400.

### Suivi d'une mission

React interroge `GET /api/missions/:id` jusqu'à ce que `is_final` soit vrai.

| Champ | Sens |
|---|---|
| `status` | Statut de la mission (CdC §6.3) |
| `is_final` | Vrai pour `COMPLETED`, `REJECTED`, `FAILED` et `INTERRUPTED` |
| `delivered` | Livraison virtuelle confirmée ; peut être vrai sans `COMPLETED` (CdC §3.2) |
| `reason_code` | Motif d'un refus ou d'un échec |
| `current_step_id` | Étape en cours, ou `null` |
| `steps` | Étapes ordonnées : `NAVIGATE_PICKUP`, `LOAD`, `NAVIGATE_DROPOFF`, `UNLOAD`, `NAVIGATE_HOME` |
| `events` | Journal append-only : qui ou quel service a changé quoi, et quand |

## Erreurs

Toutes les erreurs ont la forme `Error` : `{"error": {"code": "...", "message": "..."}}`.
React choisit son message à partir de `code` ; `message` sert au débogage.

| HTTP | `code` | Cas |
|---|---|---|
| 400 | `VALIDATION_ERROR` | Corps, paramètre ou en-tête invalide |
| 401 | `INVALID_CREDENTIALS` | Identifiant ou mot de passe faux |
| 401 | `UNAUTHENTICATED` | Aucune session |
| 401 | `SESSION_EXPIRED` | Session expirée : se reconnecter (CdC §3.2) |
| 403 | `FORBIDDEN_ORIGIN` | Requête venue d'une autre origine |
| 404 | `MISSION_NOT_FOUND` | Mission inconnue |
| 409 | `IDEMPOTENCY_CONFLICT` | Clé déjà utilisée pour une autre commande |
| 503 | `INVENTORY_UNAVAILABLE` | Aucun service sémantique joignable |

Les autres codes viennent de HTTP lui-même, par exemple `METHOD_NOT_ALLOWED` (405).

## Changements depuis la version 1.0

| Ajout | Raison |
|---|---|
| Format `Error` commun | Codes d'erreur explicites (CdC §10.1, robustesse) |
| En-tête `Idempotency-Key` | Une commande renvoyée après une coupure réseau ne crée pas une deuxième mission |
| Champs de `MissionSummary` et de `MissionDetail` | Historique « qui / quoi / quand / résultat » (F-03, F-04) ; progression des étapes et notifications (§8.1, point 2) |
| `is_final`, `delivered`, `current_step_id` | Fin de suivi sans liste de statuts codée dans React ; livraison distincte du retour (§6.3) |
| `q`, `status`, `requested_by` | Recherche et filtres simples de l'historique (§8.1, point 3) |
| `since`, `until` | Filtre par jour : tableau des demandes du jour et des jours précédents (§8.1, points 2 et 3) |

## Points provisoires

| Point | À valider avec |
|---|---|
| Liste commune des `reason_code` : React affiche tel quel un code qu'il ne connaît pas | Équipe |
| Format de `InventoryPage` | Yahya |
| Valeurs de `StepStatus` (le CdC le nomme sans valeurs) : mots du contrat D | Soufian, Mohammed |
| Types d'étapes : ceux du planificateur de Soufian (contrat B) | Soufian |

## Versions

- Ajout compatible : version mineure (1.1, 1.2). Retrait ou changement de sens :
  version majeure (2.0), approuvée par toute l'équipe.
- Le schéma change dans la même pull request que le code, et
  `test_contract_a.py` doit passer.
