
from pathlib import Path
from rdflib import Graph, Literal, Namespace
import json
from rdflib.plugins.stores.sparqlstore import SPARQLStore

# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent

DATA_FILE = BASE_DIR / "data" / "data.ttl"
ONTOLOGY_FILE = BASE_DIR / "ontology" / "ontology.ttl"
QUERY_DIR = BASE_DIR / "queries"
FUSEKI_QUERY_URL = "http://localhost:3030/mednav/query"

MED = Namespace("http://mednav.ai/ontology#")


# IDs du contrat C
# Certains IDs restent provisoires et devront être
# confirmés avec Soufiane.

ITEM_IDS = {
    "KitPansement": "kit_pansement",
    "Gants": "gants",
    "Seringue": "seringues",
    "MedicamentDemo": "medicament",
    "DossierDemo": "dossier_demo"
}


ZONE_IDS = {
    "Stock": "stock",
    "Salle204": "salle_204",
    "PharmaciePrincipale": "pharmacie_principale",
    "ReceptionPrincipale": "reception_principale",
    "BureauMedicalRestreint": "bureau_medical_restreint"
}


# --------------------------------------------------
# SERVICE SEMANTIQUE
# --------------------------------------------------

class SemanticService:

    def __init__(self):

        self.graph = Graph(
            store=SPARQLStore(
                query_endpoint=FUSEKI_QUERY_URL
            )
        )

        result = self.graph.query("""
            SELECT (COUNT(*) AS ?total)
            WHERE {
                ?s ?p ?o
            }
        """)

        for row in result:
            print("Fuseki connected!")
            print("Total triples:", row.total)

        with open(
            QUERY_DIR / "find_item.rq",
            encoding="utf-8"
        ) as file:
            self.item_query = file.read()

        with open(
            QUERY_DIR / "find_location.rq",
            encoding="utf-8"
        ) as file:
            self.location_query = file.read()

        print("Semantic service initialized successfully.")


    # --------------------------------------------------
    # IDENTIFICATION DU ROLE
    # --------------------------------------------------

    def get_role_uri(self, role):

        role = role.strip().lower()

        if role in ["standard", "infirmiere standard"]:
            return MED.RoleStandard

        if role in ["majeure", "infirmiere majeure", "responsable"]:
            return MED.RoleMajeure

        return None


    # --------------------------------------------------
    # RECHERCHE D'UN ARTICLE
    # --------------------------------------------------

    def find_item(self, search_term):

        query = self.item_query.replace(
            "__SEARCH_TERM__",
            Literal(search_term).n3()
        )

        results = list(
            self.graph.query(query)
        )

        return results


    # --------------------------------------------------
    # RECHERCHE D'UNE DESTINATION
    # --------------------------------------------------

    def find_location(self, search_term):

        query = self.location_query.replace(
            "?searchTerm",
            Literal(search_term).n3()
        )

        results = list(
            self.graph.query(query)
        )

        return results


    # --------------------------------------------------
    # VERIFICATION DES PERMISSIONS
    # --------------------------------------------------

    def check_permission(self, role, item):

        role_uri = self.get_role_uri(role)

        if role_uri is None:
            return False

        categories = set(
            self.graph.objects(
                item,
                MED.appartientCategorie
            )
        )

        authorized_categories = set(
            self.graph.objects(
                role_uri,
                MED.autoriseCategorie
            )
        )

        return bool(categories.intersection(
            authorized_categories
        ))


    # --------------------------------------------------
    # CALCUL DU STOCK LIBRE
    # --------------------------------------------------

    def check_stock(self, item):

        total = self.graph.value(
            item,
            MED.quantiteDisponible
        )

        reserved = self.graph.value(
            item,
            MED.quantiteReservee
        )

        if total is None or reserved is None:
            return None

        return int(total) - int(reserved)


    # --------------------------------------------------
    # CONSTRUCTION D'UNE POSITION
    # --------------------------------------------------

    def get_pose(self, zone):

        x = self.graph.value(zone, MED.poseX)
        y = self.graph.value(zone, MED.poseY)
        yaw = self.graph.value(zone, MED.poseYaw)

        zone_name = str(zone).split("#")[-1]
        zone_id = ZONE_IDS.get(zone_name)

        if x is None or y is None or yaw is None:
            return None

        if zone_id is None:
            return None

        return {
            "zone_id": zone_id,
            "frame": "map",
            "x": float(x),
            "y": float(y),
            "yaw": float(yaw)
        }


    # --------------------------------------------------
    # RESOLUTION COMPLETE D'UNE DEMANDE
    # --------------------------------------------------

    def resolve_request(self, request):

        item_query = request.get("item_query", "")
        destination_query = request.get("destination_query", "")
        user_id = request.get("user_id")
        role = request.get("role")
        quantity = request.get("quantity", 1)

        if (
            not item_query
            or not user_id
            or not role
            or not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity < 1
        ):
            raise ValueError("Invalid semantic request")

        # 1. Recherche de l'article

        items = self.find_item(item_query)

        if len(items) == 0:
            return self.error_response(
                quantity, "ITEM_NOT_FOUND"
            )

        if len(items) > 1:
            return self.error_response(
                quantity, "AMBIGUOUS_ITEM"
            )

        item = items[0].item
        item_name = str(item).split("#")[-1]

        item_id = ITEM_IDS.get(item_name)

        if item_id is None:
            return self.error_response(
                quantity, "ITEM_ID_NOT_CONFIGURED"
            )

        # 2. Vérification des permissions

        allowed = self.check_permission(role, item)

        # 3. Vérification du stock

        free_stock = self.check_stock(item)

        if free_stock is None:
            # Article sans gestion de stock quantitatif
            available = True
        else:
            available = free_stock >= quantity

        # 4. Recherche de la destination fixe ou demandee

        fixed_destination = self.graph.value(
            item,
            MED.destinationFixe
        )

        if fixed_destination is not None:
            destination = fixed_destination

        elif destination_query:
            destinations = self.find_location(destination_query)

            if len(destinations) == 0:
                destination = None

            elif len(destinations) > 1:
                return self.error_response(
                    quantity,
                    "AMBIGUOUS_DESTINATION",
                    allowed,
                    available,
                    item_id
                )

            else:
                destination = destinations[0].zone

        else:
            destination = None

        # 5. Recherche du point de collecte

        pickup_zone = items[0].location
        pickup = self.get_pose(pickup_zone)

        # 6. Recherche du point de livraison

        dropoff = (
            self.get_pose(destination)
            if destination is not None
            else None
        )

        # 7. Détermination du résultat

        if not allowed:
            reason = "NOT_AUTHORIZED"

        elif not available:
            reason = "OUT_OF_STOCK"

        elif destination is None:
            reason = "DESTINATION_NOT_FOUND"

        elif pickup is None or dropoff is None:
            reason = "POSE_NOT_FOUND"

        else:
            reason = None

        # Ne pas transmettre de positions si la demande est invalide
        if reason is not None:
            pickup = None
            dropoff = None
        
        return {
            "allowed": allowed,
            "available": available,
            "item_id": item_id,
            "quantity": quantity,
            "pickup": pickup,
            "dropoff": dropoff,
            "reason_code": reason
        }


    # --------------------------------------------------
    # REPONSE EN CAS D'ERREUR
    # --------------------------------------------------

    def error_response(
        self,
        quantity,
        reason,
        allowed=False,
        available=False,
        item_id=None
    ):

        return {
            "allowed": allowed,
            "available": available,
            "item_id": item_id,
            "quantity": quantity,
            "pickup": None,
            "dropoff": None,
            "reason_code": reason
        }


