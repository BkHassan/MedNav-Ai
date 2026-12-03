import json
import logging
import sys

from app.logging import JsonFormatter

FRONTEND = "http://localhost:5173"


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json == {"status": "ok"}


def test_unknown_route_returns_json(client):
    response = client.get("/api/unknown")
    assert response.status_code == 404
    assert response.json["error"]["code"] == "NOT_FOUND"


def test_wrong_method_returns_json_and_keeps_allow_header(client):
    response = client.post("/api/health")
    assert response.status_code == 405
    assert response.json["error"]["code"] == "METHOD_NOT_ALLOWED"
    assert "GET" in response.headers["Allow"]


def test_unexpected_error_hides_its_details(app, caplog):
    @app.get("/api/crash")
    def crash():
        raise RuntimeError("private detail")

    app.config["PROPAGATE_EXCEPTIONS"] = False
    response = app.test_client().get("/api/crash")

    assert response.status_code == 500
    assert response.json["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "private detail" not in response.text
    assert "private detail" in caplog.text


def test_cors_allows_the_frontend_with_credentials(client):
    response = client.options(
        "/api/health",
        headers={"Origin": FRONTEND, "Access-Control-Request-Method": "GET"},
    )
    assert response.headers["Access-Control-Allow-Origin"] == FRONTEND
    assert response.headers["Access-Control-Allow-Credentials"] == "true"


def test_cors_ignores_other_origins(client):
    response = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "Access-Control-Allow-Origin" not in response.headers


def test_requests_are_logged_without_query_string(client, caplog):
    client.get("/api/health?token=private")
    record = next(r for r in caplog.records if r.message == "request")
    assert record.context["path"] == "/api/health"
    assert record.context["status"] == 200
    assert "private" not in JsonFormatter().format(record)


def test_log_lines_are_json_with_the_exception():
    try:
        raise ValueError("échec")
    except ValueError:
        record = logging.LogRecord(
            "app", logging.ERROR, __file__, 1, "Mission %s", ("MIS-0001",), sys.exc_info()
        )
    entry = json.loads(JsonFormatter().format(record))
    assert entry["level"] == "ERROR"
    assert entry["message"] == "Mission MIS-0001"
    assert "ValueError: échec" in entry["exception"]
