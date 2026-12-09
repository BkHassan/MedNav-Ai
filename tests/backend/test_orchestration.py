"""The whole mission flow with mocks, on MySQL, or SQLite without it. No delay."""

import json
import os
from datetime import timedelta
from functools import cache

import pytest
import requests

from app.extensions import db
from app.integrations.base import ServiceTimeout, ServiceUnavailable
from app.integrations import semantic_client
from app.integrations.intelligence import IntelligenceParser, IntelligencePlanner
from app.integrations.mocks import (
    HOME,
    MockCommandParser,
    MockMissionPlanner,
    MockNavigationBridge,
    MockSemanticService,
    MockStockService,
)
from app.integrations.navigation import GoalState
from app.integrations.semantic_client import YahyaSemanticService, YahyaStockService
from app.models import MissionStatus, NavigationStatus, utc_now
from app.services.lifecycle import InvalidTransition, transition
from app.orchestration.executor import Executor, reset_robot
from app.orchestration.intake import Intake
from app.orchestration.stock import settle_stock
from app.services.missions import get_mission

KIT = "Apporte un kit de pansement à la salle 204"
DRUG = "Apporte un médicament de démonstration à la salle 204"
MOVING = ["TO_PICKUP", "PICKING_UP", "TO_DESTINATION", "DELIVERING", "RETURNING"]


class Hospital:
    """Flask for the nurses, plus a worker advanced by hand."""

    def __init__(self, app, log_in):
        self.app, self.clock = app, utc_now()
        self.log_in = cache(log_in)  # one browser per nurse
        self.parser, self.semantic = MockCommandParser(), MockSemanticService()
        self.planner, self.stock = MockMissionPlanner(), MockStockService()
        self.bridge = MockNavigationBridge()
        self.restart_worker()

    def restart_worker(self):
        self.intake = Intake(self.parser, self.semantic, self.planner, self.stock, HOME)
        self.executor = Executor(self.bridge, timedelta(minutes=10), now=lambda: self.clock)

    def ask(self, command=KIT, username="amina.standard", headers=None):
        body = {"command": command}
        response = self.log_in(username).post("/api/missions", json=body, headers=headers)
        return response.json["mission_id"]

    def take_in(self):
        while self._in_context(self.intake.run_once):
            pass

    def work(self, ticks=40):
        for _ in range(ticks):
            self._in_context(self.executor.run_once)
            self._in_context(lambda: settle_stock(self.stock))

    def see(self, mission_id):
        return self.log_in("sara.majeure").get(f"/api/missions/{mission_id}").json

    def _in_context(self, action):
        with self.app.app_context():
            return action()


@pytest.fixture
def hospital(api, log_in):
    return Hospital(api, log_in)


def outcome(mission):
    return mission["status"], mission["reason_code"], mission["delivered"]


def statuses(mission):
    return [event["to_status"] for event in mission["events"] if event["type"] == "STATUS"]


def stock_events(mission):
    return [e["type"] for e in mission["events"] if e["type"].startswith("STOCK")]


def test_full_delivery(hospital):
    mission_id = hospital.ask()
    hospital.take_in()
    hospital.work()

    mission = hospital.see(mission_id)
    assert outcome(mission) == ("COMPLETED", None, True)
    assert statuses(mission) == [
        "CREATED", "INTERPRETING", "VALIDATING", "QUEUED", *MOVING, "COMPLETED",
    ]  # fmt: skip
    assert [goal.step_id for goal in hospital.bridge.sent] == ["STEP-01", "STEP-03", "STEP-05"]
    assert [goal.target.x for goal in hospital.bridge.sent] == [2.0, 8.0, 0.0]
    assert {step["status"] for step in mission["steps"]} == {"SUCCEEDED"}
    assert all(mission[name] for name in ("queued_at", "started_at", "finished_at"))
    assert stock_events(mission) == ["STOCK_REQUESTED", "STOCK_RESERVED", "STOCK_COMMITTED"]
    assert hospital.stock.delivered == [mission_id]


