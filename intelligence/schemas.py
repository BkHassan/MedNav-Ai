from enum import Enum
from typing import Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- Contract B: parser outpu (hassan) t ----------
class Intent(str, Enum):
    DELIVER = "deliver"
    UNSUPPORTED = "unsupported"   # medical question, joke, etc. (propose in contracts/)


class ParsedCommand(Strict):
    intent: Intent
    item_query: Optional[str] = None
    destination_query: Optional[str] = None
    needs_clarification: bool
    clarification_question: Optional[str] = None   # propose in contracts/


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