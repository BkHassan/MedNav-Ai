import json
import sys
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[1]
# The modules import each other by bare name, as the backend loads them.
sys.path.insert(0, str(FOLDER))


class ScriptedLLM:
    """Stands in for OllamaClient / GeminiClient: complete(system, user) -> str."""

    def __init__(self, *replies):
        self.replies, self.received = list(replies), []

    def complete(self, system, user):
        self.received.append(user)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)


@pytest.fixture
def examples():
    def load(name):
        return json.loads((FOLDER / "examples" / name).read_text(encoding="utf-8"))
    return load
