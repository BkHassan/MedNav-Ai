"""Mission endpoints on a real MySQL database."""

from datetime import datetime, timedelta

from app.extensions import db
from app.models import MissionStatus, MissionStep
from app.services.missions import get_mission

COMMAND = {"command": "Apporte un kit de pansement a la salle 204"}


def test_creation_returns_the_official_response(log_in):
    response = log_in("nora.majeure").post("/api/missions", json=COMMAND)
    assert response.status_code == 201
    mission_id = response.json.pop("mission_id")
    assert mission_id.startswith("MIS-")
    assert response.json == {"status": "CREATED", "requested_by": "USR-004"}


def test_detail_of_a_new_mission(log_in):
    browser = log_in()
    mission_id = browser.post("/api/missions", json=COMMAND).json["mission_id"]
    mission = browser.get(f"/api/missions/{mission_id}").json
    assert mission["command"] == COMMAND["command"]
    assert (mission["requested_by"], mission["author_name"]) == ("USR-001", "Amina Démo")
    assert datetime.fromisoformat(mission["created_at"]).utcoffset() == timedelta(0)
    assert mission["steps"] == []
    assert [(e["from_status"], e["to_status"]) for e in mission["events"]] == [(None, "CREATED")]


def test_detail_shows_steps_in_order_and_the_error(api, log_in):
    browser = log_in()
    mission_id = browser.post("/api/missions", json=COMMAND).json["mission_id"]
    with api.app_context():
        mission = get_mission(mission_id)
        mission.status = MissionStatus.FAILED
        mission.reason_code = "EXAMPLE"
        mission.steps = [
            MissionStep(step_id=f"STEP-0{n}", step_order=n, type="LOAD", zone_id="stock")
            for n in (2, 1)
        ]
        db.session.commit()
    mission = browser.get(f"/api/missions/{mission_id}").json
    assert (mission["status"], mission["reason_code"]) == ("FAILED", "EXAMPLE")
    assert [step["step_id"] for step in mission["steps"]] == ["STEP-01", "STEP-02"]


def test_unknown_mission(log_in):
    response = log_in().get("/api/missions/MIS-999999")
    assert response.status_code == 404
    assert response.json["error"]["code"] == "MISSION_NOT_FOUND"


def test_history_is_shared_between_accounts_and_paginated(log_in):
    standard, senior = log_in("amina.standard"), log_in("sara.majeure")
    ids = [b.post("/api/missions", json=COMMAND).json["mission_id"] for b in (standard, senior, standard)]

    first = standard.get("/api/missions?per_page=2").json
    assert (first["total"], first["pages"], first["page"]) == (3, 2, 1)
    assert [m["mission_id"] for m in first["items"]] == [ids[2], ids[1]]
    assert [m["requested_by"] for m in first["items"]] == ["USR-001", "USR-003"]
    assert senior.get("/api/missions?per_page=2").json == first
    assert [m["mission_id"] for m in senior.get("/api/missions?page=2&per_page=2").json["items"]] == [ids[0]]
    assert senior.get("/api/missions?page=9").json["items"] == []
