from flask import Blueprint

bp = Blueprint("health", __name__)


@bp.get("/health")
def health():
    """The backend is up. Says nothing about MySQL or the other services."""
    return {"status": "ok"}
