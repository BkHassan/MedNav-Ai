"""Contract B: the LLM turns a French command into words, nothing more."""

from typing import Literal, Protocol

from pydantic import model_validator

from .base import Contract, Name


class ParsedCommand(Contract):
    intent: Literal["deliver"]
    item_query: Name | None
    destination_query: Name | None
    needs_clarification: bool

    @model_validator(mode="after")
    def _is_complete(self):
        if not self.needs_clarification and not (self.item_query and self.destination_query):
            raise ValueError("item and destination are required without clarification")
        return self


class CommandParser(Protocol):
    def parse(self, command: str) -> ParsedCommand:
        """Raises ServiceError."""
