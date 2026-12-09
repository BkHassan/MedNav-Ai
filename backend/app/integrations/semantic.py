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
        # Allowed and available, but a place may still be unresolved: the
        # semantic module then sends no pose and a code (DESTINATION_NOT_FOUND,
        # POSE_NOT_FOUND). Complete without a code, or incomplete with one.
        if self.allowed and self.available:
            complete = bool(self.item_id and self.quantity and self.pickup and self.dropoff)
            if complete == bool(self.reason_code):
                raise ValueError("an accepted request is complete and has no refusal code")
        return self


class SemanticService(InventoryReader, Protocol):
    def check(
        self, role: Role, item_query: str, destination_query: str, user_id: str = ""
    ) -> SemanticResponse:
        """Raises ServiceError. `role` and `user_id` come from the session, never from React.

        Contract C defines the response only; the request follows Yahya's
        contracts/semantic_request.schema.json.
        """
