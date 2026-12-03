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
}


def build_service(name: str, backends: Mapping[str, str]):
    """Return the configured implementation, or None if there is none."""
    backend = backends.get(name)
    if not backend:
        return None
    if backend not in IMPLEMENTATIONS[name]:
        known = ", ".join(IMPLEMENTATIONS[name])
        raise ValueError(f"{name.upper()}_BACKEND must be one of: {known}; not {backend!r}")
    return IMPLEMENTATIONS[name][backend]()
