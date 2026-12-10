"""Read-only view of the stock kept by the semantic service.

PROVISIONAL: the team has not agreed on an inventory contract yet. The fields
are those of the CdC class diagram (Equipement and Stock). This interface must
never change stock.
"""

from .base import Contract


class InventoryItem(Contract):
    item_id: str
    label: str
    category: str
    zone_id: str
    quantity: int
    reserved: int

