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
