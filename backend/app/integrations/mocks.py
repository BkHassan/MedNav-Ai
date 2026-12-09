"""Development mocks. ALL DATA HERE IS FICTITIOUS, coordinates included.

Production refuses to start with a mock. Answers go through the same
validation as real ones. Tests can impose the next answers:

    parser.reply_with(ServiceTimeout(), {"intent": "deliver"})
"""

import json
import re
import unicodedata
from collections import deque
from dataclasses import dataclass

from ..models import NavigationStatus, Role
from .base import Contract, ServiceError, ServiceTimeout, ServiceUnavailable, read_payload
from .inventory import InventoryItem
from .llm import ParsedCommand
from .navigation import GoalState, NavigationGoal
from .planner import Plan, verify_plan
from .semantic import Location, SemanticResponse

# The poses of stock and salle_204 are the fictitious ones of the CdC example.
ZONES = {
    zone_id: {"zone_id": zone_id, "frame": "map", "x": x, "y": y, "yaw": yaw}
    for zone_id, x, y, yaw in [
        ("base_robot", 0.0, 0.0, 0.0),
        ("stock", 2.0, 3.0, 0.0),
        ("pharmacie", 4.0, 3.0, 0.0),
        ("reception", 6.0, 3.0, 0.0),
        ("bureau_medical", 8.0, 3.0, 0.0),
        ("salle_201", 2.0, 4.0, 1.57),
        ("salle_204", 8.0, 4.0, 1.57),
    ]
}
HOME = Location(**ZONES["base_robot"])

ITEMS = {
    item_id: {
        "item_id": item_id,
        "label": f"[FICTIF] {label}",
        "category": category,
        "zone_id": zone_id,
        "quantity": quantity,
        "reserved": reserved,
    }
    for item_id, label, category, zone_id, quantity, reserved in [
        ("kit_pansement", "Kit de pansement", "materiel", "stock", 15, 2),
        ("gants", "Gants (rupture de stock)", "materiel", "stock", 0, 0),
        ("medicament_demo", "Médicament de démonstration", "medicament", "pharmacie", 20, 0),
        ("dossier_demo", "Dossier de démonstration", "dossier", "reception", 1, 0),
    ]
}

# Illustrative policy of CdC 2.4, by category as in Yahya's data.ttl.
ALLOWED_CATEGORIES = {
    Role.STANDARD: {"materiel"},
    Role.MAJEURE: {"materiel", "medicament", "dossier"},
}


class _Scripted:
    def __init__(self):
        self._replies = deque()

    def reply_with(self, *replies: dict | str | ServiceError) -> None:
        """Impose the next answers: a payload, raw text or an error to raise."""
        self._replies.extend(replies)

    def _answer(self, model: type[Contract], default: dict):
        reply = self._replies.popleft() if self._replies else default
        if isinstance(reply, ServiceError):
            raise reply
        return read_payload(model, reply if isinstance(reply, str) else json.dumps(reply))


class MockCommandParser(_Scripted):
    """Understands "Apporte <objet> à <lieu>"; asks for clarification otherwise."""

    _COMMAND = re.compile(
        r"\b(?:apporte|livre)[rz]?\s+(?:(?:une?|le|la|les|des|du)\s+|l')?(?P<item>.+?)"
        r"\s+(?:à|a|au|vers|dans)\s+(?:(?:la|le)\s+|l')?(?P<place>.+?)[\s.!?]*$",
        re.IGNORECASE,
    )
    _VAGUE = {"ca", "cela", "truc", "la_bas", "ici"}

    def parse(self, command: str) -> ParsedCommand:
        match = self._COMMAND.search(command)
        item, place = (
            None if not words or _slug(words) in self._VAGUE else words
            for words in (match.group("item", "place") if match else (None, None))
        )
        return self._answer(
            ParsedCommand,
            {
                "intent": "deliver",
                "item_query": item,
                "destination_query": place,
                "needs_clarification": not (item and place),
            },
        )


class MockSemanticService(_Scripted):
    """Fixed answers. Stock never changes: this is not a database."""

    def check(
        self, role: Role, item_query: str, destination_query: str, user_id: str = ""
    ) -> SemanticResponse:
        # "kit de pansement" is kit_pansement, "salle 204" is salle_204
        item_id = _slug(item_query).replace("_de_", "_").replace("demonstration", "demo")
        item, zone = ITEMS.get(item_id), ZONES.get(_slug(destination_query))
        return self._answer(SemanticResponse, self._decide(role, item, zone))

    def list_items(self) -> list[InventoryItem]:
        return [InventoryItem(**item) for item in ITEMS.values()]

    def _decide(self, role: Role, item: dict | None, zone: dict | None) -> dict:
        """PROVISIONAL reason codes: the shared list is still to be agreed."""
        refusal = {
            "allowed": False,
            "available": False,
            "item_id": item and item["item_id"],
            "quantity": 0,
            "pickup": None,
            "dropoff": None,
        }
        if item is None:
            return refusal | {"reason_code": "UNKNOWN_ITEM"}
        if zone is None:
            return refusal | {"reason_code": "UNKNOWN_LOCATION"}
        if item["category"] not in ALLOWED_CATEGORIES[role]:
            return refusal | {"reason_code": "NOT_ALLOWED"}
        if item["quantity"] <= item["reserved"]:
            return refusal | {"allowed": True, "reason_code": "OUT_OF_STOCK"}
        return {
            "allowed": True,
            "available": True,
            "item_id": item["item_id"],
            "quantity": 1,
            "pickup": ZONES[item["zone_id"]],
            "dropoff": zone,
            "reason_code": None,
        }


