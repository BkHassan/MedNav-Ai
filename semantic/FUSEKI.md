# Fuseki : lancer et reconstruire le jeu de données (CdC §8.3, point 2)

Le service (`semantic_service.py`) lit `http://localhost:3030/mednav/query`. Le stock
(`stock_service.py`) écrit sur `http://localhost:3030/mednav/update`.

## 1. Installer

- Java 17 : Apache Jena Fuseki **5.6.0**. Fuseki 6 demande Java 21.
- Téléchargement : <https://archive.apache.org/dist/jena/binaries/> (`apache-jena-fuseki-5.6.0.zip`). Vérifier le fichier `.sha512`.
- Python : `pip install -r semantic/requirements.txt`.

## 2. Lancer

Jeu de données `mednav` en mémoire, avec écriture autorisée (le stock en a besoin) :

```
java -jar fuseki-server.jar --update --mem /mednav
```

Sous Git Bash, préfixer par `MSYS_NO_PATHCONV=1`, sinon `/mednav` devient un chemin Windows.

## 3. Charger les données

Les trois fichiers, dans cet ordre, depuis la racine du dépôt :

```
curl -X POST -H "Content-Type: text/turtle;charset=utf-8" --data-binary @semantic/ontology/ontology.ttl http://localhost:3030/mednav/data
curl -X POST -H "Content-Type: text/turtle;charset=utf-8" --data-binary @semantic/data/data.ttl       http://localhost:3030/mednav/data
curl -X POST -H "Content-Type: text/turtle;charset=utf-8" --data-binary @semantic/data/synonymes.ttl  http://localhost:3030/mednav/data
```

Contrôle : `python semantic/semantic_service.py` affiche `RESULTAT : PASS` pour les 6 cas.

## 4. Reconstruire

Le jeu de données est en mémoire : arrêter Fuseki, le relancer, puis recharger (étape 3).
Cela remet les quantités de `data.ttl` et efface les réservations.

Les réservations sont rangées par `mission_id`. Si la base MySQL est reconstruite, les
missions recommencent à `MIS-0001` : il faut alors reconstruire Fuseki en même temps.

## 5. Stock

| Opération | Effet sur l'article |
|---|---|
| `reserve(mission_id, item_id)` | `quantiteReservee + 1`, seulement si `quantiteDisponible - quantiteReservee >= 1` |
| `release(mission_id)` | `quantiteReservee - 1` |
| `commit(mission_id)` | `quantiteDisponible - 1` et `quantiteReservee - 1` |

L'état de chaque réservation (`RESERVED`, `RELEASED`, `COMMITTED`) est dans le graphe nommé
`<http://mednav.ai/reservations>`, à part des données de la clinique. Les requêtes de
`semantic_service.py` ne le lisent pas.

## 6. Tests

```
python -m pytest semantic/tests
```

Sans Fuseki, les requêtes du stock tournent sur une copie en mémoire. Le test de
concurrence (20 réservations simultanées de la dernière unité) demande un jeu de données
**réservé aux tests**, car il l'écrase :

```
curl -X POST "http://localhost:3030/$/datasets" -d "dbName=mednav_test&dbType=mem"
FUSEKI_TEST_DATASET=http://localhost:3030/mednav_test python -m pytest semantic/tests
```

## Manques connus

- `PharmaciePrincipale` n'a pas de pose : tout médicament donne `POSE_NOT_FOUND`. La pose doit venir de la carte de Nizar (CdC §7.4).
- Les accents ne sont pas ignorés par SPARQL : une zone ou un article dont le libellé de `data.ttl` est sans accent a besoin de sa forme accentuée en `skos:altLabel` dans `synonymes.ttl` (lu par `find_item.rq` et `find_location.rq`).
- La recherche est un `CONTAINS` : « salle 20 » trouve « Salle 204 ». Sans conséquence avec une seule salle, à revoir quand la carte en aura plusieurs.
- Les identifiants `seringues` et `medicament` sont marqués provisoires dans `semantic_service.py`.
