"""Contracts, mocks and their failure scenarios. No MySQL, network or delay."""

import json
import sys
from pathlib import Path

import pytest

from app import create_app
from app.config import ConfigError, load_config
from app.integrations.base import InvalidPayload, ServiceTimeout, ServiceUnavailable, read_payload
from app.integrations.mocks import (
    HOME,
    MockCommandParser,
    MockMissionPlanner,
    MockNavigationBridge,
    MockSemanticService,
)
from app.integrations.navigation import GoalState, NavigationGoal
from app.integrations.semantic import SemanticResponse
from app.integrations.services import IMPLEMENTATIONS, build_service
from app.models import NavigationStatus, Role

ACCEPTED, RUNNING, SUCCEEDED, FAILED, CANCELED = NavigationStatus

# Official examples of the CdC
CONTRACT_B = {
    "intent": "deliver",
    "item_query": "kit de pansement",
    "destination_query": "salle 204",
    "needs_clarification": False,
}
CONTRACT_C = {
    "allowed": True,
    "available": True,
    "item_id": "kit_pansement",
    "quantity": 1,
    "pickup": {"zone_id": "stock", "frame": "map", "x": 2.0, "y": 3.0, "yaw": 0.0},
    "dropoff": {"zone_id": "salle_204", "frame": "map", "x": 8.0, "y": 4.0, "yaw": 1.57},
    "reason_code": None,
}
CONTRACT_D = {
    "mission_id": "MIS-0001",
    "step_id": "STEP-02",
    "target": {"frame": "map", "x": 8.0, "y": 4.0, "yaw": 1.57},
}
VERIFIED = read_payload(SemanticResponse, json.dumps(CONTRACT_C))


# --- Contract B: LLM parser


@pytest.mark.parametrize(
    "command",
    [
        "Apporte un kit de pansement a la salle 204",
        "Pouvez-vous apporter le kit de pansement à la salle 204 ?",
        "Livrez un kit de pansement dans la salle 204.",
    ],
)
def test_parser_returns_the_official_payload(command):
    assert MockCommandParser().parse(command).model_dump() == CONTRACT_B


@pytest.mark.parametrize(
    "command",
    ["Apporte ça à la salle 204", "Apporte un kit vers là-bas", "Apporte un kit", "Bonjour"],
)
def test_ambiguous_command_needs_clarification(command):
    assert MockCommandParser().parse(command).needs_clarification is True


@pytest.mark.parametrize(
    "reply",
    [
        "not json",
        {},
        CONTRACT_B | {"intent": "attack"},
        CONTRACT_B | {"needs_clarification": "false"},
        CONTRACT_B | {"item_query": None},
        CONTRACT_B | {"x": 8.0},
    ],
)
def test_malformed_parser_answer_is_refused(reply):
    parser = MockCommandParser()
    parser.reply_with(reply)
    with pytest.raises(InvalidPayload, match="ParsedCommand"):
        parser.parse("Apporte un kit à la salle 204")


# --- Contract C: semantic service


def test_semantic_returns_the_official_payload():
    answer = MockSemanticService().check(Role.STANDARD, "kit de pansement", "salle 204")
    assert answer.model_dump() == CONTRACT_C


@pytest.mark.parametrize(
    ("role", "item", "place", "allowed", "reason"),
    [
        (Role.STANDARD, "médicament de démonstration", "salle 204", False, "NOT_ALLOWED"),
        (Role.STANDARD, "dossier de démonstration", "bureau médical", False, "NOT_ALLOWED"),
        (Role.STANDARD, "gants", "salle 204", True, "OUT_OF_STOCK"),
        (Role.MAJEURE, "kit de pansement", "salle 999", False, "UNKNOWN_LOCATION"),
        (Role.MAJEURE, "scanner", "salle 204", False, "UNKNOWN_ITEM"),
    ],
)
def test_semantic_refusals_give_no_position(role, item, place, allowed, reason):
    answer = MockSemanticService().check(role, item, place)
    assert (answer.allowed, answer.available, answer.reason_code) == (allowed, False, reason)
    assert answer.pickup is answer.dropoff is None


