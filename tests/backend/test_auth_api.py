"""Login, session and logout on MySQL, or SQLite without it."""

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.extensions import db
from app.models import Role, User, UserSession, utc_now


def code(response):
    return response.status_code, response.json["error"]["code"]


def change(app, statement):
    with app.app_context():
        db.session.execute(statement)
        db.session.commit()


def test_login_returns_the_user_and_a_protected_cookie(api):
    body = {"username": "sara.majeure", "password": "MedNav-dev-2026"}
    response = api.test_client().post("/api/auth/login", json=body)
    assert response.status_code == 200
    assert response.json == {
        "user_id": "USR-003",
        "username": "sara.majeure",
        "full_name": "Sara Démo",
        "role": "MAJEURE",
    }
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and "Max-Age=28800" in cookie


def test_session_persists_and_me_returns_the_account(log_in):
    browser = log_in()
    for _ in range(2):
        response = browser.get("/api/auth/me")
        assert (response.json["user_id"], response.json["role"]) == ("USR-001", "STANDARD")


def test_the_token_itself_is_not_stored(api, log_in):
    token = log_in().get_cookie("mednav_session", path="/api").value
    with api.app_context():
        assert token not in db.session.scalars(select(UserSession.token_hash)).all()


@pytest.mark.parametrize(
    ("username", "password"),
    [("amina.standard", "wrong"), ("nobody", "MedNav-dev-2026"), ("lina.standard", None)],
)
def test_invalid_credentials_all_get_the_same_answer(api, username, password):
    change(api, update(User).where(User.username == "lina.standard").values(active=False))
    body = {"username": username, "password": password or "MedNav-dev-2026"}
    response = api.test_client().post("/api/auth/login", json=body)
    assert code(response) == (401, "INVALID_CREDENTIALS")
    assert "Set-Cookie" not in response.headers


def test_logout_invalidates_a_copied_cookie_but_not_other_devices(api, log_in):
    phone, computer, thief = log_in(), log_in(), api.test_client()
    token = phone.get_cookie("mednav_session", path="/api").value
    thief.set_cookie("mednav_session", token, path="/api")
    assert thief.get("/api/auth/me").status_code == 200

    assert phone.post("/api/auth/logout").status_code == 204
    assert code(phone.get("/api/auth/me")) == (401, "UNAUTHENTICATED")
    assert code(thief.get("/api/auth/me")) == (401, "UNAUTHENTICATED")
    assert computer.get("/api/auth/me").status_code == 200


def test_expired_session_is_refused_then_login_works_again(api, log_in):
    browser = log_in()
    change(api, update(UserSession).values(expires_at=utc_now() - timedelta(seconds=1)))
    assert code(browser.get("/api/auth/me")) == (401, "SESSION_EXPIRED")
    assert code(browser.post("/api/missions", json={"command": "x"})) == (401, "SESSION_EXPIRED")

    assert log_in().get("/api/auth/me").status_code == 200
    with api.app_context():
        assert len(db.session.scalars(select(UserSession)).all()) == 1


def test_account_changes_apply_to_open_sessions(api, log_in):
    browser = log_in()
    change(api, update(User).where(User.id == 1).values(role=Role.MAJEURE))
    assert browser.get("/api/auth/me").json["role"] == "MAJEURE"
    change(api, update(User).where(User.id == 1).values(active=False))
    assert code(browser.get("/api/auth/me")) == (401, "UNAUTHENTICATED")
