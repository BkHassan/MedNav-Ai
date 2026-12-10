import pytest
import requests

from conftest import ScriptedLLM
from parser import SYSTEM_PROMPT, ParserUnavailable, parse_command

KIT = "Apporte un kit de pansement à la salle 204"
CONTRACT_B = {"intent": "deliver", "item_query": "kit de pansement",
              "destination_query": "salle 204", "needs_clarification": False}
UNCLEAR = {"intent": "deliver", "item_query": None, "destination_query": None,
           "needs_clarification": True}
LLM_ANSWER = CONTRACT_B | {"clarification_question": None}


def parse(*replies, command=KIT):
    llm = ScriptedLLM(*replies)
    return parse_command(command, llm).model_dump(mode="json"), llm


def test_output_is_exactly_contract_b():
    answer, llm = parse(LLM_ANSWER)
    assert answer == CONTRACT_B
    assert llm.received == [KIT]  # the command is sent as is


def test_batch_commands_give_contract_b(examples):
    """CdC 11.1: varied commands -> valid contract B, ambiguities detected."""
    cases = examples("commandes.json")
    assert 10 <= len(cases) <= 20
    for case in cases:
        reply = case["expected"] | {"clarification_question": None}
        answer, _ = parse(reply, command=case["command"])
        assert answer == case["expected"], case["command"]


def test_guide_commands_are_prompt_examples():
    for command in ("Apporte un kit de pansement à la salle 204",
                    "J'ai besoin de pansements pour la salle 204",
                    "Envoie des gants à la salle 204",
                    "Apporte le paracétamol à la salle 204",
                    "Apporte un dossier à la salle 204"):
        assert f'"{command}" ->' in SYSTEM_PROMPT


def test_clarification_question_never_leaves_the_parser():
    reply = LLM_ANSWER | {"item_query": None, "needs_clarification": True,
                          "clarification_question": "Quel objet ?"}
    answer, _ = parse(reply)
    assert answer == CONTRACT_B | {"item_query": None, "needs_clarification": True}


@pytest.mark.parametrize("missing", ["item_query", "destination_query"])
@pytest.mark.parametrize("value", [None, ""])
def test_missing_part_needs_clarification(missing, value):
    answer, _ = parse(LLM_ANSWER | {missing: value})
    assert answer == CONTRACT_B | {missing: None, "needs_clarification": True}


def test_unsupported_command_becomes_a_clarification():
    assert parse(LLM_ANSWER | {"intent": "unsupported"})[0] == UNCLEAR


@pytest.mark.parametrize("bad", [
    "not json", "[]", {}, LLM_ANSWER | {"intent": "attack"},
    LLM_ANSWER | {"x": 8.0, "y": 4.0}, LLM_ANSWER | {"role": "MAJEURE"},
    LLM_ANSWER | {"item_query": 12}, LLM_ANSWER | {"needs_clarification": "false"},
])
def test_malformed_answer_is_retried_once_then_unclear(bad):
    answer, llm = parse(bad, LLM_ANSWER)
    assert (answer, len(llm.received)) == (CONTRACT_B, 2)
    answer, llm = parse(bad, bad)
    assert (answer, len(llm.received)) == (UNCLEAR, 2)


@pytest.mark.parametrize("command", ["", "   ", "x" * 301])
def test_empty_or_too_long_command_is_not_sent(command):
    answer, llm = parse(command=command)
    assert answer == UNCLEAR and llm.received == []


@pytest.mark.parametrize("error", [requests.ReadTimeout(), requests.ConnectionError(),
                                   requests.HTTPError("500"), RuntimeError("blocked")])
def test_llm_failure_raises_parser_unavailable(error):
    with pytest.raises(ParserUnavailable) as raised:
        parse(error)
    assert raised.value.__context__ is error  # the backend reads the cause here
