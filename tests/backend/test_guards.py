"""Guards, validation and inventory: no MySQL server needed."""

import pytest

from app import create_app
from app.integrations.inventory import InventoryItem
from app.models import Role, User
from app.routes.guards import role_required
from app.services import auth, missions

PUBLIC = {"health.health", "auth.login", "auth.logout", "static"}


@pytest.fixture
def signed_in(monkeypatch):
    user = User(id=4, username="nora", full_name="Nora", role=Role.STANDARD)
    monkeypatch.setattr(auth, "authenticate", lambda token: user)
    return user


def error(response):
    return response.status_code, response.json["error"]["code"]


def test_every_route_is_private_unless_listed(app, client):
    private = [rule for rule in app.url_map.iter_rules() if rule.endpoint not in PUBLIC]
    assert len(private) == 5
    for rule in private:
        method = (rule.methods - {"HEAD", "OPTIONS"}).pop()
        response = client.open(rule.rule.replace("<mission_id>", "MIS-0001"), method=method)
        assert error(response) == (401, "UNAUTHENTICATED"), rule


def test_role_required(app, signed_in):
    @app.get("/api/senior-only")
    @role_required(Role.MAJEURE)
    def senior_only():
        return {}

    client = app.test_client()
    assert error(client.get("/api/senior-only?role=MAJEURE")) == (403, "FORBIDDEN")
    signed_in.role = Role.MAJEURE
    assert client.get("/api/senior-only").status_code == 200


@pytest.mark.parametrize("origin", ["http://evil.example", "null"])
@pytest.mark.parametrize("path", ["/api/auth/login", "/api/auth/logout", "/api/missions"])
def test_changes_from_another_origin_are_refused(client, path, origin):
    response = client.post(path, json={}, headers={"Origin": origin})
    assert error(response) == (403, "FORBIDDEN_ORIGIN")


@pytest.mark.parametrize("origin", [None, "http://localhost:5173"])
def test_logout_without_session_succeeds_and_clears_the_cookie(client, origin):
    response = client.post("/api/auth/logout", headers={"Origin": origin} if origin else {})
    assert response.status_code == 204
    assert "mednav_session=;" in response.headers["Set-Cookie"]


def test_login_refuses_form_data(client):
    response = client.post("/api/auth/login", data={"username": "a", "password": "b"})
    assert error(response) == (415, "UNSUPPORTED_MEDIA_TYPE")


@pytest.mark.parametrize(
    "body",
    [
        [],
        {},
        {"username": "amina"},
        {"username": " ", "password": "hidden-value"},
        {"username": "amina", "password": 12345678},
        {"username": "amina", "password": "hidden-value", "role": "MAJEURE"},
        {"username": "amina", "password": "hidden-value\ud800"},
    ],
)
def test_malformed_login_is_refused_without_echoing_values(client, body):
    response = client.post("/api/auth/login", json=body)
    assert error(response) == (400, "VALIDATION_ERROR")
    assert "hidden-value" not in response.text


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"command": None},
        {"command": ""},
        {"command": "  \n"},
        {"command": 204},
        {"command": "x" * 301},
        {"command": "Apporte un kit", "requested_by": "USR-003"},
    ],
)
def test_invalid_command_is_refused(client, signed_in, monkeypatch, body):
    monkeypatch.setattr(missions, "create_mission", lambda *args: pytest.fail("created"))
    assert error(client.post("/api/missions", json=body)) == (400, "VALIDATION_ERROR")


@pytest.mark.parametrize(
    "query",
    [
        "page=0", "page=-1", "page=abc", "page=9999999999", "per_page=0", "per_page=101", "x=1",
        "q=", "q=%20%20", f"q={'k' * 101}", "status=DONE", "status=completed",
        "requested_by=4", "requested_by=USR-4", "requested_by=USR-0004", "requested_by=usr-004",
    ],
)
def test_invalid_history_query_is_refused(client, signed_in, query):
    assert error(client.get(f"/api/missions?{query}")) == (400, "VALIDATION_ERROR")


def test_inventory_without_a_source_is_unavailable(client, signed_in):
    assert error(client.get("/api/inventory")) == (503, "INVENTORY_UNAVAILABLE")


def test_inventory_comes_from_the_injected_reader(signed_in):
    item = {
        "item_id": "kit_pansement",
        "label": "Kit de pansement",
        "category": "materiel",
        "zone_id": "stock",
        "quantity": 15,
        "reserved": 2,
    }

    class Reader:
        def list_items(self):
            return [InventoryItem(**item)]

    client = create_app("testing", inventory=Reader()).test_client()
    assert client.get("/api/inventory").json == {"items": [item]}
    assert client.post("/api/inventory", json=item).status_code == 405
