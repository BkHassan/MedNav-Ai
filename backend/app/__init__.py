import logging

from flask import Flask, current_app, json, request
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from . import auth, missions
from .clients import build_service
from .config import load_config
from .contracts import ServiceError
from .errors import ApiError
from .models import db


def create_app(env: str | None = None, inventory=None) -> Flask:
    """Build the application. `env` overrides the APP_ENV variable."""
    app = Flask(__name__)
    app.config.from_object(load_config(env))

    logging.basicConfig(level=app.config["LOG_LEVEL"])
    db.init_app(app)
    CORS(
        app,
        resources={r"/api/*": {"origins": [app.config["FRONTEND_ORIGIN"]]}},
        supports_credentials=True,  # the session cookie must reach the API
    )
    # list_items() -> list[InventoryItem]; None when no semantic service is configured.
    app.extensions["inventory"] = inventory or build_service("semantic", app.config["BACKENDS"])

    app.before_request(_check_origin)
    # Flask logs unhandled exceptions, then passes them here as a generic 500.
    app.register_error_handler(HTTPException, _error_json)
    app.register_blueprint(auth.bp, url_prefix="/api/auth")
    app.register_blueprint(missions.bp, url_prefix="/api/missions")
    app.add_url_rule("/api/inventory", "inventory", auth.login_required(_inventory))
    return app


def _check_origin():
    """CSRF: refuse changes sent by another site. Completes SameSite=Lax."""
    origin = request.headers.get("Origin")
    if request.method in ("GET", "HEAD", "OPTIONS") or origin is None:
        return
    if origin != current_app.config["FRONTEND_ORIGIN"]:
        raise ApiError(403, "FORBIDDEN_ORIGIN", "Request sent from an unknown origin.")


def _error_json(error: HTTPException):
    code = getattr(error, "error_code", None) or error.name.upper().replace(" ", "_")
    response = error.get_response()  # keeps headers such as Allow
    response.data = json.dumps({"error": {"code": code, "message": error.description}})
    response.content_type = "application/json"
    return response


def _inventory():
    reader = current_app.extensions["inventory"]
    unavailable = ApiError(503, "INVENTORY_UNAVAILABLE", "The inventory is unavailable.")
    if reader is None:
        raise unavailable
    try:
        items = reader.list_items()
    except ServiceError:
        raise unavailable from None
    return {"items": [item.model_dump() for item in items]}
