"""Yahya's semantic service (semantic/), behind the backend interfaces.

His code is called as is: semantic_service.py for contract C, stock_service.py
for the stock (contract E) and the inventory. His modules import each other by
bare name, so their folder goes on sys.path, last, only if SEMANTIC_BACKEND=yahya.
"""

import json
import sys
import threading
from importlib import import_module
from pathlib import Path

import requests

from ..models import Role
from .base import ServiceTimeout, ServiceUnavailable, read_payload
from .inventory import InventoryItem
from .semantic import SemanticResponse

FOLDER = Path(__file__).resolve().parents[3] / "semantic"
TIMEOUT = 10  # seconds, for each call
QUANTITY = 1  # one mission reserves one unit (CdC 3.1, step 6)


def _load(module: str):
    if str(FOLDER) not in sys.path:
        sys.path.append(str(FOLDER))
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
        answer = _within(TIMEOUT, self._resolve, request)
        return read_payload(SemanticResponse, json.dumps(answer))

    def list_items(self) -> list[InventoryItem]:
        if self._stock is None:
            self._stock = _load("stock_service").StockService()
        try:
            items = self._stock.list_items()
        except Exception as error:
            _raise(error)
        return [read_payload(InventoryItem, json.dumps(item)) for item in items]

    def _resolve(self, request: dict) -> dict:
        if self._service is None:
            # His constructor queries Fuseki: kept for the next calls once it works.
            self._service = _load("semantic_service").SemanticService()
        return self._service.resolve_request(request)


class YahyaStockService:
    """Contract E: reserve, release and commit, idempotent by mission_id."""

    def __init__(self):
        self._stock = _load("stock_service").StockService()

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
