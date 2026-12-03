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

Trouver un article ne le réserve pas. Les opérations de réservation n'existent
pas encore et **aucun accord n'est enregistré dans le dépôt** : voir
[la proposition et les questions](stock-boundary.md).

## Décisions attendues

1. Transport : HTTP ou module Python ?
2. Forme de la requête (rôle, article, destination) et délai maximal.
3. Liste des `reason_code`, et réponse en cas de panne de Fuseki.
4. Lecture de l'inventaire pour `GET /api/inventory`.
5. Réponses aux questions de `stock-boundary.md`.
