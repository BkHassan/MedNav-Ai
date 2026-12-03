from flask import Blueprint, current_app, g, jsonify

from ..models import User
from ..schemas import LoginRequest, read_json
from ..services import auth
from .guards import login_required, session_token

bp = Blueprint("auth", __name__)


@bp.post("/login")
def login():
    body = read_json(LoginRequest)
    config = current_app.config
    user, token = auth.log_in(body.username, body.password, config["SESSION_LIFETIME"])
    auth.log_out(session_token())  # the session this browser had before, if any

    response = jsonify(_user_json(user))
    response.set_cookie(
        config["SESSION_COOKIE_NAME"],
        token,
        max_age=config["SESSION_LIFETIME"],
        **_cookie_options(),
    )
    return response


@bp.get("/me")
@login_required
def me():
    return _user_json(g.user)


@bp.post("/logout")
def logout():
    auth.log_out(session_token())
    response = current_app.response_class(status=204)
    response.delete_cookie(current_app.config["SESSION_COOKIE_NAME"], **_cookie_options())
    return response


def _cookie_options() -> dict:
    config = current_app.config
    return {
        "path": "/api",
        "httponly": config["SESSION_COOKIE_HTTPONLY"],
        "samesite": config["SESSION_COOKIE_SAMESITE"],
        "secure": config["SESSION_COOKIE_SECURE"],
    }


def _user_json(user: User) -> dict:
    return {
        "user_id": user.public_id,
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
    }