def test_completed_only_after_the_return_is_confirmed(hospital):
    hospital.bridge.script("STEP-05", NavigationStatus.RUNNING)
    mission_id = hospital.ask()
    hospital.take_in()
    hospital.work()
    assert outcome(hospital.see(mission_id)) == ("RETURNING", None, True)
    hospital.bridge.script("STEP-05", NavigationStatus.SUCCEEDED)
    hospital.work()
    assert hospital.see(mission_id)["status"] == "COMPLETED"


@pytest.mark.parametrize(
    ("command", "reason"),
    [
        (DRUG, "NOT_ALLOWED"),
        ("Apporte des gants à la salle 204", "OUT_OF_STOCK"),
        ("Apporte ça à la salle 204", "NEEDS_CLARIFICATION"),
        ("Apporte un kit de pansement à la salle 999", "UNKNOWN_LOCATION"),
        ("Apporte un scanner à la salle 204", "UNKNOWN_ITEM"),
    ],
)
def test_refusal_moves_nothing_and_reserves_nothing(hospital, command, reason):
    mission_id = hospital.ask(command)
    hospital.take_in()
    hospital.work()
    mission = hospital.see(mission_id)
    assert outcome(mission) == ("REJECTED", reason, False)
    assert mission["requested_by"] == "USR-001"
    assert mission["steps"] == stock_events(mission) == hospital.bridge.sent == []


def test_clarification_explains_what_is_missing(hospital):
    mission_id = hospital.ask("Apporte ça à la salle 204")
    hospital.take_in()
    assert "précisez" in hospital.see(mission_id)["events"][-1]["message"]


def test_senior_nurse_receives_the_restricted_item(hospital):
    mission_id = hospital.ask(DRUG, "sara.majeure")
    hospital.take_in()
    hospital.work()
    assert hospital.see(mission_id)["status"] == "COMPLETED"


@pytest.mark.parametrize("service", ["parser", "semantic", "planner"])
@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (ServiceTimeout(), "SERVICE_TIMEOUT"),
        (ServiceUnavailable(), "SERVICE_UNAVAILABLE"),
        ({"x": 1}, "INVALID_RESPONSE"),
    ],
)
def test_service_error_fails_safely_and_the_next_mission_works(hospital, service, reply, reason):
    getattr(hospital, service).reply_with(reply)
    first, second = hospital.ask(), hospital.ask()
    hospital.take_in()
    hospital.work()
    assert outcome(hospital.see(first)) == ("FAILED", reason, False)
    assert stock_events(hospital.see(first)) == []
    assert hospital.see(second)["status"] == "COMPLETED"


def test_planner_refusal_rejects_the_mission(hospital):
    mission_id = hospital.ask()
    hospital.planner.reply_with(
        {"mission_id": mission_id, "status": "REJECTED", "reason_code": "EXAMPLE", "steps": []}
    )
    hospital.take_in()
    assert outcome(hospital.see(mission_id)) == ("REJECTED", "EXAMPLE", False)


def test_unresolved_place_rejects_without_planning(hospital):
    mission_id = hospital.ask()
    hospital.semantic.reply_with(
        {
            "allowed": True,
            "available": True,
            "item_id": "kit_pansement",
            "quantity": 1,
            "pickup": None,
            "dropoff": None,
            "reason_code": "DESTINATION_NOT_FOUND",
        }
    )
    hospital.take_in()
    hospital.work()
    mission = hospital.see(mission_id)
    assert outcome(mission) == ("REJECTED", "DESTINATION_NOT_FOUND", False)
    assert mission["events"][-1]["source"] == "SEMANTIC"
    assert mission["steps"] == stock_events(mission) == hospital.bridge.sent == []


def test_a_bug_in_a_service_does_not_block_the_queue(hospital, monkeypatch):
    monkeypatch.setattr(hospital.parser, "parse", lambda command: 1 / 0)
    mission_id = hospital.ask()
    hospital.take_in()
    assert outcome(hospital.see(mission_id)) == ("FAILED", "INTERNAL_ERROR", False)


# --- Navigation failures


