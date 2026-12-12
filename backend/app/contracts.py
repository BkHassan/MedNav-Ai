"""Contracts B to E: the answers of the services, checked strictly."""

from typing import Annotated, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .models import NavigationStatus


class ServiceError(Exception):
    """An external service did not give a usable answer."""


class ServiceUnavailable(ServiceError):
    """The service cannot be reached or reports a failure."""


class ServiceTimeout(ServiceError):
    """No answer in time. The service may still have processed the request."""


class InvalidPayload(ServiceError):
    """The answer does not respect the contract."""


class Contract(BaseModel):
    """Strict: no unknown field, no type conversion, no infinite number."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, frozen=True)


# Limits of the MySQL columns: a longer value could never be saved.
Name = Annotated[str, Field(min_length=1, max_length=255)]
Code = Annotated[str, Field(min_length=1, max_length=64)]
C = TypeVar("C", bound=Contract)


def read_payload(model: type[C], body: str | bytes) -> C:
    """Validate a JSON body received from a service."""
    try:
        return model.model_validate_json(body)
    except ValidationError as error:
        raise InvalidPayload(f"{model.__name__}: {describe(error)}") from None


def describe(error: ValidationError) -> str:
    """Field names and reasons only: the values may include a password."""
    return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'body'}: {e['msg']}" for e in error.errors())


# --- Contract B: the LLM turns a French command into words, nothing more


class ParsedCommand(Contract):
    intent: Literal["deliver"]
    item_query: Name | None
    destination_query: Name | None
    needs_clarification: bool

    @model_validator(mode="after")
    def _is_complete(self):
        if not self.needs_clarification and not (self.item_query and self.destination_query):
            raise ValueError("item and destination are required without clarification")
        return self


# --- Contract C: item, permission, stock and verified poses


class Pose(Contract):
    frame: Literal["map"]
    x: float
    y: float
    yaw: float


class Location(Pose):
    zone_id: Code

    @property
    def pose(self) -> Pose:
        return Pose(frame=self.frame, x=self.x, y=self.y, yaw=self.yaw)


class SemanticResponse(Contract):
    allowed: bool
    available: bool
    item_id: Name | None
    quantity: int = Field(ge=0)
    pickup: Location | None
    dropoff: Location | None
    reason_code: Code | None

    @model_validator(mode="after")
    def _is_complete(self):
        # Allowed and available, but a place may still be unresolved: the
        # semantic module then sends no pose and a code (DESTINATION_NOT_FOUND,
        # POSE_NOT_FOUND). Complete without a code, or incomplete with one.
        if self.allowed and self.available:
            complete = bool(self.item_id and self.quantity and self.pickup and self.dropoff)
            if complete == bool(self.reason_code):
                raise ValueError("an accepted request is complete and has no refusal code")
        return self


# --- Plan: verified places in, ordered steps out. The PlanResult of
# intelligence/schemas.py, not in the CdC contracts yet.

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


# --- Contract D: navigation goals sent to the internal ROS Bridge


class NavigationGoal(Contract):
    """Body of POST /internal/navigation/goals."""

    mission_id: Name
    step_id: Name
    target: Pose


class GoalState(Contract):
    """PROVISIONAL: the CdC gives the statuses, but not the field names."""

    goal_id: Code
    status: Annotated[NavigationStatus, Field(strict=False)]


# --- Inventory: read-only view of the stock kept by the semantic service.
# PROVISIONAL: no inventory contract is agreed yet. The fields are those of the
# CdC class diagram (Equipement and Stock). Nothing here changes stock.


class InventoryItem(Contract):
    item_id: str
    label: str
    category: str
    zone_id: str
    quantity: int
    reserved: int
