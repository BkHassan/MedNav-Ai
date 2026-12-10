"""Relationships, constraints and history on a real MySQL database."""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DatabaseError, IntegrityError
from werkzeug.security import generate_password_hash

from app.models import Mission, MissionEvent, MissionStatus, MissionStep, Role, User
from app.services.missions import get_mission, list_missions
from worker import WorkerLock


@pytest.fixture
def nurse(session):
    return add_user(session, "nurse")


def add_user(session, username, role=Role.STANDARD):
    user = User(
        username=username,
        full_name=username.title(),
        role=role,
        password_hash=generate_password_hash("secret"),
    )
    session.add(user)
    session.commit()
    return user


def add_mission(session, author, **values):
    mission = Mission(author=author, command_text="Apporte un kit à la salle 204", **values)
    session.add(mission)
    session.commit()
    return mission


def step(order, **values):
    values = {"step_id": f"STEP-{order:02d}", "type": "LOAD", "zone_id": "stock"} | values
    return MissionStep(step_order=order, **values)


def test_mission_is_persisted_with_author_and_utc_timestamp(session, nurse):
    mission_id = add_mission(session, nurse).id
    session.expire_all()
    mission = session.get(Mission, mission_id)
    assert mission.author.username == "nurse"
    assert mission.command_text == "Apporte un kit à la salle 204"
    assert mission.status is MissionStatus.CREATED
    assert mission.delivered is False
    assert mission.created_at.utcoffset().total_seconds() == 0
    assert nurse.missions == [mission]


def test_detail_returns_ordered_steps_and_events(session, nurse):
    mission = add_mission(session, nurse)
    mission.steps = [step(2), step(1, x=2.0, y=3.0, yaw=0.0)]
    session.add(MissionEvent(mission=mission, type="STATUS", source="WORKER", to_status=MissionStatus.CREATED))
    session.flush()
    session.add(
        MissionEvent(
            mission=mission,
            type="STATUS", source="WORKER",
            from_status=MissionStatus.CREATED,
            to_status=MissionStatus.INTERPRETING,
        )
    )
    session.commit()
    public_id = mission.public_id
    session.expire_all()

    found = get_mission(public_id)
    assert [s.step_id for s in found.steps] == ["STEP-01", "STEP-02"]
    assert [e.to_status for e in found.events] == ["CREATED", "INTERPRETING"]
    assert found.steps[0].status is None


def test_history_is_shared_paginated_and_newest_first(session, nurse):
    senior = add_user(session, "senior", Role.MAJEURE)
    ids = [add_mission(session, author).id for author in (nurse, senior, nurse)]

    page = list_missions(page=1, per_page=2)
    assert page.total == 3
    assert [(m.id, m.author.username) for m in page] == [(ids[2], "nurse"), (ids[1], "senior")]
    assert [m.id for m in list_missions(page=2, per_page=2)] == [ids[0]]


def test_only_the_canonical_mission_id_is_found(session, nurse):
    mission = add_mission(session, nurse)
    assert get_mission(mission.public_id) is mission
    for wrong in (str(mission.id), f"MIS-0{mission.id:04d}", "MIS-", "MIS-x", "MIS-999999999999"):
        assert get_mission(wrong) is None


def test_username_is_unique(session, nurse):
    with pytest.raises(IntegrityError):
        add_user(session, "NURSE")


def test_mission_needs_an_existing_author(session):
    session.add(Mission(requested_by=999999, command_text="x"))
    with pytest.raises(IntegrityError):
        session.commit()


@pytest.mark.parametrize("duplicate", [{"step_id": "STEP-01"}, {"step_order": 1}])
def test_step_id_and_order_are_unique_in_a_mission(session, nurse, duplicate):
    second = step(2)
    for name, value in duplicate.items():
        setattr(second, name, value)
    with pytest.raises(IntegrityError, match="Duplicate entry"):
        add_mission(session, nurse, steps=[step(1), second])


def test_two_missions_can_use_the_same_step_ids(session, nurse):
    add_mission(session, nurse, steps=[step(1)])
    add_mission(session, nurse, steps=[step(1)])


def test_partial_pose_is_refused(session, nurse):
    with pytest.raises(DatabaseError, match="ck_mission_steps_pose"):
        add_mission(session, nurse, steps=[step(1, x=2.0)])


def test_unknown_status_is_refused_by_mysql(session, nurse):
    add_mission(session, nurse)
    with pytest.raises(DatabaseError):
        session.execute(text("UPDATE missions SET status = 'PAUSED'"))


def test_records_with_history_cannot_be_deleted(session, nurse):
    mission = add_mission(session, nurse, events=[MissionEvent(type="STATUS", source="WORKER")])
    for record in (nurse, mission):
        session.delete(record)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_events_are_append_only(session, nurse):
    mission = add_mission(session, nurse, events=[MissionEvent(type="STATUS", source="WORKER")])
    mission.events[0].message = "rewritten"
    with pytest.raises(RuntimeError, match="append-only"):
        session.commit()
    session.rollback()
    session.delete(mission.events[0])
    with pytest.raises(RuntimeError, match="append-only"):
        session.commit()


def test_seed_creates_both_roles(session, run_sql_file):
    run_sql_file(session.connection(), "seed.sql")
    users = session.scalars(select(User).order_by(User.id)).all()
    assert [u.public_id for u in users] == ["USR-001", "USR-002", "USR-003", "USR-004"]
    assert {u.role for u in users} == {Role.STANDARD, Role.MAJEURE}
    assert users[0].full_name == "Amina Démo"


def test_only_one_worker_can_run(session):
    first, second = WorkerLock(), WorkerLock()
    try:
        assert first.acquire() and first.is_held()
        assert not second.acquire() and not second.is_held()
    finally:
        first.close()
        second.close()
