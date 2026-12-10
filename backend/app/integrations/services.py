"""Choose each service implementation from the configuration.

To connect a real client, add it next to "mock". See README.md in this folder.
"""

from collections.abc import Mapping

from . import mocks
from .intelligence import IntelligencePlanner, gemini_parser
from .semantic import Location
from .semantic_client import YahyaSemanticService, YahyaStockService

IMPLEMENTATIONS = {
    "llm": {"mock": mocks.MockCommandParser, "gemini": gemini_parser},
    "semantic": {"mock": mocks.MockSemanticService, "yahya": YahyaSemanticService},
    "planner": {"mock": mocks.MockMissionPlanner, "intelligence": IntelligencePlanner},
    "navigation": {"mock": mocks.MockNavigationBridge},
    # Follows SEMANTIC_BACKEND: the semantic service is the only stock owner.
    "stock": {"mock": mocks.MockStockService, "yahya": YahyaStockService},
}


def build_service(name: str, backends: Mapping[str, str]):
    """Return the configured implementation, or None if there is none."""
    setting = "semantic" if name == "stock" else name
    backend = backends.get(setting)
    if not backend:
        return None
    if backend not in IMPLEMENTATIONS[name]:
        known = ", ".join(IMPLEMENTATIONS[name])
        raise ValueError(f"{setting.upper()}_BACKEND must be one of: {known}; not {backend!r}")
    return IMPLEMENTATIONS[name][backend]()


def require_service(name: str, backends: Mapping[str, str]):
    """Like build_service, for the worker, which needs every service."""
    service = build_service(name, backends)
    if service is None:
        raise ValueError(f"the worker needs the {name} service: see .env.example")
    return service


def build_home(backends: Mapping[str, str]) -> Location:
    """The robot base. Will come from contracts/locations.yaml once agreed."""
    if backends.get("semantic") != "mock":
        raise ValueError("no verified robot base: only the fictitious one exists")
    return mocks.HOME
