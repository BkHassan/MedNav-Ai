import logging

from flask import Flask

from .config import load_config
from .errors import register_error_handlers
from .extensions import cors, db
from .integrations.inventory import InventoryNotConnected, InventoryReader
from .integrations.services import build_service
from .routes import register_routes


def create_app(env: str | None = None, inventory: InventoryReader | None = None) -> Flask:
    """Build the application. `env` overrides the APP_ENV variable."""
    app = Flask(__name__)
    app.config.from_object(load_config(env))

    logging.basicConfig(level=app.config["LOG_LEVEL"])
    db.init_app(app)
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": [app.config["FRONTEND_ORIGIN"]]}},
        supports_credentials=True,  # the session cookie must reach the API
    )
    app.extensions["inventory"] = (
        inventory or build_service("semantic", app.config["BACKENDS"]) or InventoryNotConnected()
    )
    register_error_handlers(app)
    register_routes(app)
    return app
