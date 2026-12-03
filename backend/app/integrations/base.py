"""What all service clients share: errors and payload validation."""

from typing import Annotated, TypeVar

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class ServiceError(Exception):
    """An external service did not give a usable answer."""


class ServiceUnavailable(ServiceError):
    """The service cannot be reached or reports a failure."""


class ServiceTimeout(ServiceError):
    """No answer in time. The service may still have processed the request."""


class InvalidPayload(ServiceError):
    """The answer does not respect the contract."""


class Contract(BaseModel):
    """Strict: no unknown field, no type conversion, no infinite number."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, frozen=True)


# Limits of the MySQL columns: a longer value could never be saved.
Name = Annotated[str, Field(min_length=1, max_length=255)]
Code = Annotated[str, Field(min_length=1, max_length=64)]
C = TypeVar("C", bound=Contract)


def read_payload(model: type[C], body: str | bytes) -> C:
    """Validate a JSON body received from a service."""
    try:
        return model.model_validate_json(body)
    except ValidationError as error:
        details = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'body'}: {e['msg']}" for e in error.errors()
        )
        raise InvalidPayload(f"{model.__name__}: {details}") from None
