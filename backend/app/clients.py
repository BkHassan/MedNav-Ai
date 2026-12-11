"""The real services, and the choice of each implementation from the configuration.

Soufian's parser and planner (intelligence/) and Yahya's semantic service
(semantic/) are called as they are. Their modules import each other by bare
name, so their folder goes on sys.path, last, and only if the configuration
chooses them.
"""

import json
import os
import sys
import threading
from collections.abc import Mapping
from importlib import import_module
from pathlib import Path

import requests

from . import mocks
from .contracts import (
    InventoryItem,
    Location,
    ParsedCommand,
    Plan,
    SemanticResponse,
    ServiceTimeout,
    ServiceUnavailable,
    read_payload,
)
from .models import Role

ROOT = Path(__file__).resolve().parents[2]
INTELLIGENCE_FOLDER = ROOT / "intelligence"
SEMANTIC_FOLDER = ROOT / "semantic"
DEFAULT_TIMEOUT = 20  # seconds for one call to the LLM
SEMANTIC_TIMEOUT = 10  # seconds, for each call
QUANTITY = 1  # one mission reserves one unit (CdC 3.1, step 6)


def build_service(name: str, backends: Mapping[str, str], required: bool = False):
    """Return the configured implementation, or None if there is none.

    The worker needs every service: it passes required=True.
    """
    setting = "semantic" if name == "stock" else name
    backend = backends.get(setting)
    if not backend:
        if required:
            raise ValueError(f"the worker needs the {name} service: see .env.example")
        return None
    if backend not in IMPLEMENTATIONS[name]:
        known = ", ".join(IMPLEMENTATIONS[name])
        raise ValueError(f"{setting.upper()}_BACKEND must be one of: {known}; not {backend!r}")
    return IMPLEMENTATIONS[name][backend]()


def build_home(backends: Mapping[str, str]) -> Location:
    """The robot base. Will come from contracts/locations.yaml once agreed.

    Until then only the fictitious base exists, and only the simulated robot may
    receive it: a real ROS Bridge must never get an invented pose.
    """
    if backends.get("navigation") != "mock":
        raise ValueError("no verified robot base: only the simulated robot may use the fictitious one")
    return mocks.HOME


# --- Soufian's parser and planner


def gemini_parser() -> "IntelligenceParser":
    """GeminiClient of llm_clients.py reads GEMINI_API_KEY and GEMINI_MODEL."""
    try:
        client = _load(INTELLIGENCE_FOLDER, "llm_clients").GeminiClient()
    except ValueError:
        raise ValueError("LLM_BACKEND=gemini needs GEMINI_API_KEY and GEMINI_MODEL") from None
    return IntelligenceParser(_Timed(client, _timeout()))


class IntelligenceParser:
    """`client` has complete(system, user) -> str, as in llm_clients.py."""

    def __init__(self, client):
        self._client = client
        self._parser = _load(INTELLIGENCE_FOLDER, "parser")

    def parse(self, command: str) -> ParsedCommand:
        try:
            parsed = self._parser.parse_command(command, self._client)
        except self._parser.ParserUnavailable as error:
            cause = error.__context__  # his parser hides the original error there
            failure = ServiceTimeout if isinstance(cause, requests.Timeout) else ServiceUnavailable
            raise failure(type(cause).__name__) from error
        return read_payload(ParsedCommand, parsed.model_dump_json())


class IntelligencePlanner:
    def __init__(self):
        self._planner = _load(INTELLIGENCE_FOLDER, "planner")
        self._schemas = _load(INTELLIGENCE_FOLDER, "schemas")

    def build_plan(self, mission_id: str, verified: SemanticResponse, home: Location) -> Plan:
        plan = self._planner.build_plan(
            self._schemas.SemanticResponse(**verified.model_dump()),
            self._schemas.Location(**home.model_dump()),
            mission_id,
        )
        return read_payload(Plan, plan.model_dump_json())


class _Timed:
    """Gives each call of `client` the timeout of LLM_TIMEOUT."""

    def __init__(self, client, seconds: float):
        self._client, self._seconds = client, seconds

    def complete(self, system: str, user: str) -> str:
        return self._client.complete(system, user, timeout=self._seconds)


