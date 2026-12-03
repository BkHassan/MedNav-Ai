from flask import Blueprint, current_app

from ..errors import ApiError
from ..integrations.base import ServiceError
from .guards import login_required

bp = Blueprint("inventory", __name__)


@bp.get("")
@login_required
def inventory():
    try:
        items = current_app.extensions["inventory"].list_items()
    except ServiceError:
        raise ApiError(503, "INVENTORY_UNAVAILABLE", "The inventory is unavailable.") from None
    return {"items": [item.model_dump() for item in items]}
