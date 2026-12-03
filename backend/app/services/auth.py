"""Login, session lookup and logout."""

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import joinedload
from werkzeug.security import check_password_hash, generate_password_hash

from ..errors import ApiError
from ..extensions import db
from ..models import User, UserSession, utc_now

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
