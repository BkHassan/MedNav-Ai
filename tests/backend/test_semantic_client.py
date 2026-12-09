"""Yahya's semantic service behind the backend interfaces, without Fuseki."""

import time
from types import SimpleNamespace
from urllib.error import URLError

import pytest
import requests

from app.integrations import semantic_client
from app.integrations.base import InvalidPayload, ServiceTimeout, ServiceUnavailable
from app.integrations.semantic_client import YahyaSemanticService, YahyaStockService
from app.integrations.services import build_service
from app.models import Role

# Answers in the shape of semantic_service.resolve_request (commit 77f7503)
ACCEPTED = {
    "allowed": True,
    "available": True,
    "item_id": "kit_pansement",
    "quantity": 1,
    "pickup": {"zone_id": "stock", "frame": "map", "x": 2.0, "y": 3.0, "yaw": 0.0},
    "dropoff": {"zone_id": "salle_204", "frame": "map", "x": 8.0, "y": 4.0, "yaw": 1.57},
    "reason_code": None,
}
REFUSALS = [
    # error_response(): nothing found, nothing allowed
    {**ACCEPTED, "allowed": False, "available": False, "item_id": None,
     "pickup": None, "dropoff": None, "reason_code": "ITEM_NOT_FOUND"},
    {**ACCEPTED, "allowed": False, "pickup": None, "dropoff": None,
     "reason_code": "NOT_AUTHORIZED"},
    {**ACCEPTED, "available": False, "quantity": 1, "pickup": None, "dropoff": None,
     "reason_code": "OUT_OF_STOCK"},
    {**ACCEPTED, "pickup": None, "dropoff": None, "reason_code": "DESTINATION_NOT_FOUND"},
    {**ACCEPTED, "pickup": None, "dropoff": None, "reason_code": "AMBIGUOUS_DESTINATION"},
    {**ACCEPTED, "pickup": None, "dropoff": None, "reason_code": "POSE_NOT_FOUND"},
]  # fmt: skip


class FakeYahya:
    """Stands in for semantic_service and stock_service."""

    def __init__(self, answer=ACCEPTED, error=None, delay=0.0):
        self.answer, self.error, self.delay = answer, error, delay
        self.requests, self.built = [], 0

    def SemanticService(self):  # noqa: N802 - his class name
        self.built += 1
        if self.error and self.built == 1 and self.error == "constructor":
            raise ValueError("You did something wrong") from URLError("refused")
        return SimpleNamespace(resolve_request=self.resolve_request)

    def resolve_request(self, request):
        self.requests.append(request)
        time.sleep(self.delay)
        if isinstance(self.error, Exception):
            raise self.error
        return self.answer


@pytest.fixture
def yahya(monkeypatch):
    fake = FakeYahya()
    monkeypatch.setattr(semantic_client, "_load", lambda name: fake)
    return fake


def test_request_follows_his_schema(yahya):
    YahyaSemanticService().check(Role.MAJEURE, "kit de pansement", None, user_id="USR-002")
    assert yahya.requests == [
        {
            "item_query": "kit de pansement",
            "destination_query": "",  # allowed by his schema: fixed destination
            "user_id": "USR-002",
            "role": "majeure",
            "quantity": 1,
        }
    ]


def test_accepted_answer_is_contract_c(yahya):
    verified = YahyaSemanticService().check(Role.STANDARD, "kit", "salle 204", user_id="U")
    assert verified.model_dump(mode="json") == ACCEPTED


@pytest.mark.parametrize("answer", REFUSALS, ids=[a["reason_code"] for a in REFUSALS])
def test_his_refusals_are_valid_answers(yahya, answer):
    yahya.answer = answer
    verified = YahyaSemanticService().check(Role.STANDARD, "kit", "salle 204", user_id="U")
    assert verified.reason_code == answer["reason_code"]


