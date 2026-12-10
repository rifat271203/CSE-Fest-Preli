"""Assertions that grade a response the way the grader does (field by field, strict types)."""

from __future__ import annotations

import json
from typing import Any

from support.client import Resp
from support.oracle import ack, is_echoed_fact

ANY: Any = object()  # "do not check this field"


def strict_eq(a: Any, b: Any) -> bool:
    """Equality where True != 1 and 1 != 1.0 (JSON types are graded strictly)."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(strict_eq(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(strict_eq(x, y) for x, y in zip(a, b))
    return a == b


def _show(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)


def freeze(account_id: str) -> list[dict]:
    return [{"type": "FREEZE", "account_id": account_id}]


def check_ack(r: Resp) -> None:
    assert r.status == 200, f"expected 200 ACK, got {r}"
    assert isinstance(r.body, dict), f"body is not a JSON object: {r}"
    for k, v in ack().items():
        assert strict_eq(r.body.get(k), v), f"{k}: expected {_show(v)}, got {_show(r.body.get(k))} in {r}"
    assert r.body.get("balance_after") is None, f"balance_after must be omitted/null on non-money events: {r}"


def check_error(r: Resp, status: int, code: str) -> None:
    assert r.status == status and isinstance(r.body, dict) and r.body.get("error") == code, (
        f"expected HTTP {status} {{'error': '{code}'}}, got {r}"
    )


def graded_facts(body: dict) -> dict:
    facts = body.get("facts")
    if facts is None:
        return {}
    assert isinstance(facts, dict), f"facts must be an object, got {_show(facts)}"
    leaked = [k for k in facts if k.startswith("event.")]
    assert not leaked, f"event.* fields must not be echoed in facts: {leaked}"
    return {k: v for k, v in facts.items() if is_echoed_fact(k)}


def check(r: Resp, decision: str, reasons: Any = ANY, matched: Any = ANY, actions: Any = ANY,
          balance: Any = ANY, facts: Any = ANY, facts_sub: dict | None = None) -> None:
    """Check a money-event response.  `facts` = exact graded set, `facts_sub` = only these keys."""
    assert r.status == 200, f"expected 200, got {r}"
    b = r.body
    assert isinstance(b, dict), f"body is not a JSON object: {r}"
    problems = []
    if b.get("decision") != decision:
        problems.append(f"decision: expected {decision}, got {b.get('decision')}")
    for name, want, got in (("reason_codes", reasons, b.get("reason_codes")),
                            ("matched_rules", matched, b.get("matched_rules")),
                            ("actions", actions, b.get("actions")),
                            ("balance_after", balance, b.get("balance_after"))):
        if want is not ANY and not strict_eq(got, want):
            problems.append(f"{name}: expected {_show(want)}, got {_show(got)}")
    if facts is not ANY or facts_sub:
        got_facts = graded_facts(b)
        if facts is not ANY and not strict_eq(got_facts, facts):
            missing = {k: v for k, v in facts.items() if k not in got_facts}
            extra = {k: v for k, v in got_facts.items() if k not in facts}
            wrong = {k: (facts[k], got_facts[k]) for k in facts
                     if k in got_facts and not strict_eq(facts[k], got_facts[k])}
            problems.append(f"facts: missing={_show(missing)} extra={_show(extra)} wrong(expected,got)={_show(wrong)}")
        for k, v in (facts_sub or {}).items():
            if k not in got_facts or not strict_eq(got_facts[k], v):
                problems.append(f"facts[{k}]: expected {_show(v)}, got {_show(got_facts.get(k, '<absent>'))}")
    if not isinstance(b.get("explanation"), str):
        problems.append("explanation: required string on every money event")
    assert not problems, f"{r}\n  " + "\n  ".join(problems)


def diff_against_expected(r: Resp, status: int, body: dict) -> list[str]:
    """Differences on graded fields between a response and the expected (status, body)."""
    if r.status != status:
        return [f"status: expected {status} {_show(body)}, got {r.status} {_show(r.body)}"]
    if not isinstance(r.body, dict):
        return [f"body is not an object: {_show(r.body)}"]
    if status != 200:
        return [] if r.body.get("error") == body.get("error") else [f"error: expected {body}, got {r.body}"]
    out = []
    for k in ("decision", "reason_codes", "matched_rules", "actions"):
        if not strict_eq(r.body.get(k), body[k]):
            out.append(f"{k}: expected {_show(body[k])}, got {_show(r.body.get(k))}")
    if "balance_after" in body and not strict_eq(r.body.get("balance_after"), body["balance_after"]):
        out.append(f"balance_after: expected {body['balance_after']}, got {_show(r.body.get('balance_after'))}")
    if "facts" in body:
        try:
            got = graded_facts(r.body)
        except AssertionError as e:
            return out + [str(e)]
        for k, v in body["facts"].items():
            if k not in got or not strict_eq(got[k], v):
                out.append(f"facts[{k}]: expected {_show(v)}, got {_show(got.get(k, '<absent>'))}")
        for k in got.keys() - body["facts"].keys():
            out.append(f"facts[{k}]: echoed but no enabled rule reads it")
    return out
