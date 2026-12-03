"""Contract C: item, permission, stock and verified poses."""

from typing import Literal, Protocol

from pydantic import Field, model_validator

from ..models import Role
from .base import Code, Contract, Name
from .inventory import InventoryReader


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
        if self.allowed and self.available:
            if not (self.item_id and self.quantity and self.pickup and self.dropoff):
                raise ValueError("an accepted request needs item, quantity, pickup and dropoff")
            if self.reason_code:
                raise ValueError("an accepted request has no refusal code")
        return self


class SemanticService(InventoryReader, Protocol):
    def check(self, role: Role, item_query: str, destination_query: str) -> SemanticResponse:
        """Raises ServiceError. `role` comes from the session, never from React.

        PROVISIONAL: contract C defines the response only, not this request.
        """
