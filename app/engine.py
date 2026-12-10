"""Condition and ruleset evaluation (Rule Language §1.1–1.4)."""

import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable

from app.keywords import REPORTED_FACTS

SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}
_COMPARE: dict[str, Callable[[int, int], bool]] = {
    "gt": lambda a, b: a > b,
    "gte": lambda a, b: a >= b,
    "lt": lambda a, b: a < b,
    "lte": lambda a, b: a <= b,
}


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


def leaf(fact: Any, op: str, value: Any) -> bool:
    """One comparison. A missing fact or a type the operator can't take is false (except is_missing)."""
    if op == "is_missing":
        return fact is None
    if type(fact) not in (str, int, bool):
        return False
    if op in ("eq", "neq"):
        return type(fact) is type(value) and (fact == value) == (op == "eq")
    if op in _COMPARE:
        return type(fact) is int and type(value) is int and _COMPARE[op](fact, value)
    if op in ("in", "not_in"):
        if not isinstance(value, list):
            return False
        hit = any(type(item) is type(fact) and item == fact for item in value)
        return hit if op == "in" else not hit
    if op == "contains_any":
        if type(fact) is not str or not isinstance(value, list):
            return False
        text = _fold(fact)
        return any(type(item) is str and _fold(item) in text for item in value)
    return False


def holds(cond: dict, get: Callable[[str], Any]) -> bool:
    if "all" in cond:
        return all(holds(c, get) for c in cond["all"])
    if "any" in cond:
        return any(holds(c, get) for c in cond["any"])
    if "not" in cond:
        return not holds(cond["not"], get)
    return leaf(get(cond["fact"]), cond["op"], cond.get("value"))


def facts_in(cond: dict) -> set[str]:
    if "all" in cond or "any" in cond:
        return set().union(*(facts_in(c) for c in cond.get("all", cond.get("any"))))
    if "not" in cond:
        return facts_in(cond["not"])
    return {cond["fact"]}


@dataclass
class Ruleset:
    default: dict
    rules: list[dict] = field(default_factory=list)  # compiled, enabled, in evaluation order

    def __post_init__(self) -> None:
        self.rules = sorted(self.rules, key=lambda r: (r["priority"], r["id"]))
        read = set().union(*(facts_in(r["when"]) for r in self.rules))
        self.reported_facts = sorted(read & REPORTED_FACTS)


@dataclass
class Outcome:
    decision: str
    reason_codes: list[str]
    matched: list[dict]


def evaluate(ruleset: Ruleset, get: Callable[[str], Any]) -> Outcome:
    matched = []
    for rule in ruleset.rules:
        if holds(rule["when"], get):
            matched.append(rule)
            if rule["stop"]:
                break
    if not matched:
        return Outcome(ruleset.default["decision"], [ruleset.default["reason"]], [])
    # Spec is silent on several matches: the most severe decision wins (team decision).
    decision = max((r["then"]["decision"] for r in matched), key=SEVERITY.__getitem__)
    reasons = list(dict.fromkeys(r["then"]["reason"] for r in matched if r["then"]["reason"] != "NONE"))
    return Outcome(decision, reasons or ["NONE"], matched)
