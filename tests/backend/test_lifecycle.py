"""Mission, step and navigation statuses, on MySQL, or SQLite without it."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.extensions import db
from app.integrations.base import InvalidPayload, ServiceTimeout, ServiceUnavailable
from app.models import (
    Mission,
    MissionEvent,
    MissionStatus,
    MissionStep,
    NavigationStatus,
    StepStatus,
    utc_now,
)
from app.services.lifecycle import (
    InvalidTransition,
    record_navigation,
    record_service_error,
    transition,
)

# Written by hand from CdC 6.3, 3.2 and figure 8, not read from the code.
ALLOWED = """
    CREATED > INTERPRETING
    INTERPRETING > VALIDATING REJECTED FAILED
    VALIDATING > QUEUED REJECTED FAILED
    QUEUED > TO_PICKUP
    TO_PICKUP > PICKING_UP FAILED
    PICKING_UP > TO_DESTINATION
    TO_DESTINATION > DELIVERING INTERRUPTED
    DELIVERING > RETURNING
    RETURNING > COMPLETED INTERRUPTED
    COMPLETED >
    REJECTED >
    FAILED >
    INTERRUPTED >
"""
TABLE = {
    start.strip(): ends.split()
    for start, ends in (line.split(">") for line in ALLOWED.strip().splitlines())
}
ROUTE = ["NAVIGATE_PICKUP", "LOAD", "NAVIGATE_DROPOFF", "UNLOAD", "NAVIGATE_HOME"]
PAIRS = [(start, end) for start in TABLE for end in MissionStatus]
NOW = utc_now()
ACCEPTED, RUNNING, SUCCEEDED, FAILED, CANCELED = NavigationStatus


@pytest.fixture
def context(api):
    with api.app_context():
        yield


def new_mission(status="CREATED", delivered=True, step_status=StepStatus.SUCCEEDED):
    mission = Mission(requested_by=1, command_text="x", status=MissionStatus(status))
    mission.delivered = delivered
    mission.steps = [
        MissionStep(
            step_id=f"STEP-{n:02d}", step_order=n, type=kind, zone_id="z", status=step_status
        )
        for n, kind in enumerate(ROUTE, start=1)
    ]
    db.session.add(mission)
    db.session.commit()
    return mission


def events(mission):
    query = select(MissionEvent).where(MissionEvent.mission_id == mission.id)
    return db.session.scalars(query.order_by(MissionEvent.id)).all()


def test_the_table_covers_every_status():
    assert set(TABLE) == set(MissionStatus)


@pytest.mark.parametrize(("start", "end"), [p for p in PAIRS if p[1] in TABLE[p[0]]])
def test_allowed_transition_is_recorded(context, start, end):
    mission = new_mission(start)
    transition(mission, end, "WORKER", "EXAMPLE", "why")
    db.session.commit()
    assert mission.status == end
    [event] = events(mission)
    assert (event.from_status, event.to_status) == (start, end)
    assert (event.source, event.reason_code, event.message) == ("WORKER", "EXAMPLE", "why")
    assert bool(mission.finished_at) == (TABLE[end] == [])
    assert bool(mission.queued_at) == (end == "QUEUED")
    assert bool(mission.started_at) == (end == "TO_PICKUP")


@pytest.mark.parametrize("start", TABLE)
def test_forbidden_transitions_change_nothing(context, start):
    mission = new_mission(start)
    for end in set(MissionStatus) - set(TABLE[start]):
        with pytest.raises(InvalidTransition):
            transition(mission, end, "WORKER")
    db.session.commit()
    assert mission.status == start
    assert events(mission) == []


@pytest.mark.parametrize(
    ("delivered", "home"),
    [(False, "SUCCEEDED"), (True, None), (True, "RUNNING"), (True, "FAILED"), (True, "CANCELED")],
)
def test_completed_needs_delivery_and_return(context, delivered, home):
    mission = new_mission("RETURNING", delivered)
    mission.steps[-1].status = StepStatus(home) if home else None
    with pytest.raises(InvalidTransition, match="not confirmed"):
        transition(mission, MissionStatus.COMPLETED, "WORKER")


def test_a_past_event_is_kept_when_the_status_changes(context):
    mission = new_mission("INTERPRETING")
    transition(mission, MissionStatus.VALIDATING, "WORKER")
    db.session.commit()
    first = events(mission)[0]
    before = (first.id, first.from_status, first.to_status, first.created_at)
    transition(mission, MissionStatus.REJECTED, "SEMANTIC", "NOT_ALLOWED")
    db.session.commit()
    first = events(mission)[0]
    assert (first.id, first.from_status, first.to_status, first.created_at) == before
    assert len(events(mission)) == 2


# --- ROS navigation states


@pytest.mark.parametrize(
    ("received", "step_status"),
    [
        (ACCEPTED, "RUNNING"),
        (RUNNING, "RUNNING"),
        (SUCCEEDED, "SUCCEEDED"),
        (FAILED, "FAILED"),
        (CANCELED, "CANCELED"),
    ],
)
def test_navigation_state_changes_the_step_but_not_the_mission(context, received, step_status):
    mission = new_mission("TO_PICKUP", step_status=None)
    step = mission.steps[0]
    assert record_navigation(mission, step, received, NOW)
    db.session.commit()
    assert (step.navigation_status, step.status) == (received, step_status)
    assert step.started_at == NOW
    assert step.finished_at == (None if step_status == "RUNNING" else NOW)
    assert mission.status == "TO_PICKUP"
    assert [(e.type, e.source, e.step_id) for e in events(mission)] == [
        ("NAVIGATION", "ROS_BRIDGE", "STEP-01"),
        ("STEP", "ROS_BRIDGE", "STEP-01"),
    ]


@pytest.mark.parametrize(
    ("received", "kept"),
    [
        ([ACCEPTED, ACCEPTED, RUNNING, RUNNING], [ACCEPTED, RUNNING]),
        ([RUNNING, ACCEPTED], [RUNNING]),
        ([ACCEPTED, SUCCEEDED, RUNNING, SUCCEEDED], [ACCEPTED, SUCCEEDED]),
        ([SUCCEEDED, FAILED], [SUCCEEDED]),
        ([FAILED, SUCCEEDED], [FAILED]),
        ([CANCELED, SUCCEEDED], [CANCELED]),
    ],
)
def test_repeated_and_late_states_are_ignored(context, received, kept):
    mission = new_mission("TO_PICKUP", step_status=None)
    step = mission.steps[0]
    for minute, state in enumerate(received):
        record_navigation(mission, step, state, NOW + timedelta(minutes=minute))
        db.session.commit()
    assert step.navigation_status == kept[-1]
    assert [e.message for e in events(mission) if e.type == "NAVIGATION"] == kept


def test_success_received_after_a_timeout_is_ignored(context):
    mission = new_mission("FAILED", delivered=False, step_status=StepStatus.FAILED)
    step = mission.steps[0]
    step.navigation_status, step.finished_at = RUNNING, NOW
    assert not record_navigation(mission, step, SUCCEEDED, NOW)
    assert (step.status, step.navigation_status) == ("FAILED", "RUNNING")


# --- Service errors


def test_repeated_service_error_is_recorded_once(context):
    mission = new_mission("TO_PICKUP")
    for error in [
        ServiceTimeout(),
        ServiceTimeout(),
        ServiceUnavailable("down"),
        InvalidPayload("bad"),
        ServiceTimeout(),
    ]:
        record_service_error(mission, "ROS_BRIDGE", error, "STEP-01")
    record_service_error(mission, "STOCK", ServiceTimeout())
    assert [(e.source, e.reason_code) for e in events(mission)] == [
        ("ROS_BRIDGE", "SERVICE_TIMEOUT"),
        ("ROS_BRIDGE", "SERVICE_UNAVAILABLE"),
        ("ROS_BRIDGE", "INVALID_RESPONSE"),
        ("ROS_BRIDGE", "SERVICE_TIMEOUT"),
        ("STOCK", "SERVICE_TIMEOUT"),
    ]
