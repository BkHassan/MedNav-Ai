from datetime import timedelta

import pytest

from app import create_app
from app.config import ConfigError, load_config

SETTINGS = {
    "SECRET_KEY": "x" * 32,
    "DATABASE_URL": "mysql+pymysql://user:password@localhost/mednav",
    "FRONTEND_ORIGIN": "http://localhost:5173",
}


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    for name, value in SETTINGS.items():
        monkeypatch.setenv(name, value)


def test_development_is_the_default():
    app = create_app()
    assert app.config["LOG_LEVEL"] == "DEBUG"
    assert app.config["SQLALCHEMY_DATABASE_URI"] == SETTINGS["DATABASE_URL"]
    assert not app.testing


def test_app_env_selects_the_configuration(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    assert create_app().config["SESSION_COOKIE_SECURE"] is True


def test_testing_ignores_the_developer_environment():
    app = create_app("testing")
    assert app.testing
    assert app.config["SECRET_KEY"] != SETTINGS["SECRET_KEY"]


def test_unknown_environment_is_refused():
    with pytest.raises(ConfigError, match="APP_ENV"):
        load_config("staging")


@pytest.mark.parametrize("name", SETTINGS)
@pytest.mark.parametrize("value", [None, " "])
def test_missing_setting_is_refused(monkeypatch, name, value):
    monkeypatch.delenv(name) if value is None else monkeypatch.setenv(name, value)
    with pytest.raises(ConfigError, match=name):
        load_config("development")


def test_production_refuses_a_short_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "change-me")
    with pytest.raises(ConfigError, match="SECRET_KEY"):
        load_config("production")


@pytest.mark.parametrize(
    "origin", ["*", "http://*", "localhost:5173", "http://localhost:5173/app"]
)
def test_invalid_frontend_origin_is_refused(monkeypatch, origin):
    monkeypatch.setenv("FRONTEND_ORIGIN", origin)
    with pytest.raises(ConfigError, match="FRONTEND_ORIGIN"):
        load_config("development")


def test_trailing_slash_is_removed_from_the_origin(monkeypatch):
    monkeypatch.setenv("FRONTEND_ORIGIN", "http://localhost:5173/")
    assert load_config("development").FRONTEND_ORIGIN == "http://localhost:5173"


def test_session_duration_is_configurable(monkeypatch):
    monkeypatch.delenv("SESSION_HOURS", raising=False)
    assert load_config("development").SESSION_LIFETIME == timedelta(hours=8)
    monkeypatch.setenv("SESSION_HOURS", "2")
    assert load_config("development").SESSION_LIFETIME == timedelta(hours=2)
    monkeypatch.setenv("SESSION_HOURS", "0")
    with pytest.raises(ConfigError, match="SESSION_HOURS"):
        load_config("development")
