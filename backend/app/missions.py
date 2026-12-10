"""Missions: creation, and the history shared by all accounts."""

from datetime import datetime

from flask import Blueprint, g
from flask_sqlalchemy.pagination import Pagination
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import contains_eager, joinedload, selectinload

from .auth import login_required
from .errors import ApiError
from .lifecycle import FINAL_STATUSES, SERVICE_ERROR
from .models import Mission, MissionEvent, MissionStatus, MissionStep, User, db
from .schemas import HistoryQuery, MissionRequest, read_idempotency_key, read_json, read_query

bp = Blueprint("missions", __name__)


@bp.post("")
@login_required
def create():
    command = read_json(MissionRequest).command
    mission, is_new = create_mission(g.user, command, read_idempotency_key())
    return {
        "mission_id": mission.public_id,
        "status": mission.status,
        "requested_by": mission.author.public_id,
    }, 201 if is_new else 200


@bp.get("")
@login_required
def history():
    query = read_query(HistoryQuery)
    page = list_missions(
        query.page,
        query.per_page,
        search=query.q,
        status=query.status,
        author_id=query.requested_by,
        since=query.since,
        until=query.until,
    )
    return {
        "items": [_summary(mission) for mission in page.items],
        "page": page.page,
        "per_page": page.per_page,
        "total": page.total,
        "pages": page.pages,
    }


@bp.get("/<mission_id>")
@login_required
def detail(mission_id: str):
    mission = get_mission(mission_id)
    if mission is None:
        raise ApiError(404, "MISSION_NOT_FOUND", "This mission does not exist.")
    return _summary(mission) | {
        "pickup_zone_id": mission.pickup_zone_id,
        "queued_at": _iso(mission.queued_at),
        "started_at": _iso(mission.started_at),
        "current_step_id": next((s.step_id for s in mission.steps if s.status == "RUNNING"), None),
        "steps": [_step(step) for step in mission.steps],
        "events": [_event(event) for event in mission.events],
    }


def _summary(mission: Mission) -> dict:
    return {
        "mission_id": mission.public_id,
        "status": mission.status,
        "is_final": mission.status in FINAL_STATUSES,
        "reason_code": mission.reason_code,
        "requested_by": mission.author.public_id,
        "author_name": mission.author.full_name,
        "command": mission.command_text,
        "item_query": mission.item_query,
        "item_id": mission.item_id,
        "destination_query": mission.destination_query,
        "dropoff_zone_id": mission.dropoff_zone_id,
        "delivered": mission.delivered,
        "created_at": _iso(mission.created_at),
        "finished_at": _iso(mission.finished_at),
    }


def _step(step: MissionStep) -> dict:
    return {
        "step_id": step.step_id,
        "order": step.step_order,
        "type": step.type,
        "zone_id": step.zone_id,
        "status": step.status,
        "navigation_status": step.navigation_status,
        "started_at": _iso(step.started_at),
        "finished_at": _iso(step.finished_at),
    }


def _event(event: MissionEvent) -> dict:
    return {
        "type": event.type,
        "source": event.source,
        "from_status": event.from_status,
        "to_status": event.to_status,
        "reason_code": event.reason_code,
        "step_id": event.step_id,
        # Technical details of service errors stay in MySQL.
        "message": None if event.type == SERVICE_ERROR else event.message,
        "created_at": _iso(event.created_at),
    }


def _iso(value: datetime | None) -> str | None:
    return value and value.isoformat()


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
