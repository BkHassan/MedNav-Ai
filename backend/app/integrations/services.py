"""Choose each service implementation from the configuration.

To connect a real client, add it next to "mock". See README.md in this folder.
"""

from collections.abc import Mapping

from . import mocks

IMPLEMENTATIONS = {
    "llm": {"mock": mocks.MockCommandParser},
    "semantic": {"mock": mocks.MockSemanticService},
    "planner": {"mock": mocks.MockMissionPlanner},
    "navigation": {"mock": mocks.MockNavigationBridge},
    # Follows SEMANTIC_BACKEND: the semantic service is the only stock owner.
    "stock": {"mock": mocks.MockStockService},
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