@pytest.mark.parametrize("state", [NavigationStatus.FAILED, NavigationStatus.CANCELED])
@pytest.mark.parametrize(
    ("step_id", "status", "delivered", "stock"),
    [
        ("STEP-01", "FAILED", False, ["STOCK_RELEASED"]),
        ("STEP-03", "INTERRUPTED", False, []),
        ("STEP-05", "INTERRUPTED", True, ["STOCK_COMMITTED"]),
    ],
)
def test_navigation_failure_keeps_the_real_state(
    hospital, state, step_id, status, delivered, stock
):
    free = hospital.stock.free["kit_pansement"]
    hospital.bridge.script(step_id, NavigationStatus.RUNNING, state)
    mission_id = hospital.ask()
    hospital.take_in()
    hospital.work()
    mission = hospital.see(mission_id)
    assert outcome(mission) == (status, f"NAVIGATION_{state}", delivered)
    assert stock_events(mission)[2:] == stock
    assert hospital.stock.free["kit_pansement"] == (free if status == "FAILED" else free - 1)
    assert hospital.bridge.sent[-1].step_id == step_id


@pytest.mark.parametrize("silent", [False, True])
def test_navigation_without_result_ends_in_timeout(hospital, silent):
    hospital.bridge.script("STEP-01", *([ServiceTimeout()] * 99 if silent else [NavigationStatus.RUNNING]))
    mission_id = hospital.ask()
    hospital.take_in()
    hospital.work(10)
    assert hospital.see(mission_id)["status"] == "TO_PICKUP"
    hospital.clock += timedelta(minutes=11)
    hospital.work(1)
    assert outcome(hospital.see(mission_id)) == ("FAILED", "NAVIGATION_TIMEOUT", False)


def test_queue_waits_for_a_reset_after_a_failure(hospital):
    hospital.bridge.script("STEP-03", NavigationStatus.FAILED)
    first, second = hospital.ask(), hospital.ask()
    hospital.take_in()
    hospital.work()
    assert hospital.see(first)["status"] == "INTERRUPTED"
    assert hospital.see(second)["status"] == "QUEUED"

    hospital.bridge.script("STEP-03", NavigationStatus.SUCCEEDED)
    with hospital.app.app_context():
        assert reset_robot() == [first]
        assert reset_robot() == []
    hospital.work()
    assert hospital.see(second)["status"] == "COMPLETED"


# --- One robot, repetitions and lost answers


def test_second_mission_waits_for_the_first(hospital):
    hospital.bridge.script("STEP-01", NavigationStatus.RUNNING)
    first, second = hospital.ask(), hospital.ask(username="sara.majeure")
    hospital.take_in()
    hospital.work()
    assert (hospital.see(first)["status"], hospital.see(second)["status"]) == ("TO_PICKUP", "QUEUED")
    assert {goal.mission_id for goal in hospital.bridge.sent} == {first}

    hospital.bridge.script("STEP-01", NavigationStatus.SUCCEEDED)
    hospital.work()
    assert [goal.mission_id for goal in hospital.bridge.sent] == [first] * 3 + [second] * 3


def test_repeated_request_creates_one_mission(hospital):
    key = {"Idempotency-Key": "tap-1"}
    browser = hospital.log_in("amina.standard")
    answers = [browser.post("/api/missions", json={"command": KIT}, headers=key) for _ in range(2)]
    assert [answer.status_code for answer in answers] == [201, 200]
    assert answers[0].json == answers[1].json
    assert hospital.ask(username="lina.standard", headers=key) != answers[0].json["mission_id"]

    other = browser.post("/api/missions", json={"command": DRUG}, headers=key)
    assert (other.status_code, other.json["error"]["code"]) == (409, "IDEMPOTENCY_CONFLICT")
    bad = browser.post("/api/missions", json={"command": KIT}, headers={"Idempotency-Key": "x" * 65})
    assert bad.status_code == 400


def test_worker_can_restart_at_any_moment(hospital):
    mission_id = hospital.ask()
    hospital.take_in()
    for _ in range(40):
        hospital.restart_worker()
        hospital.work(1)
    assert hospital.see(mission_id)["status"] == "COMPLETED"
    assert len(hospital.bridge.sent) == 3
    assert hospital.stock.delivered == [mission_id]


