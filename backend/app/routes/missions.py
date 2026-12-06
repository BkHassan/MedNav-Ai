from datetime import datetime

from flask import Blueprint, g

from ..errors import ApiError
from ..models import Mission, MissionEvent, MissionStep
from ..schemas import HistoryQuery, MissionRequest, read_idempotency_key, read_json, read_query
from ..services import missions
from ..services.lifecycle import FINAL_STATUSES, SERVICE_ERROR
from .guards import login_required

bp = Blueprint("missions", __name__)


@bp.post("")
@login_required
def create():
    command = read_json(MissionRequest).command
    mission, is_new = missions.create_mission(g.user, command, read_idempotency_key())
    return {
        "mission_id": mission.public_id,
        "status": mission.status,
        "requested_by": mission.author.public_id,
    }, 201 if is_new else 200


@bp.get("")
@login_required
def history():
    query = read_query(HistoryQuery)
    page = missions.list_missions(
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
    mission = missions.get_mission(mission_id)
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
