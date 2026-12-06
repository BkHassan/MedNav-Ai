"""Mission endpoints on MySQL, or SQLite without it."""

from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models import MissionStatus, MissionStep
from app.services.missions import get_mission

COMMAND = {"command": "Apporte un kit de pansement a la salle 204"}


def test_creation_returns_the_official_response(log_in):
    response = log_in("nora.majeure").post("/api/missions", json=COMMAND)
    assert response.status_code == 201
    body = response.json
    assert body.pop("mission_id").startswith("MIS-")
    assert body == {"status": "CREATED", "requested_by": "USR-004"}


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


def test_history_search_looks_in_the_command_item_destination_and_author(api, log_in):
    standard, senior = log_in("amina.standard"), log_in("sara.majeure")
    kit = standard.post("/api/missions", json=COMMAND).json["mission_id"]
    gloves = senior.post("/api/missions", json={"command": "Apporte des gants"}).json["mission_id"]
    standard.post("/api/missions", json={"command": "Livre 100% des compresses au bureau"})
    with api.app_context():
        mission = get_mission(gloves)
        mission.item_query, mission.dropoff_zone_id = "gants nitrile", "salle_201"
        db.session.commit()

    def found(query):
        return [m["mission_id"] for m in standard.get(f"/api/missions?{query}").json["items"]]

    assert found("q=PANSEMENT") == [kit]
    assert found("q=nitrile") == found("q=salle_201") == found("q=Sara") == [gloves]
    assert found("q=%20pansement%20") == [kit]  # surrounding spaces are ignored
    assert len(found("q=100%25")) == 1
    assert found("q=0_%25") == []  # % and _ are literal, not wildcards
    assert found("q=absent") == []


def test_history_filters_by_status_and_author_and_combines_them(api, log_in):
    standard, senior = log_in("amina.standard"), log_in("sara.majeure")
    ids = [b.post("/api/missions", json=COMMAND).json["mission_id"] for b in (standard, senior, standard)]
    with api.app_context():
        get_mission(ids[2]).status = MissionStatus.REJECTED
        db.session.commit()

    def found(query):
        page = senior.get(f"/api/missions?{query}").json
        return [m["mission_id"] for m in page["items"]], page["total"]

    assert found("requested_by=USR-001") == ([ids[2], ids[0]], 2)
    assert found("status=REJECTED") == ([ids[2]], 1)
    assert found("status=CREATED&requested_by=USR-001") == ([ids[0]], 1)
    assert found("status=CREATED&requested_by=USR-003&q=pansement") == ([ids[1]], 1)
    assert found("requested_by=USR-999") == ([], 0)


def test_history_of_one_day_uses_the_bounds_sent_by_react(api, log_in):
    browser = log_in()
    ids = [browser.post("/api/missions", json=COMMAND).json["mission_id"] for _ in range(3)]
    day = datetime(2026, 12, 5, 23, 0, tzinfo=timezone.utc)  # midnight in Casablanca (UTC+1)
    with api.app_context():
        for mission_id, created in zip(ids, [day - timedelta(seconds=1), day, day + timedelta(hours=23)]):
            get_mission(mission_id).created_at = created
        db.session.commit()

    def found(query):
        return [m["mission_id"] for m in browser.get(f"/api/missions?{query}").json["items"]]

    since, until = "2026-12-05T23:00:00.000Z", "2026-12-06T23:00:00%2B00:00"
    assert found(f"since={since}&until={until}") == [ids[2], ids[1]]  # newest first
    assert found(f"until={since}") == [ids[0]]
    assert found(f"since={until}") == []
