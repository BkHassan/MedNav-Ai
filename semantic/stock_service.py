"""Stock du service sémantique : réservation atomique et lecture (CdC 7.6, 8.3 point 6).

Complète semantic_service.py sans le modifier : mêmes identifiants (ITEM_IDS,
ZONE_IDS) et même jeu de données Fuseki.

Les quantités restent celles de data.ttl :
    stock libre = quantiteDisponible - quantiteReservee
- reserve(mission, article) : +1 réservé, si une unité est libre ;
- release(mission)          : -1 réservé (échec avant le chargement) ;
- commit(mission)           : -1 disponible et -1 réservé (livraison confirmée).

Chaque opération est une seule mise à jour SPARQL : Fuseki l'exécute dans une
transaction, donc deux missions ne peuvent pas réserver la même dernière unité.
Toutes sont idempotentes par mission_id : l'état de chaque réservation est gardé
dans le graphe nommé RESERVATIONS, à part des données de la clinique.
"""

import re

import requests

try:  # importé comme semantic.stock_service ou, depuis le dossier, stock_service
    from .semantic_service import FUSEKI_QUERY_URL, ITEM_IDS, MED, ZONE_IDS
except ImportError:
    from semantic_service import FUSEKI_QUERY_URL, ITEM_IDS, MED, ZONE_IDS

DATASET_URL = FUSEKI_QUERY_URL.rsplit("/", 1)[0]  # http://localhost:3030/mednav
RESERVATIONS = "http://mednav.ai/reservations"
MISSION_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ITEM_URIS = {item_id: MED[name] for name, item_id in ITEM_IDS.items()}

PREFIXES = """PREFIX med: <http://mednav.ai/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""

# Une seule requête, trois opérations exécutées dans l'ordre et ensemble.
RESERVE = PREFIXES + """
DELETE { ?item med:quantiteReservee ?r }
INSERT { ?item med:quantiteReservee ?r1 .
         GRAPH <%(graph)s> { ?res med:mission %(mission)s ; med:article ?item ; med:etat "RESERVED" } }
WHERE  { BIND(<%(item)s> AS ?item) BIND(<%(res)s> AS ?res)
         ?item med:quantiteDisponible ?d ; med:quantiteReservee ?r .
         FILTER(?d - ?r >= 1)
         FILTER NOT EXISTS { GRAPH <%(graph)s> { ?res ?p ?o } }
         BIND(?r + 1 AS ?r1) } ;
# article sans gestion quantitative : semantic_service le dit toujours disponible
INSERT { GRAPH <%(graph)s> { ?res med:mission %(mission)s ; med:article ?item ; med:etat "RESERVED" } }
WHERE  { BIND(<%(item)s> AS ?item) BIND(<%(res)s> AS ?res)
         ?item rdfs:label ?label .
         FILTER NOT EXISTS { ?item med:quantiteDisponible ?d }
         FILTER NOT EXISTS { GRAPH <%(graph)s> { ?res ?p ?o } } }
"""

RELEASE = PREFIXES + """
DELETE { ?item med:quantiteReservee ?r . GRAPH <%(graph)s> { ?res med:etat "RESERVED" } }
INSERT { ?item med:quantiteReservee ?r1 . GRAPH <%(graph)s> { ?res med:etat "RELEASED" } }
WHERE  { BIND(<%(res)s> AS ?res)
         GRAPH <%(graph)s> { ?res med:article ?item ; med:etat "RESERVED" }
         ?item med:quantiteReservee ?r .
         BIND(?r - 1 AS ?r1) } ;
DELETE { GRAPH <%(graph)s> { ?res med:etat "RESERVED" } }
INSERT { GRAPH <%(graph)s> { ?res med:etat "RELEASED" } }
WHERE  { BIND(<%(res)s> AS ?res)
         GRAPH <%(graph)s> { ?res med:article ?item ; med:etat "RESERVED" }
         FILTER NOT EXISTS { ?item med:quantiteReservee ?r } } ;
# annulation reçue avant la réservation (réseau) : la réservation tardive sera refusée
INSERT { GRAPH <%(graph)s> { ?res med:mission %(mission)s ; med:etat "RELEASED" } }
WHERE  { BIND(<%(res)s> AS ?res)
         FILTER NOT EXISTS { GRAPH <%(graph)s> { ?res ?p ?o } } }
"""

COMMIT = PREFIXES + """
DELETE { ?item med:quantiteDisponible ?d ; med:quantiteReservee ?r .
         GRAPH <%(graph)s> { ?res med:etat "RESERVED" } }
INSERT { ?item med:quantiteDisponible ?d1 ; med:quantiteReservee ?r1 .
         GRAPH <%(graph)s> { ?res med:etat "COMMITTED" } }
