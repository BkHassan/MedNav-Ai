"""Soufian's parser and planner (intelligence/), behind the backend interfaces.

His modules import each other by bare name, so their folder goes on sys.path,
last, and only if the configuration chooses them.
"""

import os
import sys
from importlib import import_module
from pathlib import Path

import requests

from .base import ServiceTimeout, ServiceUnavailable, read_payload
from .llm import ParsedCommand
from .planner import Plan, verify_plan
from .semantic import Location, SemanticResponse

FOLDER = Path(__file__).resolve().parents[3] / "intelligence"
DEFAULT_TIMEOUT = 20  # seconds for one call to the LLM


def _load(module: str):
    if str(FOLDER) not in sys.path:
        sys.path.append(str(FOLDER))
    return import_module(module)


class IntelligenceParser:
    """`client` has complete(system, user) -> str, as in llm_clients.py."""

    def __init__(self, client):
        self._client = client
        self._parser = _load("parser")

    def parse(self, command: str) -> ParsedCommand:
        try:
            parsed = self._parser.parse_command(command, self._client)
        except self._parser.ParserUnavailable as error:
            cause = error.__context__  # his parser hides the original error there
            failure = ServiceTimeout if isinstance(cause, requests.Timeout) else ServiceUnavailable
            raise failure(type(cause).__name__) from error
        return read_payload(ParsedCommand, parsed.model_dump_json())


class _Timed:
    """Gives each call of `client` the timeout of LLM_TIMEOUT."""

    def __init__(self, client, seconds: float):
        self._client, self._seconds = client, seconds

    def complete(self, system: str, user: str) -> str:
        return self._client.complete(system, user, timeout=self._seconds)


def _timeout() -> float:
    raw = os.environ.get("LLM_TIMEOUT", "").strip() or str(DEFAULT_TIMEOUT)
    try:
        seconds = float(raw)
    except ValueError:
        seconds = 0
    if not 0 < seconds <= 300:
        raise ValueError("LLM_TIMEOUT must be a number of seconds between 0 and 300")
    return seconds


def gemini_parser() -> IntelligenceParser:
    """GeminiClient of llm_clients.py reads GEMINI_API_KEY and GEMINI_MODEL."""
    try:
        client = _load("llm_clients").GeminiClient()
    except ValueError:
        raise ValueError("LLM_BACKEND=gemini needs GEMINI_API_KEY and GEMINI_MODEL") from None
    return IntelligenceParser(_Timed(client, _timeout()))


class IntelligencePlanner:
    def __init__(self):
        self._planner, self._schemas = _load("planner"), _load("schemas")

    def build_plan(self, mission_id: str, verified: SemanticResponse, home: Location) -> Plan:
        plan = self._planner.build_plan(
            self._schemas.SemanticResponse(**verified.model_dump()),
            self._schemas.Location(**home.model_dump()),
            mission_id,
        )
        return verify_plan(read_payload(Plan, plan.model_dump_json()), mission_id, verified, home)