@pytest.mark.parametrize("status", ["INTERPRETING", "VALIDATING"])
def test_intake_resumes_a_mission_left_by_a_crash(hospital, status):
    mission_id = hospital.ask()
    with hospital.app.app_context():
        mission = get_mission(mission_id)
        mission.item_query, mission.destination_query = "kit de pansement", "salle 204"
        transition(mission, MissionStatus.INTERPRETING, "WORKER")
        if status == "VALIDATING":
            transition(mission, MissionStatus.VALIDATING, "WORKER")
        db.session.commit()
    hospital.take_in()
    assert hospital.see(mission_id)["status"] == "QUEUED"


@pytest.mark.parametrize("error", [ServiceTimeout, ServiceUnavailable])
def test_lost_goal_answer_sends_one_goal(hospital, error):
    hospital.bridge.fail_next_send(error())
    mission_id = hospital.ask()
    hospital.take_in()
    hospital.work()
    assert hospital.see(mission_id)["status"] == "COMPLETED"
    assert len(hospital.bridge.sent) == 3


def test_goal_of_another_mission_is_never_taken_for_this_one(hospital, monkeypatch):
    """Every mission has a STEP-01: a bridge could confuse them."""
    first = hospital.ask()
    hospital.take_in()
    hospital.work()
    assert hospital.see(first)["status"] == "COMPLETED"

    old = GoalState(goal_id=f"MOCK-{first}-STEP-01", status=NavigationStatus.SUCCEEDED)
    monkeypatch.setattr(hospital.bridge, "send_goal", lambda goal: old)
    second = hospital.ask()
    hospital.take_in()
    hospital.work(10)
    assert outcome(hospital.see(second)) == ("TO_PICKUP", None, False)
    hospital.clock += timedelta(minutes=11)
    hospital.work(1)
    assert outcome(hospital.see(second)) == ("FAILED", "NAVIGATION_TIMEOUT", False)


def test_answer_about_another_goal_is_ignored(hospital, monkeypatch):
    hospital.bridge.script("STEP-01", NavigationStatus.RUNNING)
    mission_id = hospital.ask()
    hospital.take_in()
    hospital.work(3)
    other = GoalState(goal_id="MOCK-other", status=NavigationStatus.SUCCEEDED)
    monkeypatch.setattr(hospital.bridge, "get_goal", lambda goal_id: other)
    hospital.work(5)
    assert outcome(hospital.see(mission_id)) == ("TO_PICKUP", None, False)


def test_bridge_only_hears_from_the_worker_and_only_about_the_goal(hospital):
    mission_id = hospital.ask()
    hospital.take_in()
    assert hospital.bridge.sent == []  # the HTTP request is already over
    hospital.work()
    assert [(goal.mission_id, goal.step_id) for goal in hospital.bridge.sent] == [
        (mission_id, step_id) for step_id in ("STEP-01", "STEP-03", "STEP-05")
    ]
    for goal in hospital.bridge.sent:
        assert set(goal.model_dump()) == {"mission_id", "step_id", "target"}
    assert "goal_id" not in str(hospital.see(mission_id))
    assert not [r for r in hospital.app.url_map.iter_rules() if "internal" in r.rule]


def test_lost_reservation_answer_is_released(hospital):
    free = hospital.stock.free["kit_pansement"]
    hospital.stock.fail_next(ServiceTimeout(), ServiceUnavailable(), ServiceTimeout())
    mission_id = hospital.ask()
    hospital.take_in()
    assert hospital.stock.free["kit_pansement"] == free - 1
    hospital.work()
    mission = hospital.see(mission_id)
    assert outcome(mission) == ("FAILED", "SERVICE_TIMEOUT", False)
    assert stock_events(mission) == ["STOCK_REQUESTED", "STOCK_RELEASED"]
    assert hospital.stock.free["kit_pansement"] == free


def test_crash_after_the_reservation_does_not_reserve_twice(hospital, monkeypatch):
    free = hospital.stock.free["kit_pansement"]
    mission_id = hospital.ask()

    def crash(*_):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr("app.orchestration.intake._save_steps", crash)
        with pytest.raises(KeyboardInterrupt):
            hospital.take_in()
    assert hospital.see(mission_id)["status"] == "VALIDATING"
    assert hospital.stock.free["kit_pansement"] == free - 1

    hospital.restart_worker()
    hospital.take_in()
    assert hospital.see(mission_id)["status"] == "QUEUED"
    assert hospital.stock.free["kit_pansement"] == free - 1


