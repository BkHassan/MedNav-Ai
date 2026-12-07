
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

# Chemin du projet
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Import du service semantique
from semantic.semantic_service import SemanticService

# Chargement des contrats
with open(ROOT / "contracts" / "semantic_request.schema.json",
          encoding="utf-8") as f:
    request_schema = json.load(f)

with open(ROOT / "contracts" / "semantic_response.schema.json",
          encoding="utf-8") as f:
    response_schema = json.load(f)

# Verification des schemas
Draft202012Validator.check_schema(request_schema)
Draft202012Validator.check_schema(response_schema)

request_validator = Draft202012Validator(request_schema)
response_validator = Draft202012Validator(response_schema)

# Initialisation du service
service = SemanticService()

# Tests
tests = [
    {
        "name": "Materiel autorise",
        "request": {
            "item_query": "kit de pansement",
            "destination_query": "salle 204",
            "user_id": "USR-004",
            "role": "standard",
            "quantity": 1
        }
    },
    {
        "name": "Medicament interdit",
        "request": {
            "item_query": "medicament de demonstration",
            "destination_query": "salle 204",
            "user_id": "USR-004",
            "role": "standard",
            "quantity": 1
        }
    },
    {
        "name": "Stock insuffisant",
        "request": {
            "item_query": "kit de pansement",
            "destination_query": "salle 204",
            "user_id": "USR-004",
            "role": "standard",
            "quantity": 1000
        }
    },
    {
        "name": "Destination inconnue",
        "request": {
            "item_query": "kit de pansement",
            "destination_query": "salle 999",
            "user_id": "USR-004",
            "role": "standard",
            "quantity": 1
        }
    },
    {
        "name": "Dossier interdit au standard",
        "request": {
            "item_query": "dossier de demonstration",
            "destination_query": "",
            "user_id": "USR-004",
            "role": "standard",
            "quantity": 1
        }
    },
    {
        "name": "Dossier autorise a la majeure",
        "request": {
            "item_query": "dossier de demonstration",
            "destination_query": "",
            "user_id": "USR-005",
            "role": "majeure",
            "quantity": 1
        }
    }
]

print("\n====================================")
print("TEST DES CONTRATS JSON - MEDNAV")
print("====================================")

for test in tests:
    print(f"\nTest : {test['name']}")

    try:
        # Verification de la demande
        request_validator.validate(test["request"])

        # Execution du service
        response = service.resolve_request(test["request"])

        # Verification de la reponse
        response_validator.validate(response)

        print("Request schema : PASS")
        print("Response schema : PASS")
        print("Reason code :", response["reason_code"])
        print("RESULTAT : PASS")

    except Exception as error:
        print("RESULTAT : FAIL")
        print("Erreur :", error)

print("\n====================================")
print("FIN DES TESTS")
print("====================================")
