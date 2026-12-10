import pytest

from app.engine import Ruleset, evaluate, holds, leaf


@pytest.mark.parametrize(
    ("fact", "op", "value", "expected"),
    [
        (5, "eq", 5, True),
        (5, "eq", "5", False),
        (True, "eq", 1, False),  # booleans are not numbers
        (True, "gte", 1, False),
        (None, "neq", 3, False),  # missing fact: false, even for neq
        ("a", "neq", 3, False),  # type mismatch: false
        ("a", "neq", "b", True),
        (7, "in", [], False),
        (7, "not_in", [], True),
        (7, "not_in", ["7"], True),
        (None, "not_in", [1], False),
        (50000, "gte", 50000, True),
        (49999, "gte", 50000, False),
        ("Send BIKASH now", "contains_any", ["bikash"], True),
        ("Café", "contains_any", ["CAFÉ"], True),  # NFC + lower-case on both sides
        ("anything", "contains_any", [""], True),
        ("anything", "contains_any", [], False),
        (12, "contains_any", ["1"], False),
        (None, "is_missing", None, True),
        ("", "is_missing", None, False),
    ],
)
def test_leaf(fact, op, value, expected) -> None:
    assert leaf(fact, op, value) is expected


def test_groups_and_not() -> None:
    get = {"x": None}.get
    assert holds({"all": []}, get) is True
    assert holds({"any": []}, get) is False
    assert holds({"not": {"fact": "x", "op": "neq", "value": 1}}, get) is True


def rule(rid, priority, decision, reason="NONE", stop=False, when=None, freeze=False):
    return {"id": rid, "priority": priority, "when": when or {"all": []},
            "then": {"decision": decision, "reason": reason, "freeze": freeze}, "stop": stop}


DEFAULT = {"decision": "APPROVE", "reason": "NONE"}


def test_default_when_nothing_matches() -> None:
    never = {"any": []}
    out = evaluate(Ruleset(DEFAULT, [rule("R1", 1, "HOLD", when=never)]), {}.get)
    assert (out.decision, out.reason_codes, out.matched) == ("APPROVE", ["NONE"], [])


def test_order_priority_then_id_and_stop() -> None:
    rules = [rule("R-B", 5, "HOLD", "MULE_ACTIVITY"), rule("R-A", 5, "APPROVE", stop=True), rule("R-0", 9, "DECLINE")]
    out = evaluate(Ruleset(DEFAULT, rules), {}.get)
    assert [r["id"] for r in out.matched] == ["R-A"]
    assert out.decision == "APPROVE"


def test_most_severe_wins_reasons_in_order() -> None:
    rules = [
        rule("R1", 1, "HOLD", "ACCOUNT_TAKEOVER"),
        rule("R2", 2, "DECLINE", "MULE_ACTIVITY"),
        rule("R3", 3, "HOLD", "ACCOUNT_TAKEOVER"),
        rule("R4", 4, "APPROVE", "NONE"),
    ]
    out = evaluate(Ruleset(DEFAULT, rules), {}.get)
    assert out.decision == "DECLINE"
    assert out.reason_codes == ["ACCOUNT_TAKEOVER", "MULE_ACTIVITY"]
    assert [r["id"] for r in out.matched] == ["R1", "R2", "R3", "R4"]


def test_reported_facts_exclude_event_fields_and_unknowns() -> None:
    when = {"all": [
        {"fact": "event.amount", "op": "gte", "value": 1},
        {"fact": "f.out_count_10m", "op": "gte", "value": 1},
        {"fact": "unknown.risk_score", "op": "gte", "value": 1},
        {"not": {"fact": "counterparty.is_new", "op": "eq", "value": True}},
    ]}
    rs = Ruleset(DEFAULT, [rule("R1", 1, "HOLD", when=when)])
    assert rs.reported_facts == ["counterparty.is_new", "f.out_count_10m"]
