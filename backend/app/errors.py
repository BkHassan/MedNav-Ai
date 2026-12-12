from flask import Flask, json
from werkzeug.exceptions import HTTPException


class ApiError(HTTPException):
    """An error with its own code, e.g. ApiError(401, "SESSION_EXPIRED", "...")."""

    def __init__(self, status: int, error_code: str, message: str):
        super().__init__(message)
        self.code = status
        self.error_code = error_code


def register_error_handlers(app: Flask) -> None:
    # Flask logs unhandled exceptions, then passes them here as a generic 500.
    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        code = getattr(error, "error_code", None) or error.name.upper().replace(" ", "_")
        response = error.get_response()  # keeps headers such as Allow
        response.data = json.dumps({"error": {"code": code, "message": error.description}})
        response.content_type = "application/json"
        return response