# --------------------------------------------------
# TEST LOCAL
# --------------------------------------------------


if __name__ == "__main__":

    service = SemanticService()

    tests = [
        {
            "name": "Test 1 - Materiel autorise",
            "request": {
                "item_query": "kit de pansement",
                "destination_query": "salle 204",
                "user_id": "USR-004",
                "role": "standard",
                "quantity": 1
            },
            "expected": None
        },
        {
            "name": "Test 2 - Medicament interdit au standard",
            "request": {
                "item_query": "medicament de demonstration",
                "destination_query": "salle 204",
                "user_id": "USR-004",
                "role": "standard",
                "quantity": 1
            },
            "expected": "NOT_AUTHORIZED"
        },
        {
            "name": "Test 3 - Stock insuffisant",
            "request": {
                "item_query": "kit de pansement",
                "destination_query": "salle 204",
                "user_id": "USR-004",
                "role": "standard",
                "quantity": 1000
            },
            "expected": "OUT_OF_STOCK"
        },
        {
            "name": "Test 4 - Destination inconnue",
            "request": {
                "item_query": "kit de pansement",
                "destination_query": "salle 999",
                "user_id": "USR-004",
                "role": "standard",
                "quantity": 1
            },
            "expected": "DESTINATION_NOT_FOUND"
        },
        {
            "name": "Test 5 - Dossier interdit au standard",
            "request": {
                "item_query": "dossier de demonstration",
                "destination_query": "",
                "user_id": "USR-004",
                "role": "standard",
                "quantity": 1
            },
            "expected": "NOT_AUTHORIZED"
        },
        {
            "name": "Test 6 - Dossier autorise a la majeure",
            "request": {
                "item_query": "dossier de demonstration",
                "destination_query": "",
                "user_id": "USR-005",
                "role": "majeure",
                "quantity": 1
            },
            "expected": None
        }
        
    ]

    for test in tests:

        print("\n" + "=" * 50)
        print(test["name"])
        print("=" * 50)

        result = service.resolve_request(test["request"])

        print(json.dumps(result, indent=4, ensure_ascii=False))

        if result["reason_code"] == test["expected"]:
            print("RESULTAT : PASS")
        else:
            print("RESULTAT : CHECK")
            print("Attendu :", test["expected"])
            print("Obtenu :", result["reason_code"])
    
    print("\n--- TEST PERMISSIONS MAJEURE ---")

    print(
    "Majeure - Medicament :",
    service.check_permission("majeure", MED.MedicamentDemo)
    )

    print(
        "Standard - Medicament :",
        service.check_permission("standard", MED.MedicamentDemo)
    )
