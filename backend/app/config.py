import os
from datetime import timedelta
from urllib.parse import urlsplit

MIN_SECRET_LENGTH = 32
SERVICES = ("llm", "semantic", "planner", "navigation")


class ConfigError(RuntimeError):
    """The environment is missing a setting or holds an unsafe one."""


class Config:
    TESTING = False
    LOG_LEVEL = "INFO"
    MAX_CONTENT_LENGTH = 16 * 1024
    # Replace connections that MySQL closed while the backend was idle.
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    NAVIGATION_TIMEOUT = timedelta(minutes=10)  # for one step
    SESSION_LIFETIME = timedelta(hours=8)
    SESSION_COOKIE_NAME = "mednav_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False

    def __init__(self):
        self.SECRET_KEY = _required("SECRET_KEY")
        self.SQLALCHEMY_DATABASE_URI = _required("DATABASE_URL")
        self.FRONTEND_ORIGIN = _origin(_required("FRONTEND_ORIGIN"))
        self.SESSION_LIFETIME = _hours("SESSION_HOURS", default=self.SESSION_LIFETIME)
        # e.g. {"llm": "mock"}. An empty value means "not connected".
        self.BACKENDS = {
            name: os.environ.get(f"{name.upper()}_BACKEND", "").strip() for name in SERVICES
        }


class DevelopmentConfig(Config):
    LOG_LEVEL = "DEBUG"
    # Keep JSON errors even with --debug; the traceback goes to the log.
    PROPAGATE_EXCEPTIONS = False


class TestingConfig(Config):
    """Fixed values, so tests never depend on a developer's .env."""

    TESTING = True
    BACKENDS = {}

    def __init__(self):
        self.SECRET_KEY = "testing-only"
        self.SQLALCHEMY_DATABASE_URI = os.environ.get(
            "TEST_DATABASE_URL",
            "mysql+pymysql://mednav:change-me@localhost:3306/mednav_test?charset=utf8mb4",
        )
        self.FRONTEND_ORIGIN = "http://localhost:5173"


class ProductionConfig(Config):
    SESSION_COOKIE_SECURE = True

    def __init__(self):
        super().__init__()
        if len(self.SECRET_KEY) < MIN_SECRET_LENGTH:
            raise ConfigError(
                f"SECRET_KEY must have at least {MIN_SECRET_LENGTH} characters in production"
            )
        if "mock" in self.BACKENDS.values():
            raise ConfigError("Mocks return fictitious data and are refused in production")


CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def load_config(env: str | None = None) -> Config:
    env = env or os.environ.get("APP_ENV") or "development"
    if env not in CONFIGS:
        raise ConfigError(f"APP_ENV must be one of {', '.join(CONFIGS)}, not {env!r}")
    return CONFIGS[env]()


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is not set (see .env.example)")
    return value


def _hours(name: str, default: timedelta) -> timedelta:
    value = os.environ.get(name, "").strip()
    if not value:
        return default
    if not (value.isascii() and value.isdigit() and 1 <= int(value) <= 24 * 30):
        raise ConfigError(f"{name} must be a whole number of hours between 1 and 720")
    return timedelta(hours=int(value))


def _origin(value: str) -> str:
    """Accept one exact origin: a wildcard is unsafe with credentials."""
    url = urlsplit(value.rstrip("/"))
    is_origin = url.scheme in ("http", "https") and url.netloc and "*" not in url.netloc
    if not is_origin or url.geturl() != f"{url.scheme}://{url.netloc}":
        raise ConfigError("FRONTEND_ORIGIN must look like http://localhost:5173")
    return url.geturl()
