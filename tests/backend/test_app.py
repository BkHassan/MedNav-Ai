import threading

import worker

FRONTEND = "http://localhost:5173"


def test_unknown_route_returns_json(client):
    response = client.get("/api/unknown")
    assert response.status_code == 404
    assert response.json["error"]["code"] == "NOT_FOUND"


def test_wrong_method_returns_json_and_keeps_allow_header(client):
    response = client.post("/api/auth/me")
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
        "/api/auth/me",
        headers={"Origin": FRONTEND, "Access-Control-Request-Method": "GET"},
    )
    assert response.headers["Access-Control-Allow-Origin"] == FRONTEND
    assert response.headers["Access-Control-Allow-Credentials"] == "true"


def test_cors_ignores_other_origins(client):
    response = client.get("/api/auth/me", headers={"Origin": "http://evil.example"})
    assert "Access-Control-Allow-Origin" not in response.headers


def test_worker_starts_with_every_service_then_stops(app, monkeypatch, caplog):
    class Lock:
        def acquire(self):
            return True

    loops, intake_started = [], threading.Event()

    def loop(app, action, stop):
        loops.append(action.__name__)
        if threading.current_thread() is not threading.main_thread():
            return intake_started.set()
        assert intake_started.wait(5)
        raise KeyboardInterrupt  # Ctrl+C stops the worker

    app.config["BACKENDS"] = dict.fromkeys(("llm", "semantic", "planner", "navigation"), "mock")
    monkeypatch.setattr(worker, "load_dotenv", lambda path: None)
    monkeypatch.setattr(worker.sys, "argv", ["worker.py"])
    monkeypatch.setattr(worker, "create_app", lambda: app)
    monkeypatch.setattr(worker, "WorkerLock", Lock)
    monkeypatch.setattr(worker, "_loop", loop)
    caplog.set_level("INFO")

    worker.main()

    assert sorted(loops) == ["execute", "run_once"]
    assert "worker started with" in caplog.text and "worker stopped" in caplog.text
