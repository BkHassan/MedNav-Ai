# Cycle de vie d'une mission

Référence : cahier des charges (CdC) §3.2, §6.3, §7.5 et figure 8. Le code est
dans `app/services/lifecycle.py`, seul endroit où un statut change.

## Trois statuts différents

| Statut | Où | Valeurs |
|---|---|---|
| Mission | `missions.status` | Les 13 états du CdC §6.3 |
| Étape | `mission_steps.status` | Vide (pas commencée), `RUNNING`, `SUCCEEDED`, `FAILED`, `CANCELED` |
| Navigation ROS | `mission_steps.navigation_status` | Contrat D ; vide pour un chargement ou une livraison virtuels |

Exemple : après un délai dépassé, l'étape est `FAILED`, mais
`navigation_status` reste `RUNNING`, dernier état réellement donné par ROS.

## Transitions autorisées

| De | Vers |
|---|---|
| `CREATED` | `INTERPRETING` |
| `INTERPRETING` | `VALIDATING`, `REJECTED`, `FAILED` |
| `VALIDATING` | `QUEUED`, `REJECTED`, `FAILED` |
| `QUEUED` | `TO_PICKUP` |
| `TO_PICKUP` | `PICKING_UP`, `FAILED` |
| `PICKING_UP` | `TO_DESTINATION` |
| `TO_DESTINATION` | `DELIVERING`, `INTERRUPTED` |
| `DELIVERING` | `RETURNING` |
| `RETURNING` | `COMPLETED`, `INTERRUPTED` |

`COMPLETED`, `REJECTED`, `FAILED` et `INTERRUPTED` sont définitifs. `COMPLETED`
exige en plus `delivered = true` et toutes les étapes réussies, retour compris.

## Effet des états du ROS Bridge

| Reçu | Étape | Mission |
|---|---|---|
| `ACCEPTED`, `RUNNING` | `RUNNING` | Inchangée |
| `SUCCEEDED` | `SUCCEEDED` | État suivant |
| `FAILED` | `FAILED` | `FAILED` avant le chargement, `INTERRUPTED` après |
| `CANCELED` | `CANCELED` | Comme `FAILED` |

Un état répété, plus ancien que l'état connu, ou reçu après la fin de l'étape
est ignoré. Le premier état final gagne.

## Événements

`mission_events` ne reçoit que des ajouts. Chaque ligne indique sa `source` :
l'utilisatrice (`USR-004`), `LLM`, `SEMANTIC`, `PLANNER`, `STOCK`, `ROS_BRIDGE`,
`WORKER` ou `OPERATOR` (remise en service du robot).

| Type | Sens |
|---|---|
| `STATUS` | Changement de statut de la mission |
| `STEP` | Changement de statut d'une étape |
| `NAVIGATION` | Nouvel état donné par le ROS Bridge |
| `SERVICE_ERROR` | Erreur d'un service ; notée une fois tant qu'elle se répète. Le détail technique reste dans MySQL |
| `STOCK_*` | Réservation, voir [le stock (contrat E)](semantic-service.md#stock-contrat-e) |
| `ROBOT_RESET` | Robot vérifié, file rouverte |

## Choix validés par Hassan

- `FAILED` avant le chargement, `INTERRUPTED` après.
- Après un échec de navigation, la file attend une remise en service manuelle.

## Points non tranchés par le CdC

Le comportement actuel est le plus prudent ; il n'est pas une décision d'équipe.

| Point | Comportement actuel | À valider avec |
|---|---|---|
| Panne du LLM, du service sémantique, du planificateur ou du stock | `FAILED`, sans nouvel essai | Soufian, Yahya |
| Qui peut provoquer `CANCELED` ? | Traité comme un échec | Mohammed |
| Délai maximal d'une étape | 10 minutes | Mohammed |
| Après ce délai, le robot roule peut-être encore : le contrat D n'a pas d'annulation | File en pause, aucun ordre envoyé | Mohammed |
| Consultation ou notification par le bridge | Consultation ; les règles d'ordre valent pour les deux | Mohammed |
| Annulation d'une mission en file par une infirmière | Impossible : aucun endpoint dans le contrat A | Équipe |
| Reprise d'une mission `INTERRUPTED` | Aucune : l'infirmière refait une demande | Équipe |
| Unité réservée d'une mission `INTERRUPTED` non livrée | Reste réservée | Yahya |
| Identité de la personne qui remet le robot en service | `OPERATOR`, sans nom : la commande n'a pas de compte | Équipe |
| Valeurs de `StepStatus`, nommé sans valeurs dans le CdC | Mots du contrat D | Soufian, Mohammed |
| Liste commune des `reason_code` | Codes provisoires | Équipe |
