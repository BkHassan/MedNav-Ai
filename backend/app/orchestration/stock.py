"""Close reservations from the event journal, so a lost answer is retried.

delivered                  -> commit
FAILED or REJECTED         -> release (both happen only before loading)
INTERRUPTED, not delivered -> nothing: the load is still on the robot (CdC 3.2)
"""

import logging

from sqlalchemy import or_, select

from ..extensions import db
from ..integrations.base import ServiceError
from ..integrations.stock import StockService
from ..models import Mission, MissionEvent, MissionStatus
from ..services.lifecycle import STOCK, add_event, record_service_error

logger = logging.getLogger(__name__)

STOCK_REQUESTED = "STOCK_REQUESTED"
STOCK_RESERVED = "STOCK_RESERVED"
STOCK_REFUSED = "STOCK_REFUSED"
STOCK_RELEASED = "STOCK_RELEASED"
STOCK_COMMITTED = "STOCK_COMMITTED"


def settle_stock(stock: StockService) -> None:
    """Commit or release what is due. Failures are retried at the next call."""
    requested = Mission.events.any(MissionEvent.type == STOCK_REQUESTED)
    settled = Mission.events.any(
        MissionEvent.type.in_((STOCK_REFUSED, STOCK_RELEASED, STOCK_COMMITTED))
    )
    due = or_(
        Mission.delivered.is_(True),
        Mission.status.in_((MissionStatus.FAILED, MissionStatus.REJECTED)),
    )
    missions = db.session.scalars(
        select(Mission).where(requested, ~settled, due).order_by(Mission.id)
    ).all()
    for mission in missions:
        try:
            if mission.delivered:
                stock.commit(mission.public_id)
                add_event(mission, STOCK_COMMITTED, STOCK)
            else:
                stock.release(mission.public_id)
                add_event(mission, STOCK_RELEASED, STOCK)
            db.session.commit()
        except ServiceError as error:
            logger.warning(
                "stock not settled, will retry",
                extra={"context": {"mission_id": mission.public_id, "error": repr(error)}},
            )
            record_service_error(mission, STOCK, error)
            db.session.commit()
