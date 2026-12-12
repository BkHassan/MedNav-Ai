from enum import Enum
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, StrictBool


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- LLM answer (internal to the parser) ----------
class Intent(str, Enum):
    DELIVER = "deliver"
    UNSUPPORTED = "unsupported"   # medical question, joke, etc. Never leaves the parser.


class ParsedCommand(Strict):
    """What the LLM must return. parse_command turns it into ContractB."""
    intent: Intent
    item_query: Optional[str] = None
    destination_query: Optional[str] = None
    needs_clarification: StrictBool               # "false" (string) is refused
    clarification_question: Optional[str] = None  # not in contract B: dropped


# ---------- Contract B (CdC 7.3): the only output of the parser ----------
class ContractB(Strict):
    intent: Literal["deliver"]
    item_query: Optional[str]
    destination_query: Optional[str]
    needs_clarification: StrictBool


# ---------- Contract C: semantic service output (yahia) ----------
class Pose(Strict):
    frame: Literal["map"]
    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)
    yaw: float = Field(allow_inf_nan=False)


class Location(Pose):
    zone_id: str


class SemanticResponse(Strict):
    allowed: bool
    available: bool
    item_id: Optional[str] = None
    quantity: int = 0
    pickup: Optional[Location] = None
    dropoff: Optional[Location] = None
    reason_code: Optional[str] = None


# ---------- Planner output ----------
class StepType(str, Enum):
    NAVIGATE_PICKUP = "NAVIGATE_PICKUP"
    LOAD = "LOAD"
    NAVIGATE_DROPOFF = "NAVIGATE_DROPOFF"
    UNLOAD = "UNLOAD"
    NAVIGATE_HOME = "NAVIGATE_HOME"


class Step(Strict):
    step_id: str                      # "STEP-01"...
    order: int
    type: StepType
    zone_id: str
    target: Optional[Pose] = None     # only navigation steps have a pose


class PlanResult(Strict):
    mission_id: str
    status: Literal["PLANNED", "REJECTED"]
    reason_code: Optional[str] = None
    steps: list[Step] = []