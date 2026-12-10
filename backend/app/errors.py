from werkzeug.exceptions import HTTPException


class ApiError(HTTPException):
    """An error with its own code, e.g. ApiError(401, "SESSION_EXPIRED", "...")."""

    def __init__(self, status: int, error_code: str, message: str):
        super().__init__(message)
        self.code = status
        self.error_code = error_code
