"""End-to-end acceptance scenarios T-01 to T-10 (CdC §11.2).

A mock cannot prove an acceptance criterion, so these tests run only with
MySQL (TEST_DATABASE_URL) and the real services: LLM_BACKEND, SEMANTIC_BACKEND,
PLANNER_BACKEND and NAVIGATION_BACKEND set in the environment to real
implementations. Otherwise each scenario is skipped and says what is missing.

ACCEPTANCE_DRY_RUN=1 runs the same scenarios with the mocks and SQLite, only to
check the scenarios themselves. A dry run is never an acceptance.

T-07 and T-10 need a navigation failure. With the real robot, it has to be
provoked by hand in Gazebo: see backend/docs/acceptance.md.
"""

import os
import time
from datetime import datetime, timedelta
from functools import cache

import pytest
from sqlalchemy import update

from app.extensions import db
from app.integrations.services import build_home, require_service
from app.models import NavigationStatus, UserSession, utc_now
from app.orchestration.executor import Executor, blocking_missions
from app.orchestration.intake import Intake
from app.orchestration.stock import settle_stock

DRY_RUN = os.environ.get("ACCEPTANCE_DRY_RUN") == "1"
SERVICES = ("llm", "semantic", "planner", "navigation")
BACKENDS = {
    name: "mock" if DRY_RUN else os.environ.get(f"{name.upper()}_BACKEND", "").strip()
    for name in SERVICES
}
NOT_REAL = [f"{name.upper()}_BACKEND" for name, value in BACKENDS.items() if value in ("", "mock")]
MINUTES = float(os.environ.get("ACCEPTANCE_TIMEOUT_MINUTES", "15"))

KIT = "Apporte un kit de pansement à la salle 204"
DRUG = "Apporte un médicament de démonstration à la salle 204"
ROUTE = ["NAVIGATE_PICKUP", "LOAD", "NAVIGATE_DROPOFF", "UNLOAD", "NAVIGATE_HOME"]
WAITING = ("CREATED", "INTERPRETING", "VALIDATING", "QUEUED")


@pytest.fixture
def acceptance_db(api):
    with api.app_context():
        engine = db.engine.dialect.name
    if not DRY_RUN and engine != "mysql":
        pytest.skip("acceptance needs MySQL: set TEST_DATABASE_URL")
    return api


@pytest.fixture
def stack(acceptance_db, log_in):
    if not DRY_RUN and NOT_REAL:
        pytest.skip(f"acceptance needs the real services; not real: {', '.join(NOT_REAL)}")
    return Stack(acceptance_db, log_in)


class Stack:
    """Flask, MySQL and the worker's own code, driven step by step."""

    def __init__(self, app, log_in):
        self.app, self.log_in = app, cache(log_in)
        service = {name: require_service(name, BACKENDS) for name in (*SERVICES, "stock")}
        self.bridge, self.stock = service["navigation"], service["stock"]
        home = build_home(BACKENDS)
        self.intake = Intake(
            service["llm"], service["semantic"], service["planner"], service["stock"], home
        )
        self.executor = Executor(self.bridge, app.config["NAVIGATION_TIMEOUT"])

    def ask(self, command, username="amina.standard"):
        response = self.log_in(username).post("/api/missions", json={"command": command})
        assert response.status_code == 201, response.json
        return response.json["mission_id"]

    def see(self, mission_id, username="sara.majeure"):
        return self.log_in(username).get(f"/api/missions/{mission_id}").json

    def fail_navigation(self, step_id):
        if not DRY_RUN:
            pytest.skip("provoke the failure in Gazebo by hand: backend/docs/acceptance.md")
        self.bridge.script(step_id, NavigationStatus.RUNNING, NavigationStatus.FAILED)

    def step(self):
        with self.app.app_context():
            self.intake.run_once()
        with self.app.app_context():
            self.executor.run_once()
        with self.app.app_context():
            settle_stock(self.stock)

    def run_until(self, done):
        deadline = time.monotonic() + MINUTES * 60
        for _ in range(200) if DRY_RUN else iter(int, 1):
            if done():
                return
            if time.monotonic() > deadline:
                break
            self.step()
            if not DRY_RUN:
                time.sleep(0.5)
        pytest.fail(f"no result after {MINUTES} minutes (ACCEPTANCE_TIMEOUT_MINUTES)")

    def finish(self, *mission_ids):
        self.run_until(lambda: all(self.see(m)["is_final"] for m in mission_ids))
        self.step()  # lets the stock settle a last time
        return [self.see(m) for m in mission_ids]


def moved(mission):
    """Any sign that the robot received an order."""
    return mission["started_at"] is not None or any(
        event["type"] == "NAVIGATION" for event in mission["events"]
    )


def stock_events(mission):
    return [event["type"] for event in mission["events"] if event["type"].startswith("STOCK")]


def refusal_event(mission):
    return next(e for e in mission["events"] if e["to_status"] == "REJECTED")


def navigation_window(mission):
    steps = [s for s in mission["steps"] if s["started_at"]]
    return (
        min(datetime.fromisoformat(s["started_at"]) for s in steps),
        max(datetime.fromisoformat(s["finished_at"]) for s in steps),
    )


def test_t01_standard_nurse_gets_a_kit_delivered_then_robot_returns(stack):
    """Robot goes to the stock, then room 204, then the base; COMPLETED."""
    mission = stack.finish(stack.ask(KIT))[0]
    assert (mission["status"], mission["delivered"], mission["requested_by"]) == (
        "COMPLETED", True, "USR-001",
    )
    assert [(s["type"], s["status"]) for s in mission["steps"]] == [(t, "SUCCEEDED") for t in ROUTE]
    route = [s["zone_id"] for s in mission["steps"] if s["type"].startswith("NAVIGATE")]
    assert route[:2] == [mission["pickup_zone_id"], "salle_204"]
    assert stock_events(mission).count("STOCK_COMMITTED") == 1


