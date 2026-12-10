import json

import pytest
import requests

from llm_clients import GeminiClient, OllamaClient
from parser import ParserUnavailable, parse_command

ANSWER = {"intent": "deliver", "item_query": "gants", "destination_query": "salle 204",
          "needs_clarification": False, "clarification_question": None}


def fake_post(monkeypatch, body, status=200):
    sent = {}

    def post(url, **options):
        sent.update(options, url=url)
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(body).encode()
        return response

    monkeypatch.setattr(requests, "post", post)
    return sent


def gemini_body(*parts):
    return {"candidates": [{"content": {"role": "model", "parts": list(parts)}}]}


def test_gemini_needs_model_and_key(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    with pytest.raises(ValueError, match="GEMINI_MODEL"):
        GeminiClient()


def test_gemini_request(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "some-model")
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key")
    sent = fake_post(monkeypatch, gemini_body({"text": json.dumps(ANSWER)}))
    answer = parse_command("Envoie des gants à la salle 204", GeminiClient())
    assert answer.item_query == "gants" and not answer.needs_clarification
    assert sent["url"].endswith("/v1beta/models/some-model:generateContent")
    assert "secret-key" not in sent["url"]  # the key only travels in a header
    assert sent["headers"] == {"x-goog-api-key": "secret-key"}
    assert sent["timeout"] == 30
    assert sent["json"]["contents"] == [
        {"role": "user", "parts": [{"text": "Envoie des gants à la salle 204"}]}]
    assert "temperature" not in json.dumps(sent["json"])


def test_gemini_skips_thought_parts(monkeypatch):
    fake_post(monkeypatch, gemini_body({"text": "je réfléchis", "thought": True},
                                       {"text": json.dumps(ANSWER)}))
    client = GeminiClient("m", "k")
    assert json.loads(client.complete("s", "u")) == ANSWER


@pytest.mark.parametrize("body,status", [
    ({"promptFeedback": {"blockReason": "SAFETY"}}, 200),
    ({"error": {"code": 400}}, 400),
])
def test_gemini_failure_makes_the_parser_unavailable(monkeypatch, body, status):
    fake_post(monkeypatch, body, status)
    with pytest.raises(ParserUnavailable):
        parse_command("Envoie des gants à la salle 204", GeminiClient("m", "k"))


def test_ollama_call_is_unchanged(monkeypatch):
    sent = fake_post(monkeypatch, {"message": {"content": json.dumps(ANSWER)}})
    assert parse_command("Envoie des gants à la salle 204", OllamaClient("m")).item_query == "gants"
    assert (sent["timeout"], sent["json"]["model"]) == (30, "m")
