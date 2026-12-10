"""Compare LLM configurations on examples/commandes.json (CdC 8.2.1, 11.1).

From the repository root, with the keys in the environment (never in Git):
    py intelligence/evaluate.py gemini
    py intelligence/evaluate.py ollama <model>
Prints a Markdown table to copy into RAPPORT_LLM.md.
"""
import json, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from llm_clients import AnthropicClient, GeminiClient, OllamaClient
from parser import ParserUnavailable, parse_command

COMMANDS = HERE / "examples" / "commandes.json"


def is_correct(got: dict, expected: dict) -> bool:
    """A clarification must be detected; otherwise both terms must match."""
    if got["needs_clarification"] != expected["needs_clarification"]:
        return False
    if expected["needs_clarification"]:
        return True
    return all((got[k] or "").lower() == expected[k].lower()
               for k in ("item_query", "destination_query"))


def evaluate(client, cases):
    correct = errors = 0
    latencies, failures = [], []
    for case in cases:
        start = time.perf_counter()
        try:
            got = parse_command(case["command"], client).model_dump(mode="json")
        except ParserUnavailable:
            errors += 1
            failures.append((case["command"], "LLM indisponible"))
            continue
        finally:
            latencies.append(time.perf_counter() - start)
        if is_correct(got, case["expected"]):
            correct += 1
        else:
            failures.append((case["command"], got))
    return {"total": len(cases), "correct": correct, "errors": errors,
            "latency_s": sum(latencies) / len(latencies), "failures": failures}


def make_client(name, model=None):
    if name == "gemini":
        return GeminiClient(model)
    if name == "ollama":
        if not model:
            raise SystemExit("ollama: give the model, e.g. py intelligence/evaluate.py ollama qwen2.5:3b")
        return OllamaClient(model)
    if name == "anthropic":
        return AnthropicClient(model)
    raise SystemExit("provider: gemini, ollama or anthropic")


def main(argv):
    if not argv:
        raise SystemExit(__doc__)
    client = make_client(argv[0], argv[1] if len(argv) > 1 else None)
    cases = json.loads(COMMANDS.read_text(encoding="utf-8"))
    result = evaluate(client, cases)
    for command, got in result["failures"]:
        print(f"- {command!r}: {got}")
    model = getattr(client, "model", "")
    print("\n| Configuration | Correctes | Erreurs LLM | Latence moyenne |")
    print("|---|---|---|---|")
    print(f"| {argv[0]} {model} | {result['correct']}/{result['total']} "
          f"| {result['errors']} | {result['latency_s']:.2f} s |")


if __name__ == "__main__":
    main(sys.argv[1:])
