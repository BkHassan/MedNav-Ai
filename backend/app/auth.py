"""Login, session lookup and logout, and the guard of private routes."""

import hashlib
import secrets
from datetime import timedelta
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy import delete, select
from sqlalchemy.orm import joinedload
from werkzeug.security import check_password_hash, generate_password_hash

from .errors import ApiError
from .models import User, UserSession, db, utc_now
from .schemas import LoginRequest, read_json

bp = Blueprint("auth", __name__)


def session_token() -> str | None:
    return request.cookies.get(current_app.config["SESSION_COOKIE_NAME"])


def login_required(view):
    """Set g.user from the session cookie, or answer 401."""

    @wraps(view)
    def guarded(*args, **kwargs):
        g.user = authenticate(session_token())
        return view(*args, **kwargs)

    return guarded


@bp.post("/login")
def login():
    body = read_json(LoginRequest)
    config = current_app.config
    user, token = log_in(body.username, body.password, config["SESSION_LIFETIME"])
    log_out(session_token())  # the session this browser had before, if any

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
    log_out(session_token())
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


# Checked when the username is unknown, so both cases take the same time.
_UNUSED_HASH = generate_password_hash(secrets.token_hex())


def log_in(username: str, password: str, lifetime: timedelta) -> tuple[User, str]:
    """Open a session and return its user and secret token."""
    user = db.session.scalar(select(User).where(User.username == username))
    password_ok = check_password_hash(user.password_hash if user else _UNUSED_HASH, password)
    if not (user and password_ok and user.active):
        raise ApiError(401, "INVALID_CREDENTIALS", "Wrong username or password.")

    now = utc_now()
    db.session.execute(
        delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now)
    )
    token = secrets.token_urlsafe(32)
    db.session.add(
        UserSession(token_hash=_digest(token), user=user, created_at=now, expires_at=now + lifetime)
    )
    db.session.commit()
    return user, token


def authenticate(token: str | None) -> User:
    """Return the session's user, read from MySQL on every request."""
    session = token and db.session.scalar(
        select(UserSession)
        .where(UserSession.token_hash == _digest(token))
        .options(joinedload(UserSession.user))
    )
    if not session or not session.user.active:
        raise ApiError(401, "UNAUTHENTICATED", "Login required.")
    if session.expires_at <= utc_now():
        raise ApiError(401, "SESSION_EXPIRED", "The session has expired.")
    return session.user


def log_out(token: str | None) -> None:
    """Invalidate the session. Harmless if it no longer exists."""
    if token:
        db.session.execute(delete(UserSession).where(UserSession.token_hash == _digest(token)))
        db.session.commit()


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
