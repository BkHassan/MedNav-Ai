from flask import Blueprint, current_app

from ..errors import ApiError
from ..integrations.base import ServiceError
from .guards import login_required

bp = Blueprint("inventory", __name__)


@bp.get("")
@login_required
def inventory():
    reader = current_app.extensions["inventory"]
    unavailable = ApiError(503, "INVENTORY_UNAVAILABLE", "The inventory is unavailable.")
    if reader is None:
        raise unavailable
    try:
        items = reader.list_items()
    except ServiceError:
        raise unavailable from None
    return {"items": [item.model_dump() for item in items]}
