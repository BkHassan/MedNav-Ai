"""The only place where mission, step and navigation statuses change.

Three different things:
- Mission.status: the mission lifecycle of CdC 6.3
- MissionStep.status: one step of the plan, virtual ones included
- MissionStep.navigation_status: the last state given by the ROS Bridge (contract D)

Nothing here commits: the caller commits the change and its event together.
See backend/docs/mission-lifecycle.md.
"""

import logging
from contextlib import contextmanager
from datetime import datetime

from sqlalchemy import select

from ..extensions import db
from ..integrations.base import InvalidPayload, ServiceError, ServiceTimeout
from ..models import (
    Mission,
    MissionEvent,
    MissionStatus,
    MissionStep,
    NavigationStatus,
    StepStatus,
    utc_now,
)

logger = logging.getLogger(__name__)

S = MissionStatus
N = NavigationStatus

# Sources of events, besides a user's public id
WORKER, OPERATOR = "WORKER", "OPERATOR"
LLM, SEMANTIC, PLANNER, STOCK, ROS_BRIDGE = "LLM", "SEMANTIC", "PLANNER", "STOCK", "ROS_BRIDGE"

SERVICE_ERROR = "SERVICE_ERROR"

TRANSITIONS = {
    S.CREATED: {S.INTERPRETING},
    S.INTERPRETING: {S.VALIDATING, S.REJECTED, S.FAILED},
    S.VALIDATING: {S.QUEUED, S.REJECTED, S.FAILED},
    S.QUEUED: {S.TO_PICKUP},
    S.TO_PICKUP: {S.PICKING_UP, S.FAILED},
    S.PICKING_UP: {S.TO_DESTINATION},
    S.TO_DESTINATION: {S.DELIVERING, S.INTERRUPTED},
    S.DELIVERING: {S.RETURNING},
    S.RETURNING: {S.COMPLETED, S.INTERRUPTED},
}
FINAL_STATUSES = frozenset(S) - TRANSITIONS.keys()

# What a navigation state means for its step
STEP_STATUS = {
    N.ACCEPTED: StepStatus.RUNNING,
    N.RUNNING: StepStatus.RUNNING,
    N.SUCCEEDED: StepStatus.SUCCEEDED,
    N.FAILED: StepStatus.FAILED,
    N.CANCELED: StepStatus.CANCELED,
}
NAVIGATION_ORDER = {N.ACCEPTED: 0, N.RUNNING: 1, N.SUCCEEDED: 2, N.FAILED: 2, N.CANCELED: 2}


class InvalidTransition(Exception):
    """The mission cannot go from its current status to this one."""


def transition(
    mission: Mission,
    status: MissionStatus,
    source: str,
    reason: str | None = None,
    message: str | None = None,
    *,
    step_id: str | None = None,
) -> None:
    """Change the mission status and record who caused it and why."""
    # Read again under a row lock: another process may have moved the mission.
    db.session.flush()  # refresh would drop a change not sent yet
    db.session.refresh(mission, ["status"], with_for_update=True)
    previous = mission.status
    if status not in TRANSITIONS.get(previous, ()):
        raise InvalidTransition(f"{mission.public_id}: {previous} to {status}")
    if status == S.COMPLETED and not _is_accomplished(mission):
        raise InvalidTransition(f"{mission.public_id}: delivery or return not confirmed")

    now = utc_now()
    mission.status = status
    mission.reason_code = reason
    if status == S.QUEUED:
        mission.queued_at = now
    elif status == S.TO_PICKUP:
        mission.started_at = now
    elif status in FINAL_STATUSES:
        mission.finished_at = now
    db.session.add(
        MissionEvent(
            mission_id=mission.id,
            type="STATUS",
            source=source,
            from_status=previous,
            to_status=status,
            reason_code=reason,
            step_id=step_id,
            message=message,
        )
    )


def set_step_status(
    mission: Mission, step: MissionStep, status: StepStatus, source: str, now: datetime
) -> None:
    """Start or end a step. A step that has ended never changes again."""
    if step.status == status or step.finished_at:
        return
    step.status = status
    step.started_at = step.started_at or now
    if status != StepStatus.RUNNING:
        step.finished_at = now
    add_event(mission, "STEP", source, step_id=step.step_id, message=f"{step.type}: {status}")


def record_navigation(
    mission: Mission, step: MissionStep, status: NavigationStatus, now: datetime
) -> bool:
    """Apply a state received from the ROS Bridge. False if it brings nothing new.

    Repeated states, states older than the known one, and anything received
    after the step has ended are ignored.
    """
    known = step.navigation_status
    if status == known:
        return False
    if step.finished_at or (known and NAVIGATION_ORDER[status] < NAVIGATION_ORDER[known]):
        logger.warning(
            "late navigation state ignored",
            extra={
                "context": {
                    "mission_id": mission.public_id,
                    "step_id": step.step_id,
                    "known": known,
                    "received": status,
                }
            },
        )
        return False
    step.navigation_status = status
    add_event(mission, "NAVIGATION", ROS_BRIDGE, step_id=step.step_id, message=status)
    set_step_status(mission, step, STEP_STATUS[status], ROS_BRIDGE, now)
    return True


def add_event(mission: Mission, event_type: str, source: str, **details) -> None:
    """Record something other than a mission status change."""
    db.session.add(MissionEvent(mission_id=mission.id, type=event_type, source=source, **details))


@contextmanager
def calling(source: str):
    """Attach the name of the called service to its errors."""
    try:
        yield
    except ServiceError as error:
        error.source = source
        raise


def record_service_error(
    mission: Mission, source: str, error: ServiceError, step_id: str | None = None
) -> None:
    """Journal a service error, once while the same one repeats."""
    reason = service_reason(error)
    last = db.session.scalar(
        select(MissionEvent)
        .where(MissionEvent.mission_id == mission.id, MissionEvent.source == source)
        .order_by(MissionEvent.id.desc())
        .limit(1)
    )
    if last and (last.type, last.reason_code, last.step_id) == (SERVICE_ERROR, reason, step_id):
        return
    add_event(
        mission, SERVICE_ERROR, source, reason_code=reason, step_id=step_id, message=repr(error)
    )


def service_reason(error: ServiceError) -> str:
    if isinstance(error, ServiceTimeout):
        return "SERVICE_TIMEOUT"
    return "INVALID_RESPONSE" if isinstance(error, InvalidPayload) else "SERVICE_UNAVAILABLE"


def _is_accomplished(mission: Mission) -> bool:
    """Delivered, and every step succeeded, including the return to base."""
    return (
        mission.delivered
        and any(step.type == "NAVIGATE_HOME" for step in mission.steps)
        and all(step.status == StepStatus.SUCCEEDED for step in mission.steps)
    )