def test_invalid_position_reserves_and_moves_nothing(hospital):
    place = {"zone_id": "stock", "frame": "map", "x": 2.0, "y": 3.0, "yaw": 0.0}
    hospital.semantic.reply_with(
        {
            "allowed": True,
            "available": True,
            "item_id": "kit_pansement",
            "quantity": 1,
            "pickup": place,
            "dropoff": place | {"frame": "odom"},
            "reason_code": None,
        }
    )
    mission_id = hospital.ask()
    hospital.take_in()
    hospital.work()
    mission = hospital.see(mission_id)
    assert outcome(mission) == ("FAILED", "INVALID_RESPONSE", False)
    assert mission["steps"] == stock_events(mission) == hospital.bridge.sent == []


def test_delivery_is_decremented_once_despite_lost_answers(hospital):
    mission_id = hospital.ask()
    hospital.take_in()
    hospital.stock.fail_next(ServiceUnavailable(), ServiceTimeout(), ServiceTimeout())
    hospital.work()
    assert outcome(hospital.see(mission_id)) == ("COMPLETED", None, True)
    assert hospital.stock.delivered == [mission_id]
    assert stock_events(hospital.see(mission_id)).count("STOCK_COMMITTED") == 1


def test_last_unit_is_reserved_once(hospital):
    hospital.stock.free["kit_pansement"] = 1
    first, second = hospital.ask(), hospital.ask()
    hospital.take_in()
    assert hospital.see(first)["status"] == "QUEUED"
    assert outcome(hospital.see(second)) == ("REJECTED", "OUT_OF_STOCK", False)


def test_status_cannot_jump(hospital):
    mission_id = hospital.ask()
    with hospital.app.app_context():
        with pytest.raises(InvalidTransition):
            transition(get_mission(mission_id), MissionStatus.COMPLETED, "WORKER")


# --- What React and the audit see


def test_detail_follows_the_progress(hospital):
    hospital.bridge.script("STEP-03", NavigationStatus.RUNNING)
    mission_id = hospital.ask()
    assert hospital.see(mission_id)["current_step_id"] is None
    hospital.take_in()
    hospital.work()
    mission = hospital.see(mission_id)
    assert (mission["status"], mission["is_final"]) == ("TO_DESTINATION", False)
    assert mission["current_step_id"] == "STEP-03"
    assert [(s["status"], s["navigation_status"]) for s in mission["steps"]] == [
        ("SUCCEEDED", "SUCCEEDED"),
        ("SUCCEEDED", None),  # virtual load: no navigation
        ("RUNNING", "RUNNING"),
        (None, None),
        (None, None),
    ]
    hospital.bridge.script("STEP-03", NavigationStatus.SUCCEEDED)
    hospital.work()
    mission = hospital.see(mission_id)
    assert (mission["is_final"], mission["current_step_id"]) == (True, None)


def test_events_name_who_caused_them(hospital):
    mission_id = hospital.ask()
    hospital.take_in()
    hospital.work()
    sources = {e["to_status"]: e["source"] for e in hospital.see(mission_id)["events"]}
    assert sources["CREATED"] == "USR-001"
    assert sources["QUEUED"] == "WORKER"
    assert sources["COMPLETED"] == "ROS_BRIDGE"

    refused = hospital.ask(DRUG)
    hospital.take_in()
    last = hospital.see(refused)["events"][-1]
    assert (last["source"], last["reason_code"]) == ("SEMANTIC", "NOT_ALLOWED")


def test_service_error_names_the_service_but_hides_its_details(hospital):
    hospital.semantic.reply_with(ServiceUnavailable("http://private-address"))
    mission_id = hospital.ask()
    hospital.take_in()
    error, failure = hospital.see(mission_id)["events"][-2:]
    assert (error["type"], failure["to_status"]) == ("SERVICE_ERROR", "FAILED")
    for event in (error, failure):
        assert (event["source"], event["reason_code"]) == ("SEMANTIC", "SERVICE_UNAVAILABLE")
        assert event["message"] is None


