"""The hand-written parser against the parser attack suite and every rule text in the API attack suite."""

import importlib.util
import json
import pathlib

import pytest

from app.compiler import parser

HERE = pathlib.Path(__file__).parent
_spec = importlib.util.spec_from_file_location("run_parser_tests", HERE / "parser_attack" / "run_parser_tests.py")
attack = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(attack)  # reuse its semantic comparison (child order ignored, undefined facts collapsed)

CASES = json.loads((HERE / "parser_attack" / "cases.json").read_text(encoding="utf-8"))["cases"]
LOOKUP = json.loads((HERE / "api_attack" / "data" / "compiled_lookup.json").read_text(encoding="utf-8"))


def _same(got: dict, expected: dict) -> None:
    assert attack.canon(got["when"]) == attack.canon(expected["when"])
    assert (got["then"], got["stop"]) == (expected["then"], expected["stop"])


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_attack_case(case):
    _same(parser.parse(case["rule"]["text"]), case["expected"])


@pytest.mark.parametrize("text", list(LOOKUP), ids=[f"lookup-{i}" for i in range(len(LOOKUP))])
def test_api_suite_rule(text):
    _same(parser.parse(text), LOOKUP[text])


def test_no_outcome_raises():
    with pytest.raises(parser.CompilationError):
        parser.parse("The weather in Rajshahi is pleasant tonight.")


def test_venom_generated_rules():
    """Every rule text Venom's English generator (test-tool/) produces for a fixed seed parses to its meaning."""
    import random
    import sys

    sys.path.insert(0, str(HERE.parent / "test-tool"))
    from venom import gen
    from venom.engine import TEXTS

    for i in range(200):
        gen.random_ruleset(random.Random(i), size=5, depth=3)
    wrong = [text for text, meaning in TEXTS.items() if not _matches(text, meaning)]
    assert not wrong, f"{len(wrong)} of {len(TEXTS)} texts differ, e.g. {wrong[0]}"


def _matches(text: str, meaning: dict) -> bool:
    try:
        _same(parser.parse(text), meaning)
        return True
    except (AssertionError, parser.CompilationError):
        return False