def test_inconsistent_answer_is_refused(yahya):
    yahya.answer = ACCEPTED | {"pickup": None}  # accepted, no pose, no code
    with pytest.raises(InvalidPayload, match="SemanticResponse"):
        YahyaSemanticService().check(Role.STANDARD, "kit", "salle 204", user_id="U")


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (ValueError("You did something wrong"), ServiceUnavailable),  # rdflib, Fuseki down
        (OSError("refused"), ServiceUnavailable),
        (TimeoutError(), ServiceTimeout),
    ],
)
def test_fuseki_errors_become_service_errors(yahya, error, expected):
    yahya.error = error
    with pytest.raises(expected):
        YahyaSemanticService().check(Role.STANDARD, "kit", "salle 204", user_id="U")


def test_rdflib_hides_a_timeout_in_the_context(yahya):
    try:
        try:
            raise TimeoutError
        except TimeoutError:
            raise ValueError("You did something wrong")  # what rdflib does
    except ValueError as error:
        yahya.error = error
    with pytest.raises(ServiceTimeout):
        YahyaSemanticService().check(Role.STANDARD, "kit", "salle 204", user_id="U")


def test_slow_fuseki_is_a_timeout(yahya, monkeypatch):
    monkeypatch.setattr(semantic_client, "TIMEOUT", 0.05)
    yahya.delay = 1
    started = time.monotonic()
    with pytest.raises(ServiceTimeout):
        YahyaSemanticService().check(Role.STANDARD, "kit", "salle 204", user_id="U")
    assert time.monotonic() - started < 0.5


def test_fuseki_down_at_first_call_is_retried_later(yahya):
    yahya.error = "constructor"
    service = YahyaSemanticService()
    with pytest.raises(ServiceUnavailable):
        service.check(Role.STANDARD, "kit", "salle 204", user_id="U")
    assert service.check(Role.STANDARD, "kit", "salle 204", user_id="U").allowed


def test_a_bug_in_his_code_is_not_hidden(yahya):
    yahya.error = KeyError("pickup")
    with pytest.raises(KeyError):
        YahyaSemanticService().check(Role.STANDARD, "kit", "salle 204", user_id="U")


class FakeStock:
    def __init__(self, error=None):
        self.error, self.calls = error, []

    def StockService(self):  # noqa: N802 - his class name
        return self

    def _op(self, name, *args):
        self.calls.append((name, *args))
        if self.error:
            raise self.error
        return True

    def reserve(self, mission_id, item_id):
        return self._op("reserve", mission_id, item_id)

    def release(self, mission_id):
        self._op("release", mission_id)

    def commit(self, mission_id):
        self._op("commit", mission_id)

    def list_items(self):
        self._op("list_items")
        return [
            {"item_id": "kit_pansement", "label": "Kit de pansement", "category": "materiel",
             "zone_id": "stock", "quantity": 15, "reserved": 2},
        ]  # fmt: skip


def test_stock_operations_are_passed_on(monkeypatch):
    fake = FakeStock()
    monkeypatch.setattr(semantic_client, "_load", lambda name: fake)
    stock = YahyaStockService()
    assert stock.reserve("MIS-0001", "kit_pansement") is True
    stock.release("MIS-0001")
    stock.commit("MIS-0001")
    assert fake.calls == [
        ("reserve", "MIS-0001", "kit_pansement"), ("release", "MIS-0001"), ("commit", "MIS-0001"),
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("error", "expected"),
    [(requests.ConnectionError(), ServiceUnavailable), (requests.ReadTimeout(), ServiceTimeout)],
)
def test_stock_errors_become_service_errors(monkeypatch, error, expected):
    monkeypatch.setattr(semantic_client, "_load", lambda name: FakeStock(error))
    with pytest.raises(expected):
        YahyaStockService().reserve("MIS-0001", "kit_pansement")


def test_inventory_is_validated(monkeypatch):
    monkeypatch.setattr(semantic_client, "_load", lambda name: FakeStock())
    items = YahyaSemanticService().list_items()
    assert [(i.item_id, i.quantity, i.reserved) for i in items] == [("kit_pansement", 15, 2)]


def test_selected_with_semantic_backend(monkeypatch):
    monkeypatch.setattr(semantic_client, "_load", lambda name: FakeStock())
    backends = {"semantic": "yahya"}
    assert isinstance(build_service("semantic", backends), YahyaSemanticService)
    assert isinstance(build_service("stock", backends), YahyaStockService)
