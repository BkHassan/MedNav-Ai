"""Validation of what React sends."""

from typing import Annotated, TypeVar

from flask import request
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from .errors import ApiError

COMMAND_MAX_LENGTH = 300  # same limit as intelligence/parser.py


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("must not be blank")
    return value


Text = Annotated[str, AfterValidator(_not_blank)]


class Payload(BaseModel):
    # Unknown fields, such as a role or a user_id, are refused.
    model_config = ConfigDict(extra="forbid")


class LoginRequest(Payload):
    username: Text = Field(max_length=64)
    password: str = Field(min_length=1)


class MissionRequest(Payload):
    command: Text = Field(max_length=COMMAND_MAX_LENGTH)


class PageQuery(Payload):
    page: int = Field(default=1, ge=1, le=1_000_000)
    per_page: int = Field(default=20, ge=1, le=100)


P = TypeVar("P", bound=Payload)


def read_json(model: type[P]) -> P:
    return _validate(model, request.get_json())


def read_idempotency_key() -> str | None:
    key = request.headers.get("Idempotency-Key")
    if key is not None and not (1 <= len(key) <= 64 and key.isascii() and key.isprintable()):
        raise ApiError(400, "VALIDATION_ERROR", "Idempotency-Key: 1 to 64 ASCII characters")
    return key


def read_query(model: type[P]) -> P:
    return _validate(model, request.args.to_dict())


def _validate(model: type[P], data) -> P:
    try:
        return model.model_validate(data)
    except ValidationError as error:
        # Field names and reasons only: the values may include a password.
        message = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'body'}: {e['msg']}" for e in error.errors()
        )
        raise ApiError(400, "VALIDATION_ERROR", message) from None
