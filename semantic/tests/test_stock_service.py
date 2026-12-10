"""Tests du stock (CdC 7.6, 8.3 point 6, F-10).

Sans Fuseki : les mêmes requêtes SPARQL sur une copie en mémoire de data.ttl.
Avec Fuseki, le test de concurrence s'ajoute. Il ÉCRASE le jeu de données
donné, qui doit donc servir uniquement aux tests :
    FUSEKI_TEST_DATASET=http://localhost:3030/mednav_test
"""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import requests
from rdflib import Dataset

FOLDER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FOLDER))

from stock_service import RESERVATIONS, FusekiEndpoint, StockService  # noqa: E402

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning:rdflib.*")

TURTLE = [FOLDER / "ontology" / "ontology.ttl", FOLDER / "data" / "data.ttl"]


class LocalEndpoint:
    def __init__(self):
        self.dataset = Dataset()
        for path in TURTLE:
            self.dataset.parse(path, format="turtle")

    def select(self, query):
        return [{k: str(v) for k, v in row.asdict().items()} for row in self.dataset.query(query)]

    def update(self, query):
        self.dataset.update(query)


@pytest.fixture
def stock():
    return StockService(LocalEndpoint())


def quantities(stock, item_id):
    item = next(i for i in stock.list_items() if i["item_id"] == item_id)
    return item["quantity"], item["reserved"]


def test_inventory_reads_data_ttl(stock):
    items = {i["item_id"]: i for i in stock.list_items()}
    assert set(items) == {"kit_pansement", "gants", "seringues", "medicament", "dossier_demo"}
    assert items["kit_pansement"] == {
        "item_id": "kit_pansement", "label": "Kit de pansement", "category": "materiel",
        "zone_id": "stock", "quantity": 15, "reserved": 2}
    assert items["dossier_demo"]["zone_id"] == "reception_principale"
    assert items["medicament"]["category"] == "medicament"


def test_reserve_then_commit(stock):
    assert stock.reserve("MIS-0001", "kit_pansement") is True
    assert quantities(stock, "kit_pansement") == (15, 3)
    stock.commit("MIS-0001")
    assert quantities(stock, "kit_pansement") == (14, 2)


def test_reserve_then_release(stock):
    assert stock.reserve("MIS-0001", "kit_pansement")
    stock.release("MIS-0001")
    assert quantities(stock, "kit_pansement") == (15, 2)


def test_every_operation_is_idempotent(stock):
    for _ in range(3):
        assert stock.reserve("MIS-0001", "kit_pansement")
    assert quantities(stock, "kit_pansement") == (15, 3)
    for _ in range(3):
        stock.commit("MIS-0001")
    assert quantities(stock, "kit_pansement") == (14, 2)
    stock.release("MIS-0001")  # after commit: no effect
    assert quantities(stock, "kit_pansement") == (14, 2)


def test_no_reservation_beyond_free_stock(stock):
    assert stock.reserve("MIS-0001", "dossier_demo")  # 1 available, 0 reserved
    assert stock.reserve("MIS-0002", "dossier_demo") is False
    assert quantities(stock, "dossier_demo") == (1, 1)
    stock.release("MIS-0001")
    assert stock.reserve("MIS-0003", "dossier_demo")


def test_release_before_a_late_reserve_wins(stock):
    stock.release("MIS-0001")
    assert stock.reserve("MIS-0001", "kit_pansement") is False
    assert quantities(stock, "kit_pansement") == (15, 2)


def test_commit_without_reservation_changes_nothing(stock):
    stock.commit("MIS-0001")
    assert quantities(stock, "kit_pansement") == (15, 2)


def test_same_mission_cannot_reserve_another_item(stock):
    assert stock.reserve("MIS-0001", "kit_pansement")
    assert stock.reserve("MIS-0001", "gants") is False
    assert quantities(stock, "gants") == (100, 10)


def test_unknown_item_is_not_reserved(stock):
    assert stock.reserve("MIS-0001", "scanner") is False


@pytest.mark.parametrize("mission_id", ["", "MIS 1", 'MIS"}', "<x>", "M" * 65, None])
def test_mission_id_cannot_inject_sparql(stock, mission_id):
    with pytest.raises(ValueError):
        stock.release(mission_id)


@pytest.fixture
def fuseki():
    url = os.environ.get("FUSEKI_TEST_DATASET", "").rstrip("/")
    if not url:
        pytest.skip("FUSEKI_TEST_DATASET is not set")
    turtle = b"".join(path.read_bytes() + b"\n" for path in TURTLE)
    requests.put(f"{url}/data?default", data=turtle, timeout=10,
                 headers={"Content-Type": "text/turtle;charset=utf-8"}).raise_for_status()
    requests.post(f"{url}/update", data={"update": f"DROP SILENT GRAPH <{RESERVATIONS}>"},
                  timeout=10).raise_for_status()
    return StockService(FusekiEndpoint(url))


def test_fuseki_never_reserves_the_last_unit_twice(fuseki):
    """F-10: 20 missions at once for the only dossier."""
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda n: fuseki.reserve(f"MIS-{n:04d}", "dossier_demo"), range(20)))
    assert results.count(True) == 1
    assert quantities(fuseki, "dossier_demo") == (1, 1)