WHERE  { BIND(<%(res)s> AS ?res)
         GRAPH <%(graph)s> { ?res med:article ?item ; med:etat "RESERVED" }
         ?item med:quantiteDisponible ?d ; med:quantiteReservee ?r .
         BIND(?d - 1 AS ?d1) BIND(?r - 1 AS ?r1) } ;
DELETE { GRAPH <%(graph)s> { ?res med:etat "RESERVED" } }
INSERT { GRAPH <%(graph)s> { ?res med:etat "COMMITTED" } }
WHERE  { BIND(<%(res)s> AS ?res)
         GRAPH <%(graph)s> { ?res med:article ?item ; med:etat "RESERVED" }
         FILTER NOT EXISTS { ?item med:quantiteDisponible ?d } }
"""

STATE = PREFIXES + """
SELECT ?item ?state WHERE { GRAPH <%(graph)s> {
    <%(res)s> med:etat ?state . OPTIONAL { <%(res)s> med:article ?item } } }
"""

INVENTORY = PREFIXES + """
SELECT ?item ?label ?zone ?category ?available ?reserved WHERE {
    ?item rdfs:label ?label ; med:estStockeDans ?zone .
    OPTIONAL { ?item med:appartientCategorie ?category }
    OPTIONAL { ?item med:quantiteDisponible ?available }
    OPTIONAL { ?item med:quantiteReservee ?reserved }
}
"""


class FusekiEndpoint:
    """Protocole SPARQL 1.1 sur HTTP, avec un délai maximal pour chaque appel.

    Lève requests.Timeout ou requests.RequestException si Fuseki ne répond pas.
    """

    def __init__(self, dataset_url=DATASET_URL, timeout=10):
        self.dataset_url, self.timeout = dataset_url.rstrip("/"), timeout

    def select(self, query):
        r = requests.post(f"{self.dataset_url}/query", data={"query": query}, timeout=self.timeout,
                          headers={"Accept": "application/sparql-results+json"})
        r.raise_for_status()
        return [{name: cell["value"] for name, cell in row.items()}
                for row in r.json()["results"]["bindings"]]

    def update(self, query):
        r = requests.post(f"{self.dataset_url}/update", data={"update": query}, timeout=self.timeout)
        r.raise_for_status()


class StockService:
    def __init__(self, endpoint=None):
        self.endpoint = endpoint or FusekiEndpoint()

    # ---------- modifications (contrat E) ----------

    def reserve(self, mission_id, item_id):
        """Réserve une unité. False si aucune n'est libre ou si l'article est inconnu.

        Répétée, elle donne le même résultat sans réserver une seconde unité.
        """
        item = ITEM_URIS.get(item_id)
        if item is None:
            return False
        self.endpoint.update(RESERVE % self._names(mission_id, item))
        state = self._state(mission_id)
        return state is not None and state[0] == str(item) and state[1] in ("RESERVED", "COMMITTED")

    def release(self, mission_id):
        """Annule la réservation, s'il y en a une. Sans effet après commit."""
        self.endpoint.update(RELEASE % self._names(mission_id))

    def commit(self, mission_id):
        """Unité livrée : retirée du stock. Sans effet si rien n'est réservé."""
        self.endpoint.update(COMMIT % self._names(mission_id))

    # ---------- lecture ----------

    def list_items(self):
        """Articles connus de semantic_service.ITEM_IDS, avec leurs quantités."""
        items = []
        for row in self.endpoint.select(INVENTORY):
            item_id = ITEM_IDS.get(_local_name(row["item"]))
            if item_id is None:
                continue
            category = _local_name(row.get("category", ""))
            items.append({
                "item_id": item_id,
                "label": row["label"],
                "category": category.removeprefix("Categorie").lower(),
                "zone_id": ZONE_IDS.get(_local_name(row["zone"]), _local_name(row["zone"])),
                "quantity": int(row.get("available", 0)),
                "reserved": int(row.get("reserved", 0)),
            })
        return sorted(items, key=lambda item: item["item_id"])

    # ---------- interne ----------

    def _names(self, mission_id, item=None):
        if not isinstance(mission_id, str) or not MISSION_ID.match(mission_id):
            raise ValueError("mission_id invalide")
        return {
            "graph": RESERVATIONS,
            "res": f"{RESERVATIONS}/{mission_id}",
            "mission": f'"{mission_id}"',  # le motif ci-dessus exclut guillemets et chevrons
            "item": item,
        }

    def _state(self, mission_id):
        rows = self.endpoint.select(STATE % self._names(mission_id))
        return (rows[0].get("item"), rows[0]["state"]) if rows else None


def _local_name(uri):
    return str(uri).split("#")[-1]