@pytest.mark.parametrize(
    ("item", "place"),
    [
        ("médicament de démonstration", "salle 204"),
        ("dossier de démonstration", "bureau médical"),
    ],
)
def test_senior_nurse_is_allowed_restricted_items(item, place):
    answer = MockSemanticService().check(Role.MAJEURE, item, place)
    assert answer.allowed and answer.available


@pytest.mark.parametrize(
    "change",
    [
        {"allowed": "true"},
        {"allowed": 1},
        {"allowed": None},
        {"pickup": None},
        {"item_id": None},
        {"quantity": 0},
        {"quantity": -1},
        {"dropoff": CONTRACT_C["dropoff"] | {"frame": "odom"}},
        {"dropoff": CONTRACT_C["dropoff"] | {"x": float("nan")}},
        {"dropoff": CONTRACT_C["dropoff"] | {"x": "8.0"}},
        {"pickup": CONTRACT_C["pickup"] | {"zone_id": "z" * 65}},
        {"item_id": "i" * 256},
        {"reason_code": "OUT_OF_STOCK"},
        {"allowed": False, "reason_code": "R" * 65},
        {"unexpected": 1},
    ],
)
def test_malformed_semantic_answer_is_never_an_authorization(change):
    semantic = MockSemanticService()
    semantic.reply_with(CONTRACT_C | change)
    with pytest.raises(InvalidPayload, match="SemanticResponse"):
        semantic.check(Role.MAJEURE, "kit de pansement", "salle 204")


# --- Planner


def test_plan_goes_to_pickup_then_dropoff_then_home():
    plans = [MockMissionPlanner().build_plan("MIS-0001", VERIFIED, HOME) for _ in range(2)]
    assert plans[0] == plans[1]
    route = [(s.zone_id, s.target) for s in plans[0].steps if s.target]
    assert route == [(p.zone_id, p.pose) for p in (VERIFIED.pickup, VERIFIED.dropoff, HOME)]


def test_refused_request_gets_no_steps():
    refused = MockSemanticService().check(Role.STANDARD, "gants", "salle 204")
    plan = MockMissionPlanner().build_plan("MIS-0001", refused, HOME)
    assert (plan.status, plan.reason_code, plan.steps) == ("REJECTED", "OUT_OF_STOCK", [])


def test_plan_with_an_unverified_place_is_refused():
    planner = MockMissionPlanner()
    good = planner.build_plan("MIS-0001", VERIFIED, HOME).model_dump()

    moved = json.loads(json.dumps(good))
    moved["steps"][2]["target"]["x"] = 99.0
    reordered = good | {"steps": good["steps"][::-1]}
    incomplete = good | {"steps": good["steps"][:-1]}
    other_mission = good | {"mission_id": "MIS-0002"}
    for bad in (moved, reordered, incomplete, other_mission):
        planner.reply_with(bad)
        with pytest.raises(InvalidPayload, match="Plan"):
            planner.build_plan("MIS-0001", VERIFIED, HOME)