def test_t02_restricted_drug_is_refused_for_a_standard_nurse(stack):
    """REJECTED; no movement; reason and author recorded."""
    mission = stack.finish(stack.ask(DRUG))[0]
    assert (mission["status"], mission["requested_by"]) == ("REJECTED", "USR-001")
    assert mission["reason_code"] and refusal_event(mission)["reason_code"] == mission["reason_code"]
    assert mission["steps"] == [] and not moved(mission)
    assert "STOCK_RESERVED" not in stock_events(mission)


def test_t03_senior_nurse_gets_the_same_drug(stack):
    """Allowed; virtual delivery and return."""
    mission = stack.finish(stack.ask(DRUG, "sara.majeure"))[0]
    assert (mission["status"], mission["delivered"], mission["requested_by"]) == (
        "COMPLETED", True, "USR-003",
    )
    assert mission["steps"][-1]["type"] == "NAVIGATE_HOME"


def test_t04_item_without_stock_is_refused_before_departure(stack):
    command = "Apporte des gants à la salle 204" if DRY_RUN else os.environ.get(
        "ACCEPTANCE_OUT_OF_STOCK_COMMAND"
    )
    if not command:
        pytest.skip("set ACCEPTANCE_OUT_OF_STOCK_COMMAND to a request for an item with no stock")
    mission = stack.finish(stack.ask(command))[0]
    assert mission["status"] == "REJECTED" and mission["reason_code"]
    assert mission["steps"] == [] and not moved(mission)
    assert "STOCK_RESERVED" not in stock_events(mission)


@pytest.mark.parametrize(
    "command",
    [
        "Apporte ça à la salle 204",
        "Apporte un kit de pansement là-bas",
        "Apporte un kit de pansement à la salle 999",
    ],
)
def test_t05_ambiguous_room_or_item_is_refused_safely(stack, command):
    """Clarification or safe refusal; no invented coordinates."""
    mission = stack.finish(stack.ask(command))[0]
    assert mission["status"] == "REJECTED" and mission["reason_code"]
    assert mission["pickup_zone_id"] is mission["dropoff_zone_id"] is None
    assert mission["steps"] == [] and not moved(mission)


def test_t06_second_request_waits_while_the_robot_is_busy(stack):
    first, second = stack.ask(KIT), stack.ask(KIT, "sara.majeure")
    stack.run_until(
        lambda: stack.see(first)["status"] not in WAITING
        and stack.see(second)["status"] == "QUEUED"
    )
    assert not stack.see(first)["is_final"]
    one, two = stack.finish(first, second)
    assert (one["status"], two["status"]) == ("COMPLETED", "COMPLETED")
    assert navigation_window(one)[1] <= navigation_window(two)[0]


@pytest.mark.parametrize(
    ("step_id", "status"), [("STEP-01", "FAILED"), ("STEP-03", "INTERRUPTED")]
)
def test_t07_navigation_failure_claims_no_success_nor_decrement(stack, step_id, status):
    stack.fail_navigation(step_id)
    mission = stack.finish(stack.ask(KIT))[0]
    assert (mission["status"], mission["delivered"]) == (status, False)
    assert mission["reason_code"] == "NAVIGATION_FAILED"
    assert "STOCK_COMMITTED" not in stock_events(mission)
    if status == "FAILED":  # nothing loaded: the unit goes back to the stock
        assert stock_events(mission)[-1] == "STOCK_RELEASED"


def test_t08_both_nurses_see_who_what_when_and_the_result(stack):
    mission_id = stack.ask(DRUG)
    stack.finish(mission_id)
    seen = []
    for username in ("lina.standard", "nora.majeure"):
        page = stack.log_in(username).get("/api/missions").json
        summary = next(m for m in page["items"] if m["mission_id"] == mission_id)
        detail = stack.see(mission_id, username)
        assert summary["author_name"] == "Amina Démo" and summary["command"] == DRUG
        assert summary["created_at"] and summary["is_final"] and summary["status"] == "REJECTED"
        seen.append(detail)
    assert seen[0] == seen[1]


def test_t09_expired_session_cannot_create_a_mission(acceptance_db, log_in):
    browser = log_in()
    with acceptance_db.app_context():
        db.session.execute(update(UserSession).values(expires_at=utc_now() - timedelta(seconds=1)))
        db.session.commit()
    answer = browser.post("/api/missions", json={"command": KIT})
    assert (answer.status_code, answer.json["error"]["code"]) == (401, "SESSION_EXPIRED")

    browser = log_in()
    assert browser.get("/api/missions").json["total"] == 0
    assert browser.post("/api/missions", json={"command": KIT}).status_code == 201


def test_t10_failed_return_is_a_visible_incident_not_a_completion(stack):
    stack.fail_navigation("STEP-05")
    mission = stack.finish(stack.ask(KIT))[0]
    assert (mission["status"], mission["delivered"]) == ("INTERRUPTED", True)
    assert mission["reason_code"] == "NAVIGATION_FAILED"
    incident = next(e for e in mission["events"] if e["to_status"] == "INTERRUPTED")
    assert (incident["step_id"], incident["source"]) == ("STEP-05", "ROS_BRIDGE")

    waiting = stack.ask(KIT, "sara.majeure")
    for _ in range(5):
        stack.step()
    assert stack.see(waiting)["status"] == "QUEUED"  # nobody has checked the robot yet
    with stack.app.app_context():
        assert [m.public_id for m in blocking_missions()] == [mission["mission_id"]]
