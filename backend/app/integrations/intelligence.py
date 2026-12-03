"""Soufian's parser and planner (intelligence/), behind the backend interfaces.

His modules import each other by bare name, so their folder goes on sys.path,
last, and only if the configuration chooses them.
"""

import json
import logging
import os
import sys
from importlib import import_module
from pathlib import Path

import requests

from .base import ServiceTimeout, ServiceUnavailable, read_payload
from .llm import ParsedCommand
from .planner import Plan, verify_plan
from .semantic import Location, SemanticResponse

logger = logging.getLogger(__name__)

FOLDER = Path(__file__).resolve().parents[3] / "intelligence"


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

        # clarification_question is not in contract B.
        answer = parsed.model_dump(mode="json", exclude={"clarification_question"})
        for name in ("item_query", "destination_query"):
            answer[name] = answer[name] or None
        if answer["intent"] == "unsupported":
            # Not in contract B either, where an unresolved command needs clarification.
            logger.info("command outside deliveries")
            answer = {
                "intent": "deliver",
                "item_query": None,
                "destination_query": None,
                "needs_clarification": True,
            }
        return read_payload(ParsedCommand, json.dumps(answer))


def ollama_parser() -> IntelligenceParser:
    """Each call to Ollama has the 30 s timeout of llm_clients.py."""
    model = os.environ.get("LLM_MODEL", "").strip()
    if not model:
        raise ValueError("LLM_BACKEND=ollama needs LLM_MODEL (see .env.example)")
    return IntelligenceParser(_load("llm_clients").OllamaClient(model))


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
