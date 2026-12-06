# Service sémantique : ce qui manque pour le brancher (contrat C)

**Pour Yahya, de la part de Hassan.** État relevé le 3 décembre 2026 sur la
branche `feat/yahya-semantic` (commit `8dd768f`). Les quatre requêtes ont été
exécutées avec rdflib, sans Fuseki ; aucun fichier de `semantic/` n'a été modifié.

Le service n'est pas branché : `semantic/service.py` n'existe pas encore (CdC
§8.3, point 4). Flask garde donc `SEMANTIC_BACKEND=mock`. Il ne lira pas Fuseki
lui-même : ce serait un second service sémantique.

## Contrat C comparé au travail actuel

| Contrat C | Aujourd'hui | À faire |
|---|---|---|
| Trouver l'article | `find_item.rq` cherche toujours « pansement » | Paramétrer. « médicament » ne trouve pas « Medicament de demonstration » (accent) ; aucun synonyme |
| Trouver la destination | `find_location.rq` lit toujours `med:Salle204` | Paramétrer |
| `allowed` | `check_permission.rq` liste tous les rôles ; les catégories suivent l'exemple du CdC §2.4, mais la destination n'entre pas dans la décision | Filtrer par rôle et article ; relier `STANDARD` et `MAJEURE` à `RoleStandard` et `RoleMajeure` |
| `available` | `check_stock.rq` donne les quantités, sans décision. `DossierDemo` n'a aucune quantité | Décider en tenant compte des réservations ; ajouter la quantité |
| `item_id` | `med:KitPansement` | `kit_pansement` |
| `quantity` | 15 disponibles | L'exemple du contrat donne 1 : quantité à livrer ou en stock ? |
| `pickup` | **Aucune pose** pour `Stock`, `PharmaciePrincipale` et `ReceptionPrincipale` : aucune livraison n'est possible | Ajouter les poses validées |
| `dropoff` | Seule `Salle204` a une pose ; `BureauMedicalRestreint` n'en a pas | Ajouter les poses validées |
| `zone_id` | `med:Salle204`, `med:Stock` | `salle_204`, `stock` |
| `frame` | Absent | `"map"` |
| `reason_code` | Absent | Liste des codes de refus, à mettre dans `contracts/` |

Il manque aussi la base du robot, nécessaire au retour. Les identifiants et les
poses se valident avec Nizar et Mohammed (§7.4), puis vont dans `contracts/`.

Autres livrables du §8.3 absents de la branche : documentation Fuseki,
démonstration d'une inférence OWL, tests SPARQL avec vérifications
(`test_sparql.py` affiche les résultats sans les vérifier).

## Ce que Flask vérifie dans chaque réponse

Une réponse est refusée (`FAILED`, `INVALID_RESPONSE`, aucun déplacement) si :

- un champ manque, est en trop ou a un mauvais type (`"8.0"` au lieu de `8.0`) ;
- `frame` n'est pas `map`, ou `x`, `y`, `yaw` ne sont pas des nombres finis ;
- la demande est acceptée sans article, quantité, `pickup` ou `dropoff`, ou avec
  un `reason_code` ;
- `zone_id` ou `reason_code` dépasse 64 caractères, ou `item_id` 255 (tailles MySQL).

Flask ne peut pas encore vérifier qu'une pose est celle de sa zone : il faut
d'abord la liste commune dans `contracts/`.

## Stock (contrat E)

Trouver un article ne le réserve pas.

**Statut : le propriétaire vient du cahier des charges ; les opérations sont une
proposition de Hassan, à valider avec Yahya. Rien n'est encore accepté.**

### Ce que le cahier des charges impose

- Les quantités sont dans Fuseki, les statuts de mission dans MySQL (§7.6).
- Le flux est : réserver, charger virtuellement, livrer virtuellement, puis
  décrémenter le disponible de façon idempotente (§7.6).
- Les mises à jour du stock appartiennent à **un seul service** (§7.6).
- Yahya gère le stock de manière atomique, ou via un service dédié validé avec
  Hassan (§8.3, point 6).
- Une mission réserve **une unité** (§3.1, étape 6).
- Deux missions ne peuvent pas réserver plus que le disponible (F-10).
- La réservation est libérée si la navigation vers le stock échoue avant le
  chargement (§3.2).
- Une même livraison ne décrémente jamais deux fois (§7.6).

### Proposition : le service de Yahya est le seul propriétaire

| | Service sémantique (Yahya) | Flask (Hassan) |
|---|---|---|
| Lire et modifier les quantités dans Fuseki | Oui, lui seul | Jamais, ni en SPARQL ni dans MySQL |
| Garantir l'atomicité d'une réservation | Oui | Non |
| Reconnaître une demande répétée | Oui, par `mission_id` | Répète la demande si la réponse est perdue |
| Décider du moment de chaque opération | Non | Oui, selon l'état de la mission |
| Garder l'historique de la mission | Non | Oui, dans `mission_events` |

### Opérations demandées

Les noms et le transport (HTTP ou Python) restent à choisir ensemble.

| Opération | Moment | Effet attendu | Si elle est répétée |
|---|---|---|---|
| `reserve(mission_id, item_id)` | Plan validé, avant `QUEUED` | Réserve une unité si le stock libre suffit, sinon refuse | Même résultat, une seule réservation |
| `release(mission_id)` | Échec avant le chargement | Annule la réservation | Sans effet |
| `commit(mission_id)` | Livraison virtuelle confirmée | Décrémente le disponible et solde la réservation | Sans effet |

### Ce que fait Flask aujourd'hui, avec un mock

Flask écrit `STOCK_REQUESTED` dans `mission_events` **avant** d'appeler
`reserve`. Le worker en déduit ensuite ce qui reste à faire, et recommence tant
qu'il n'a pas de réponse (`app/orchestration/stock.py`) :

| Situation de la mission | Opération |
|---|---|
| Livrée, même si le retour échoue | `commit` |
| `FAILED` ou `REJECTED` après une demande de réservation | `release` |
| `INTERRUPTED` sans livraison | Aucune : la charge est sur le robot, la réservation reste |

### Questions pour Yahya

1. Acceptes-tu que ton service soit le seul à modifier le stock ?
2. Acceptes-tu ces trois opérations, idempotentes par `mission_id` ?
3. `quantiteDisponible` inclut-elle les unités réservées ?
4. `quantity`, dans le contrat C : quantité à livrer ou quantité en stock ?
5. Après un échec **postérieur au chargement**, que devient l'unité réservée ?
   Le CdC dit seulement que le statut de la charge est conservé (§3.2).
6. Que répond `release` si `commit` a déjà eu lieu, et inversement ?
7. Si `release` arrive avant un `reserve` retardé par le réseau, le `reserve`
   doit être refusé. Sinon, une unité reste réservée pour rien. Est-ce possible ?

Si MySQL est reconstruit, les missions recommencent à `MIS-0001`. Les
`mission_id` mémorisés par le service sémantique doivent être effacés en même
temps, sinon il prendra une nouvelle mission pour une répétition.

## Décisions attendues

1. Transport : HTTP ou module Python ?
2. Forme de la requête (rôle, article, destination) et délai maximal.
3. Liste des `reason_code`, et réponse en cas de panne de Fuseki.
4. Lecture de l'inventaire pour `GET /api/inventory`.
5. Réponses aux questions sur le stock, ci-dessus.
