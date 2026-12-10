"""Recherche d'une destination (find_location.rq), sans Fuseki.

La vraie méthode SemanticService.find_location, sur une copie en mémoire de
ontology.ttl, data.ttl et synonymes.ttl : ce que Fuseki charge (FUSEKI.md).
"""

import sys
from pathlib import Path

import pytest
from rdflib import Graph

FOLDER = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FOLDER))

from semantic_service import MED, QUERY_DIR, SemanticService  # noqa: E402

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning:rdflib.*")

TURTLE = [
    FOLDER / "ontology" / "ontology.ttl",
    FOLDER / "data" / "data.ttl",
    FOLDER / "data" / "synonymes.ttl",
]


@pytest.fixture(scope="module")
def service():
    graph = Graph()
    for path in TURTLE:
        graph.parse(path, format="turtle")
    # Sans __init__, qui se connecte à Fuseki.
    service = SemanticService.__new__(SemanticService)
    service.graph = graph
    service.location_query = (QUERY_DIR / "find_location.rq").read_text(encoding="utf-8")
    return service


def zones(service, term):
    return [row.zone for row in service.find_location(term)]


@pytest.mark.parametrize(
    ("term", "zone"),
    [
        ("salle 204", MED.Salle204),
        ("Salle 204", MED.Salle204),
        ("stock principal", MED.Stock),
        # Libellé de data.ttl, sans accent.
        ("reception principale", MED.ReceptionPrincipale),
        # Forme accentuée : synonyme de synonymes.ttl.
        ("réception principale", MED.ReceptionPrincipale),
        ("RÉCEPTION PRINCIPALE", MED.ReceptionPrincipale),
        ("réception", MED.ReceptionPrincipale),
        ("bureau medical restreint", MED.BureauMedicalRestreint),
        ("bureau médical restreint", MED.BureauMedicalRestreint),
        ("bureau médical", MED.BureauMedicalRestreint),
    ],
)
def test_one_zone_is_found(service, term, zone):
    assert zones(service, term) == [zone]


def test_a_zone_found_by_label_and_synonym_is_not_ambiguous(service):
    # « principale » est dans le libellé et dans le synonyme de la réception.
    assert zones(service, "principale") == [MED.ReceptionPrincipale]


@pytest.mark.parametrize(
    "term",
    [
        "salle 999",
        "cafétéria",
        # Pas de pose dans data.ttl : rien n'est inventé.
        "pharmacie principale",
    ],
)
def test_no_zone_is_found(service, term):
    assert zones(service, term) == []


def test_an_item_is_not_a_destination(service):
    # Les articles ont un libellé mais pas de pose.
    assert zones(service, "kit de pansement") == []
