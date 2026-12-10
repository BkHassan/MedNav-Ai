import os
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app import create_app
from app.extensions import db
from app.integrations.services import build_home, build_service
from app.orchestration.executor import Executor
from app.orchestration.intake import Intake
from app.orchestration.stock import settle_stock

ROOT = Path(__file__).resolve().parents[2]

# The only setting tests take from a developer's .env.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or dotenv_values(ROOT / ".env").get(
    "TEST_DATABASE_URL"
)


def _run_sql_file(connection, name):
    sql = re.sub(r"--.*", "", (ROOT / "database" / name).read_text(encoding="utf-8"))
    for statement in filter(str.strip, sql.split(";")):
        connection.exec_driver_sql(statement)


class Worker:
    """The worker's own code for the configured services, one round at a time."""

    def __init__(self, app, backends):
        service = {name: build_service(name, backends, True) for name in (*backends, "stock")}
        self.app, self.bridge, self.stock = app, service["navigation"], service["stock"]
        self.intake = Intake(
            service["llm"], service["semantic"], service["planner"], self.stock, build_home(backends)
        )
        self.executor = Executor(self.bridge, app.config["NAVIGATION_TIMEOUT"])

    def step(self):
        for action in (self.intake.run_once, self.executor.run_once, self._settle):
            with self.app.app_context():
                action()

    def _settle(self):
        settle_stock(self.stock)


@pytest.fixture
def run_sql_file():
    return _run_sql_file


@pytest.fixture
def app():
    return create_app("testing")


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture(scope="session")
def mysql_app():
    """Rebuild the MySQL test database from schema.sql."""
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL is not set")
    if not (make_url(TEST_DATABASE_URL).database or "").endswith("_test"):
        pytest.fail("TEST_DATABASE_URL must name a database ending in _test")

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TEST_DATABASE_URL", TEST_DATABASE_URL)
        app = create_app("testing")
    with app.app_context():
        with db.engine.begin() as connection:
            for table in reversed(db.metadata.sorted_tables):
                connection.execute(text(f"DROP TABLE IF EXISTS {table.name}"))
            _run_sql_file(connection, "schema.sql")
    return app


@pytest.fixture
def session(mysql_app):
    """A database session on empty tables."""
    with mysql_app.app_context():
        yield db.session
        _empty_tables()


@pytest.fixture(scope="session")
def database_app(request):
    """MySQL if configured. Otherwise SQLite in memory, which checks the Python
    logic but neither schema.sql nor MySQL's constraints and locks."""
    if TEST_DATABASE_URL:
        return request.getfixturevalue("mysql_app")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TEST_DATABASE_URL", "sqlite://")
        app = create_app("testing")
    with app.app_context():
        db.create_all()
        with db.engine.connect() as connection:
            connection.connection.driver_connection.create_function(
                "UTC_TIMESTAMP", 1, lambda _: f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S.%f}"
            )
    return app


@pytest.fixture
def api(database_app):
    """The app with the seed users. Each request gets its own context."""
    with database_app.app_context(), db.engine.begin() as connection:
        _run_sql_file(connection, "seed.sql")
    yield database_app
    with database_app.app_context():
        _empty_tables()


@pytest.fixture
def log_in(api):
    """Return a new browser logged in as a seed user."""

    def _log_in(username="amina.standard"):
        client = api.test_client()
        body = {"username": username, "password": "MedNav-dev-2026"}
        assert client.post("/api/auth/login", json=body).status_code == 200
        return client

    return _log_in


def _empty_tables():
    db.session.rollback()
    for table in reversed(db.metadata.sorted_tables):
        db.session.execute(table.delete())
    db.session.commit()
