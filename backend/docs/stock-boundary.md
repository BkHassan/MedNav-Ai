# Frontière Flask / service sémantique pour le stock (contrat E)

**Statut : le propriétaire vient du cahier des charges ; les opérations sont une
proposition de Hassan, à valider avec Yahya. Rien n'est encore accepté.**

## Ce que le cahier des charges impose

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

## Proposition : le service de Yahya est le seul propriétaire

| | Service sémantique (Yahya) | Flask (Hassan) |
|---|---|---|
| Lire et modifier les quantités dans Fuseki | Oui, lui seul | Jamais, ni en SPARQL ni dans MySQL |
| Garantir l'atomicité d'une réservation | Oui | Non |
| Reconnaître une demande répétée | Oui, par `mission_id` | Répète la demande si la réponse est perdue |
| Décider du moment de chaque opération | Non | Oui, selon l'état de la mission |
| Garder l'historique de la mission | Non | Oui, dans `mission_events` |

## Opérations demandées

Les noms et le transport (HTTP ou Python) restent à choisir ensemble.

| Opération | Moment | Effet attendu | Si elle est répétée |
|---|---|---|---|
| `reserve(mission_id, item_id)` | Plan validé, avant `QUEUED` | Réserve une unité si le stock libre suffit, sinon refuse | Même résultat, une seule réservation |
| `release(mission_id)` | Échec avant le chargement | Annule la réservation | Sans effet |
| `commit(mission_id)` | Livraison virtuelle confirmée | Décrémente le disponible et solde la réservation | Sans effet |

## Ce que fait Flask aujourd'hui, avec un mock

Flask écrit `STOCK_REQUESTED` dans `mission_events` **avant** d'appeler
`reserve`. Le worker en déduit ensuite ce qui reste à faire, et recommence tant
qu'il n'a pas de réponse (`app/orchestration/stock.py`) :

| Situation de la mission | Opération |
|---|---|
| Livrée, même si le retour échoue | `commit` |
| `FAILED` ou `REJECTED` après une demande de réservation | `release` |
| `INTERRUPTED` sans livraison | Aucune : la charge est sur le robot, la réservation reste |

## Questions pour Yahya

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
