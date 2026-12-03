"""Read-only view of the stock kept by the semantic service.

PROVISIONAL: the team has not agreed on an inventory contract yet. The fields
are those of the CdC class diagram (Equipement and Stock). This interface must
never change stock.
"""

from typing import Protocol

from .base import Contract, ServiceUnavailable


class InventoryItem(Contract):
    item_id: str
    label: str
    category: str
    zone_id: str
    quantity: int
    reserved: int


class InventoryReader(Protocol):
    def list_items(self) -> list[InventoryItem]:
        """Raises ServiceError."""


class InventoryNotConnected:
    """Used when no semantic service is configured."""

    def list_items(self) -> list[InventoryItem]:
        raise ServiceUnavailable("no semantic service is configured")