def _timeout() -> float:
    try:
        seconds = float(os.environ.get("LLM_TIMEOUT", "").strip() or DEFAULT_TIMEOUT)
    except ValueError:
        seconds = 0  # refused below
    if not 0 < seconds <= 300:
        raise ValueError("LLM_TIMEOUT must be a number of seconds between 0 and 300")
    return seconds


# --- Yahya's semantic service: contract C, the stock (contract E) and the inventory


class YahyaSemanticService:
    """Contract C and inventory. Fuseki is reached on first use, not at startup."""

    def __init__(self):
        self._service = None
        self._stock = None

    def check(
        self, role: Role, item_query: str, destination_query: str, user_id: str = ""
    ) -> SemanticResponse:
        request = {  # contracts/semantic_request.schema.json
            "item_query": item_query,
            "destination_query": destination_query or "",
            "user_id": user_id,
            "role": role.value.lower(),
            "quantity": QUANTITY,
        }
        answer = _within(SEMANTIC_TIMEOUT, self._resolve, request)
        return read_payload(SemanticResponse, json.dumps(answer))

    def list_items(self) -> list[InventoryItem]:
        if self._stock is None:
            self._stock = _load(SEMANTIC_FOLDER, "stock_service").StockService()
        try:
            items = self._stock.list_items()
        except Exception as error:
            _raise(error)
        return [read_payload(InventoryItem, json.dumps(item)) for item in items]

    def _resolve(self, request: dict) -> dict:
        if self._service is None:
            # His constructor queries Fuseki: kept for the next calls once it works.
            self._service = _load(SEMANTIC_FOLDER, "semantic_service").SemanticService()
        return self._service.resolve_request(request)


class YahyaStockService:
    """Contract E: reserve, release and commit, idempotent by mission_id."""

    def __init__(self):
        self._stock = _load(SEMANTIC_FOLDER, "stock_service").StockService()

    def reserve(self, mission_id: str, item_id: str) -> bool:
        return self._call(self._stock.reserve, mission_id, item_id)

    def release(self, mission_id: str) -> None:
        self._call(self._stock.release, mission_id)

    def commit(self, mission_id: str) -> None:
        self._call(self._stock.commit, mission_id)

    @staticmethod
    def _call(operation, *args):
        try:
            return operation(*args)  # each HTTP call has its own timeout
        except Exception as error:
            _raise(error)


IMPLEMENTATIONS = {
    "llm": {"mock": mocks.MockCommandParser, "gemini": gemini_parser},
    "semantic": {"mock": mocks.MockSemanticService, "yahya": YahyaSemanticService},
    "planner": {"mock": mocks.MockMissionPlanner, "intelligence": IntelligencePlanner},
    "navigation": {"mock": mocks.MockNavigationBridge},
    # Follows SEMANTIC_BACKEND: the semantic service is the only stock owner.
    "stock": {"mock": mocks.MockStockService, "yahya": YahyaStockService},
}


def _load(folder: Path, module: str):
    if str(folder) not in sys.path:
        sys.path.append(str(folder))
    return import_module(module)


def _within(seconds: float, call, *args):
    """Run `call` with a time limit.

    rdflib gives urlopen no timeout, and semantic_service.py cannot be changed:
    the call runs in a thread that we stop waiting for. Fuseki may still
    process a request that timed out; reading it twice is harmless.
    """
    outcome = {}

    def run():
        try:
            outcome["value"] = call(*args)
        except Exception as error:  # handed to the caller below
            outcome["error"] = error

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(seconds)
    if worker.is_alive():
        raise ServiceTimeout(f"no answer in {seconds} s")
    if "error" in outcome:
        _raise(outcome["error"])
    return outcome["value"]


def _raise(error: Exception):
    """Convert errors into ServiceError; other errors are bugs and propagate."""
    if isinstance(error, requests.Timeout | TimeoutError):
        raise ServiceTimeout(type(error).__name__) from error
    if isinstance(error, ValueError | OSError | requests.RequestException):
        # rdflib turns a failed HTTP call into ValueError; so does an invalid request.
        cause = error.__context__ or error
        failure = ServiceTimeout if isinstance(cause, TimeoutError) else ServiceUnavailable
        raise failure(type(cause).__name__) from error
    raise error
