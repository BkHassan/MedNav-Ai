"""Contract A: every body Flask sends to React matches contracts/contract-a/schema.json.

The schema is the shared reference (CdC §9.2.2): if a response changes, the
schema has to change first, with a new version.
"""

import json

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from app import create_app
from app.integrations.mocks import MockSemanticService
from app.integrations.services import build_home, require_service
from app.orchestration.executor import Executor
from app.orchestration.intake import Intake
from app.orchestration.stock import settle_stock

from .conftest import ROOT

SCHEMA = json.loads((ROOT / "contracts" / "contract-a" / "schema.json").read_text(encoding="utf-8"))
REGISTRY = Registry().with_resource(SCHEMA["$id"], Resource.from_contents(SCHEMA))
MOCKS = dict.fromkeys(("llm", "semantic", "planner", "navigation"), "mock")
KIT = {"command": "Apporte un kit de pansement à la salle 204"}


def check(body, definition):
    """Fail with every difference between body and the schema definition."""
    validator = Draft202012Validator({"$ref": f"{SCHEMA['$id']}#/$defs/{definition}"}, registry=REGISTRY)
    errors = [f"{list(e.absolute_path)}: {e.message}" for e in validator.iter_errors(body)]
    assert not errors, "\n".join(errors)


class Worker:
    """The worker's code with the mocks, one round at a time."""

    def __init__(self, app):
        self.app = app
        service = {name: require_service(name, MOCKS) for name in (*MOCKS, "stock")}
        self.stock = service["stock"]
        self.intake = Intake(
            service["llm"], service["semantic"], service["planner"], self.stock, build_home(MOCKS)
        )
        self.executor = Executor(service["navigation"], app.config["NAVIGATION_TIMEOUT"])

    def run(self, rounds=1):
        for _ in range(rounds):
            with self.app.app_context():
                self.intake.run_once()
            with self.app.app_context():
                self.executor.run_once()
            with self.app.app_context():
                settle_stock(self.stock)


def test_the_schema_itself_is_valid():
    Draft202012Validator.check_schema(SCHEMA)


def test_the_request_examples_of_the_cdc_are_valid():
    check(KIT, "MissionRequest")
    check({"username": "amina.standard", "password": "x"}, "LoginRequest")
    check({"page": 2, "q": "pansement", "status": "QUEUED", "requested_by": "USR-004"}, "HistoryQuery")


@pytest.mark.parametrize(
    ("body", "definition"),
    [
        ({"command": "x", "requested_by": "USR-003"}, "MissionRequest"),
        ({"command": "x" * 301}, "MissionRequest"),
        ({"username": "a", "password": "b", "role": "MAJEURE"}, "LoginRequest"),
        ({"status": "DONE"}, "HistoryQuery"),
        ({"requested_by": "USR-4"}, "HistoryQuery"),
    ],
)
def test_the_schema_refuses_what_flask_refuses(body, definition):
    with pytest.raises(AssertionError):
        check(body, definition)


def test_authentication_bodies(api):
    browser = api.test_client()
    body = {"username": "sara.majeure", "password": "MedNav-dev-2026"}
    check(browser.post("/api/auth/login", json=body).json, "User")
    check(browser.get("/api/auth/me").json, "User")
    assert browser.post("/api/auth/logout").status_code == 204
    check(browser.get("/api/auth/me").json, "Error")


def test_mission_bodies_through_a_whole_delivery(api, log_in):
    browser, worker = log_in(), Worker(api)
    headers = {"Idempotency-Key": "contract-a-test"}
    created = browser.post("/api/missions", json=KIT, headers=headers)
    check(created.json, "MissionCreated")
    again = browser.post("/api/missions", json=KIT, headers=headers)
    assert again.status_code == 200
    check(again.json, "MissionCreated")

    detail = f"/api/missions/{created.json['mission_id']}"
    seen = set()
    for _ in range(40):
        mission = browser.get(detail).json
        check(mission, "MissionDetail")
        seen.add((mission["status"], mission["current_step_id"] is not None))
        if mission["is_final"]:
            break
        worker.run()
    assert mission["status"] == "COMPLETED"
    assert ("TO_PICKUP", True) in seen  # a running step was checked too
    check(browser.get("/api/missions?q=pansement&status=COMPLETED").json, "MissionPage")


def test_a_refused_mission_body(api, log_in):
    browser = log_in()
    mission_id = browser.post("/api/missions", json={"command": "Apporte ça"}).json["mission_id"]
    Worker(api).run(3)
    mission = browser.get(f"/api/missions/{mission_id}").json
    check(mission, "MissionDetail")
    assert (mission["status"], mission["is_final"]) == ("REJECTED", True)


def test_error_bodies(api, log_in):
    browser = log_in()
    check(browser.get("/api/missions/MIS-999999").json, "Error")
    check(browser.get("/api/missions?status=DONE").json, "Error")
    check(browser.post("/api/missions", json=KIT, headers={"Origin": "https://evil.example"}).json, "Error")
    check(api.test_client().get("/api/missions").json, "Error")


def test_inventory_body_provisional():
    client = create_app("testing", inventory=MockSemanticService()).test_client()
    page = client.get("/api/inventory")
    assert page.status_code == 401  # a session is required first
    check(page.json, "Error")
    check({"items": [item.model_dump() for item in MockSemanticService().list_items()]}, "InventoryPage")
