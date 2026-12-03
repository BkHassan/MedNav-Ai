"""Missions: creation and the history shared by all accounts."""

from flask_sqlalchemy.pagination import Pagination
from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from ..extensions import db
from ..models import Mission, MissionEvent, MissionStatus, User


def create_mission(author: User, command: str) -> Mission:
    """Save a CREATED mission and its first event. The worker takes over from there."""
    mission = Mission(author=author, command_text=command, status=MissionStatus.CREATED)
    mission.events.append(MissionEvent(type="STATUS", to_status=MissionStatus.CREATED))
    db.session.add(mission)
    db.session.commit()
    return mission


def list_missions(page: int = 1, per_page: int = 20) -> Pagination:
    """Every account's missions, newest first, with their authors."""
    query = select(Mission).options(joinedload(Mission.author)).order_by(Mission.id.desc())
    return db.paginate(query, page=page, per_page=per_page, max_per_page=100, error_out=False)


def get_mission(public_id: str) -> Mission | None:
    """Find "MIS-0001" with its author, ordered steps and events."""
    number = public_id.removeprefix("MIS-")
    if not (number.isascii() and number.isdigit()):
        return None
    mission = db.session.scalar(
        select(Mission)
        .where(Mission.id == int(number))
        .options(
            joinedload(Mission.author),
            selectinload(Mission.steps),
            selectinload(Mission.events),
        )
    )
    # Only the canonical spelling is valid: not "1" nor "MIS-1".
    return mission if mission and mission.public_id == public_id else None
