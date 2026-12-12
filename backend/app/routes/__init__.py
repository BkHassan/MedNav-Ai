"""HTTP layer: read the request, call a service, return JSON."""

from flask import Flask

from . import auth, health, inventory, missions
from .guards import register_origin_check


def register_routes(app: Flask) -> None:
    register_origin_check(app)
    app.register_blueprint(health.bp, url_prefix="/api")
    app.register_blueprint(auth.bp, url_prefix="/api/auth")
    app.register_blueprint(missions.bp, url_prefix="/api/missions")
    app.register_blueprint(inventory.bp, url_prefix="/api/inventory")