def test_timeout_keeps_the_last_state_given_by_ros(hospital):
    hospital.bridge.script("STEP-01", NavigationStatus.RUNNING)
    mission_id = hospital.ask()
    hospital.take_in()
    hospital.work(5)
    hospital.clock += timedelta(minutes=11)
    hospital.work(1)
    step = hospital.see(mission_id)["steps"][0]
    assert (step["status"], step["navigation_status"]) == ("FAILED", "RUNNING")


# --- Real modules: Soufian's parser and planner, Yahya's service on Fuseki


class ScriptedLLM:
    """The LLM only: Soufian's parse_command runs for real on its answer."""

    ANSWERS = {
        KIT: ("kit de pansement", "salle 204"),
        DRUG: ("médicament de démonstration", "salle 204"),
        "Apporte un kit de pansement à la salle 999": ("kit de pansement", "salle 999"),
    }

    def complete(self, system, user):
        item, place = self.ANSWERS[user]
        return json.dumps(
            {"intent": "deliver", "item_query": item, "destination_query": place,
             "needs_clarification": False, "clarification_question": None}
        )  # fmt: skip


@pytest.fixture
def real_modules(hospital):
    """Needs Fuseki with semantic/FUSEKI.md loaded, and a dataset for the stock tests."""
    dataset = os.environ.get("FUSEKI_TEST_DATASET", "").rstrip("/")
    if not dataset:
        pytest.skip("FUSEKI_TEST_DATASET is not set")
    if not (semantic_client.FOLDER / "semantic_service.py").exists():
        pytest.skip("semantic/ has no service yet")
    stock_module = semantic_client._load("stock_service")
    turtle = b"".join(
        (semantic_client.FOLDER / path).read_bytes() + b"\n"
        for path in ("ontology/ontology.ttl", "data/data.ttl", "data/synonymes.ttl")
    )
    headers = {"Content-Type": "text/turtle;charset=utf-8"}
    requests.put(f"{dataset}/data?default", data=turtle, headers=headers, timeout=10)
    drop = f"DROP SILENT GRAPH <{stock_module.RESERVATIONS}>"
    requests.post(f"{dataset}/update", data={"update": drop}, timeout=10).raise_for_status()

    hospital.parser = IntelligenceParser(ScriptedLLM())
    hospital.semantic = YahyaSemanticService()  # reads the mednav dataset
    hospital.planner = IntelligencePlanner()
    hospital.stock = YahyaStockService()
    hospital.stock._stock = stock_module.StockService(stock_module.FusekiEndpoint(dataset))
    hospital.restart_worker()
    return hospital.stock._stock


def test_real_modules_deliver_the_kit(hospital, real_modules):
    mission_id = hospital.ask()
    hospital.take_in()
    hospital.work()
    mission = hospital.see(mission_id)
    assert outcome(mission) == ("COMPLETED", None, True)
    assert [goal.target.x for goal in hospital.bridge.sent] == [2.0, 8.0, 0.0]
    kit = next(i for i in real_modules.list_items() if i["item_id"] == "kit_pansement")
    assert (kit["quantity"], kit["reserved"]) == (14, 2)  # data.ttl: 15 and 2


@pytest.mark.parametrize(
    ("command", "username", "reason"),
    [
        (DRUG, "amina.standard", "NOT_AUTHORIZED"),
        (DRUG, "sara.majeure", "POSE_NOT_FOUND"),  # the pharmacy has no pose yet
        ("Apporte un kit de pansement à la salle 999", "amina.standard", "DESTINATION_NOT_FOUND"),
    ],
)
def test_real_modules_refuse(hospital, real_modules, command, username, reason):
    mission_id = hospital.ask(command, username)
    hospital.take_in()
    hospital.work()
    mission = hospital.see(mission_id)
    assert outcome(mission) == ("REJECTED", reason, False)
    assert mission["steps"] == stock_events(mission) == hospital.bridge.sent == []