class MockStockService:
    """Reservations in memory, forgotten when the worker stops."""

    def __init__(self):
        self.free = {item_id: i["quantity"] - i["reserved"] for item_id, i in ITEMS.items()}
        self.delivered: list[str] = []
        self._reserved: dict[str, str] = {}
        self._errors = deque()

    def fail_next(self, *errors: ServiceError) -> None:
        """With a ServiceTimeout, the change is made but the answer is lost."""
        self._errors.extend(errors)

    def reserve(self, mission_id: str, item_id: str) -> bool:
        return self._call(self._reserve, mission_id, item_id)

    def release(self, mission_id: str) -> None:
        self._call(self._release, mission_id)

    def commit(self, mission_id: str) -> None:
        self._call(self._commit, mission_id)

    def _call(self, change, *args):
        error = self._errors.popleft() if self._errors else None
        if error and not isinstance(error, ServiceTimeout):
            raise error
        result = change(*args)
        if error:
            raise error
        return result

    def _reserve(self, mission_id: str, item_id: str) -> bool:
        if mission_id not in self._reserved:
            if self.free.get(item_id, 0) < 1:
                return False
            self.free[item_id] -= 1
            self._reserved[mission_id] = item_id
        return True

    def _release(self, mission_id: str) -> None:
        item_id = self._reserved.pop(mission_id, None)
        if item_id:
            self.free[item_id] += 1

    def _commit(self, mission_id: str) -> None:
        if self._reserved.pop(mission_id, None):
            self.delivered.append(mission_id)


class MockMissionPlanner(_Scripted):
    """Same results as intelligence/planner.py; a test compares them."""

    def build_plan(self, mission_id: str, verified: SemanticResponse, home: Location) -> Plan:
        plan = {"mission_id": mission_id, "status": "REJECTED", "reason_code": None, "steps": []}
        if not verified.allowed:
            plan["reason_code"] = verified.reason_code or "NOT_ALLOWED"
        elif not verified.available:
            plan["reason_code"] = verified.reason_code or "OUT_OF_STOCK"
        else:
            route = [
                ("NAVIGATE_PICKUP", verified.pickup),
                ("LOAD", verified.pickup),
                ("NAVIGATE_DROPOFF", verified.dropoff),
                ("UNLOAD", verified.dropoff),
                ("NAVIGATE_HOME", home),
            ]
            plan["status"] = "PLANNED"
            plan["steps"] = [
                {
                    "step_id": f"STEP-{order:02d}",
                    "order": order,
                    "type": step_type,
                    "zone_id": place.zone_id,
                    "target": place.pose.model_dump() if "NAVIGATE" in step_type else None,
                }
                for order, (step_type, place) in enumerate(route, start=1)
            ]
        return verify_plan(self._answer(Plan, plan), mission_id, verified, home)


@dataclass
class _Goal:
    step_id: str
    upcoming: deque
    status: NavigationStatus = NavigationStatus.ACCEPTED


class MockNavigationBridge:
    """Moves no robot and has no clock: each get_goal returns the next state.

    A goal is ACCEPTED, then RUNNING, then SUCCEEDED, unless a test decides:

        bridge.script("STEP-01", NavigationStatus.RUNNING)    # stays RUNNING...
        bridge.script("STEP-01", NavigationStatus.FAILED)     # ...until told otherwise
        bridge.script("STEP-03", ServiceTimeout(), NavigationStatus.SUCCEEDED)
        bridge.fail_next_send(ServiceUnavailable())
    """

    _FINAL = (NavigationStatus.SUCCEEDED, NavigationStatus.FAILED, NavigationStatus.CANCELED)

    def __init__(self):
        self.sent: list[NavigationGoal] = []
        self._goals: dict[str, _Goal] = {}
        self._scripts: dict[str, tuple] = {}
        self._send_error: ServiceError | None = None

    def script(self, step_id: str, *states: NavigationStatus | ServiceError) -> None:
        """Set what the next polls of this step return. The last state remains."""
        self._scripts[step_id] = states
        for goal in self._goals.values():
            if goal.step_id == step_id:
                goal.upcoming = deque(states)

    def fail_next_send(self, error: ServiceError) -> None:
        """With a ServiceTimeout, the goal is accepted but the answer is lost."""
        self._send_error = error

    def send_goal(self, goal: NavigationGoal) -> GoalState:
        error, self._send_error = self._send_error, None
        if error and not isinstance(error, ServiceTimeout):
            raise error
        # PROVISIONAL: sending a step again returns the same goal.
        goal_id = f"MOCK-{goal.mission_id}-{goal.step_id}"
        if goal_id not in self._goals:
            states = self._scripts.get(goal.step_id, (NavigationStatus.RUNNING, NavigationStatus.SUCCEEDED))
            self._goals[goal_id] = _Goal(goal.step_id, deque(states))
            self.sent.append(goal)
        if error:
            raise error
        return self._state(goal_id)

    def get_goal(self, goal_id: str) -> GoalState:
        goal = self._goals.get(goal_id)
        if goal is None:
            raise ServiceUnavailable(f"unknown goal {goal_id}")
        if goal.upcoming and goal.status not in self._FINAL:
            state = goal.upcoming.popleft()
            if isinstance(state, ServiceError):
                raise state
            goal.status = state
        return self._state(goal_id)

    def _state(self, goal_id: str) -> GoalState:
        answer = {"goal_id": goal_id, "status": self._goals[goal_id].status}
        return read_payload(GoalState, json.dumps(answer))


def _slug(text: str) -> str:
    """Turn "Médicament démo" into "medicament_demo"."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return "_".join(re.findall(r"[a-z0-9]+", ascii_text.lower()))
