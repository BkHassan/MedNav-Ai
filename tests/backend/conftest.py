import os
import re
from pathlib import Path

import pytest
from dotenv import dotenv_values
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app import create_app
from app.extensions import db

ROOT = Path(__file__).resolve().parents[2]

# The only setting tests take from a developer's .env.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or dotenv_values(ROOT / ".env").get(
    "TEST_DATABASE_URL"
)


def _run_sql_file(connection, name):
    sql = re.sub(r"--.*", "", (ROOT / "database" / name).read_text(encoding="utf-8"))
    for statement in filter(str.strip, sql.split(";")):
        connection.exec_driver_sql(statement)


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


@pytest.fixture
def api(mysql_app):
    """The app on MySQL with the seed users. Each request gets its own context."""
    with mysql_app.app_context(), db.engine.begin() as connection:
        _run_sql_file(connection, "seed.sql")
    yield mysql_app
    with mysql_app.app_context():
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
