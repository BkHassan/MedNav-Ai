"""Contract E: stock changes, made by the semantic service only.

PROVISIONAL: the CdC gives the flow and the single owner, not the operations.
See backend/docs/semantic-service.md, section Stock. One mission reserves one unit (CdC 3.1).
All operations are idempotent by mission_id.
"""

from typing import Protocol


class StockService(Protocol):
    """All methods raise ServiceError."""

    def reserve(self, mission_id: str, item_id: str) -> bool:
        """Reserve one unit. False if no unit is free."""

    def release(self, mission_id: str) -> None:
        """Cancel the reservation, if there is one."""

    def commit(self, mission_id: str) -> None:
        """The unit was delivered: remove it from the stock."""
