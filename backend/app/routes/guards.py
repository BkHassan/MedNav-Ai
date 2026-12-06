"""Access checks made before a route runs."""

from functools import wraps

from flask import Flask, current_app, g, request

from ..errors import ApiError
from ..services import auth


def session_token() -> str | None:
    return request.cookies.get(current_app.config["SESSION_COOKIE_NAME"])


def login_required(view):
    """Set g.user from the session cookie, or answer 401."""

    @wraps(view)
    def guarded(*args, **kwargs):
        g.user = auth.authenticate(session_token())
        return view(*args, **kwargs)

    return guarded


def register_origin_check(app: Flask) -> None:
    """CSRF: refuse changes sent by another site. Completes SameSite=Lax."""

    @app.before_request
    def check_origin():
        origin = request.headers.get("Origin")
        if request.method in ("GET", "HEAD", "OPTIONS") or origin is None:
            return
        if origin != app.config["FRONTEND_ORIGIN"]:
            raise ApiError(403, "FORBIDDEN_ORIGIN", "Request sent from an unknown origin.")