def test_mock_planner_matches_soufians_planner(monkeypatch):
    # His modules import each other by bare name, so the folder goes on the path.
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "intelligence"))
    for name in ("schemas", "planner"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    import planner
    import schemas

    semantic = MockSemanticService()
    answers = [
        VERIFIED,
        semantic.check(Role.STANDARD, "gants", "salle 204"),
        semantic.check(Role.STANDARD, "dossier de démonstration", "bureau médical"),
    ]
    for answer in answers:
        real = planner.build_plan(
            schemas.SemanticResponse(**answer.model_dump()),
            schemas.Location(**HOME.model_dump()),
            "MIS-0001",
        )
        mock = MockMissionPlanner().build_plan("MIS-0001", answer, HOME)
        assert mock.model_dump() == real.model_dump(mode="json")


# --- Contract D: ROS Bridge


@pytest.fixture
def bridge():
    return MockNavigationBridge()


@pytest.fixture
def goal():
    return read_payload(NavigationGoal, json.dumps(CONTRACT_D))


def polls(bridge, goal_id, count):
    return [bridge.get_goal(goal_id).status for _ in range(count)]


def test_goal_is_accepted_runs_then_succeeds(bridge, goal):
    accepted = bridge.send_goal(goal)
    assert accepted.status == ACCEPTED
    assert accepted.goal_id.startswith("MOCK-")
    assert [sent.model_dump() for sent in bridge.sent] == [CONTRACT_D]
    assert polls(bridge, accepted.goal_id, 3) == [RUNNING, SUCCEEDED, SUCCEEDED]


@pytest.mark.parametrize("final", [FAILED, CANCELED])
def test_goal_can_fail_or_be_canceled(bridge, goal, final):
    bridge.script("STEP-02", RUNNING, final, SUCCEEDED)
    goal_id = bridge.send_goal(goal).goal_id
    assert polls(bridge, goal_id, 3) == [RUNNING, final, final]


def test_goal_runs_until_the_test_decides(bridge, goal):
    bridge.script("STEP-02", RUNNING)
    goal_id = bridge.send_goal(goal).goal_id
    assert polls(bridge, goal_id, 5) == [RUNNING] * 5
    bridge.script("STEP-02", SUCCEEDED)
    assert polls(bridge, goal_id, 1) == [SUCCEEDED]


def test_tracking_timeout_does_not_lose_the_goal(bridge, goal):
    bridge.script("STEP-02", ServiceTimeout(), SUCCEEDED)
    goal_id = bridge.send_goal(goal).goal_id
    with pytest.raises(ServiceTimeout):
        bridge.get_goal(goal_id)
    assert polls(bridge, goal_id, 1) == [SUCCEEDED]


def test_sending_again_after_a_lost_answer_creates_one_goal(bridge, goal):
    bridge.fail_next_send(ServiceTimeout())
    with pytest.raises(ServiceTimeout):
        bridge.send_goal(goal)
    assert bridge.send_goal(goal).status == ACCEPTED
    assert len(bridge.sent) == 1


def test_unreachable_bridge_receives_nothing(bridge, goal):
    bridge.fail_next_send(ServiceUnavailable())
    with pytest.raises(ServiceUnavailable):
        bridge.send_goal(goal)
    assert bridge.sent == []
    with pytest.raises(ServiceUnavailable):
        bridge.get_goal("MOCK-unknown")


@pytest.mark.parametrize(
    ("model", "body"),
    [
        (NavigationGoal, CONTRACT_D | {"target": None}),
        (NavigationGoal, CONTRACT_D | {"password": "x"}),
        (GoalState, {"goal_id": "G1", "status": "ARRIVED"}),
        (GoalState, {"status": "RUNNING"}),
        (GoalState, {"goal_id": "", "status": "RUNNING"}),
        (GoalState, {"goal_id": "G" * 65, "status": "RUNNING"}),
    ],
)
def test_malformed_goal_or_state_is_refused(model, body):
    with pytest.raises(InvalidPayload):
        read_payload(model, json.dumps(body))


# --- All services


@pytest.mark.parametrize("error", [ServiceTimeout, ServiceUnavailable])
def test_imposed_service_error_is_raised_once(error):
    parser, semantic, planner = MockCommandParser(), MockSemanticService(), MockMissionPlanner()
    calls = [
        (parser, lambda: parser.parse("Apporte un kit à la salle 204")),
        (semantic, lambda: semantic.check(Role.STANDARD, "kit de pansement", "salle 204")),
        (planner, lambda: planner.build_plan("MIS-0001", VERIFIED, HOME)),
    ]
    for mock, call in calls:
        mock.reply_with(error())
        with pytest.raises(error):
            call()
        assert call()


def test_configuration_chooses_the_implementation():
    for name, choices in IMPLEMENTATIONS.items():
        # One service owns the stock: it has no setting of its own.
        setting = "semantic" if name == "stock" else name
        assert isinstance(build_service(name, {setting: "mock"}), choices["mock"])
        assert build_service(name, {}) is None
        with pytest.raises(ValueError, match=f"{setting.upper()}_BACKEND"):
            build_service(name, {setting: "real"})


def test_production_refuses_mocks(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "x" * 32)
    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://user:password@localhost/mednav")
    monkeypatch.setenv("FRONTEND_ORIGIN", "http://localhost:5173")
    monkeypatch.setenv("SEMANTIC_BACKEND", "mock")
    items = create_app("development").extensions["inventory"].list_items()
    assert items and all(item.label.startswith("[FICTIF]") for item in items)
    with pytest.raises(ConfigError, match="fictitious"):
        load_config("production")
