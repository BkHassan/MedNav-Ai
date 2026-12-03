"""Deterministic planner: verified places in, ordered steps out.

The output is the PlanResult of intelligence/schemas.py. It is not in the CdC
contracts yet.
"""

from typing import Literal, Protocol

from .base import Code, Contract, InvalidPayload, Name
from .semantic import Location, Pose, SemanticResponse

StepType = Literal["NAVIGATE_PICKUP", "LOAD", "NAVIGATE_DROPOFF", "UNLOAD", "NAVIGATE_HOME"]


class PlanStep(Contract):
    step_id: Name
    order: int
    type: StepType
    zone_id: Code
    target: Pose | None  # only for navigation steps


class Plan(Contract):
    mission_id: Name
    status: Literal["PLANNED", "REJECTED"]
    reason_code: Code | None
    steps: list[PlanStep]


class MissionPlanner(Protocol):
    def build_plan(self, mission_id: str, verified: SemanticResponse, home: Location) -> Plan:
        """Raises ServiceError. Implementations return verify_plan(...)."""


def verify_plan(plan: Plan, mission_id: str, verified: SemanticResponse, home: Location) -> Plan:
    """Refuse a plan that is incomplete or uses a place nobody verified."""
    expected = []
    if plan.status == "PLANNED":
        if not (verified.allowed and verified.available):
            raise InvalidPayload("Plan: built for a refused request")
        pickup, dropoff = verified.pickup, verified.dropoff
        expected = [
            (1, "NAVIGATE_PICKUP", pickup.zone_id, pickup.pose),
            (2, "LOAD", pickup.zone_id, None),
            (3, "NAVIGATE_DROPOFF", dropoff.zone_id, dropoff.pose),
            (4, "UNLOAD", dropoff.zone_id, None),
            (5, "NAVIGATE_HOME", home.zone_id, home.pose),
        ]
    steps = [(step.order, step.type, step.zone_id, step.target) for step in plan.steps]
    if plan.mission_id != mission_id or steps != expected:
        raise InvalidPayload("Plan: does not match the mission and its verified places")
    if len({step.step_id for step in plan.steps}) != len(plan.steps):
        raise InvalidPayload("Plan: duplicate step_id")
    return plan
