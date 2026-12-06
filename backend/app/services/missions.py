"""Missions: creation and the history shared by all accounts."""

from datetime import datetime

from flask_sqlalchemy.pagination import Pagination
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import contains_eager, joinedload, selectinload

from ..errors import ApiError
from ..extensions import db
from ..models import Mission, MissionEvent, MissionStatus, User


def create_mission(author: User, command: str, key: str | None = None) -> tuple[Mission, bool]:
    """Save a CREATED mission; the worker takes over from there.

    With the same key, the same author gets the first mission back instead of a
    second one. The boolean tells whether the mission is new.
    """
    author_id = author.id
    mission = _same_request(author_id, key, command)
    if mission:
        return mission, False
    created = MissionStatus.CREATED
    mission = Mission(author=author, command_text=command, status=created, idempotency_key=key)
    mission.events.append(
        MissionEvent(type="STATUS", source=author.public_id, to_status=created)
    )
    db.session.add(mission)
    try:
        db.session.commit()
    except IntegrityError:  # the same request arrived twice at once
        db.session.rollback()
        mission = _same_request(author_id, key, command)
        if mission is None:
            raise
        return mission, False
    return mission, True


def list_missions(
    page: int = 1,
    per_page: int = 20,
    *,
    search: str | None = None,
    status: MissionStatus | None = None,
    author_id: int | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> Pagination:
    """Every account's missions, newest first, with their authors.

    search looks for the text in the command, the item, the destination and
    the author's name; % and _ are taken literally.
    """
    query = (
        select(Mission)
        .join(Mission.author)
        .options(contains_eager(Mission.author))
        .order_by(Mission.id.desc())
    )
    if status is not None:
        query = query.where(Mission.status == status)
    if author_id is not None:
        query = query.where(Mission.requested_by == author_id)
    if since is not None:
        query = query.where(Mission.created_at >= since)
    if until is not None:
        query = query.where(Mission.created_at < until)
    if search:
        searched = (
            Mission.command_text,
            Mission.item_query,
            Mission.item_id,
            Mission.destination_query,
            Mission.dropoff_zone_id,
            User.full_name,
        )
        query = query.where(or_(*(column.contains(search, autoescape=True) for column in searched)))
    return db.paginate(query, page=page, per_page=per_page, max_per_page=100, error_out=False)


def get_mission(public_id: str) -> Mission | None:
    """Find "MIS-0001" with its author, ordered steps and events."""
    number = public_id.removeprefix("MIS-")
    if not (number.isascii() and number.isdigit() and len(number) <= 10):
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


def _same_request(author_id: int, key: str | None, command: str) -> Mission | None:
    if key is None:
        return None
    mission = db.session.scalar(
        select(Mission).where(Mission.requested_by == author_id, Mission.idempotency_key == key)
    )
    if mission and mission.command_text != command:
        raise ApiError(409, "IDEMPOTENCY_CONFLICT", "This key was used for another command.")
    return mission
