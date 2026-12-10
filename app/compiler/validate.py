"""Check and normalize a compiled rule tree (from the parser or the LLM) before it runs."""

from typing import Any

from app.keywords import DECISIONS, OPERATORS, REASONS, is_known_fact

MAX_DEPTH = 8


class InvalidRule(ValueError):
    pass


def normalize_rule(tree: Any) -> dict:
    """Return {"when", "then": {decision, reason, freeze}, "stop"} or raise InvalidRule."""
    if not isinstance(tree, dict):
        raise InvalidRule("rule must be an object")
    then = tree.get("then")
    if not isinstance(then, dict):
        raise InvalidRule("missing 'then'")
    decision, reason, freeze = then.get("decision"), then.get("reason"), then.get("freeze", False)
    if decision not in DECISIONS:
        raise InvalidRule(f"bad decision {decision!r}")
    if reason not in REASONS:
        raise InvalidRule(f"bad reason {reason!r}")
    if type(freeze) is not bool or (freeze and decision != "DECLINE"):
        raise InvalidRule("freeze must be a boolean and only true on DECLINE")
    if type(tree.get("stop")) is not bool:
        raise InvalidRule("'stop' must be a boolean")
    return {
        "when": _condition(tree.get("when"), 0),
        "then": {"decision": decision, "reason": reason, "freeze": freeze},
        "stop": tree["stop"],
    }


def _condition(cond: Any, depth: int) -> dict:
    if depth > MAX_DEPTH or not isinstance(cond, dict):
        raise InvalidRule("condition must be an object, nested at most a few levels")
    for group in ("all", "any"):
        if group in cond:
            if not isinstance(cond[group], list) or len(cond) != 1:
                raise InvalidRule(f"'{group}' must be the only key and hold a list")
            return {group: [_condition(c, depth + 1) for c in cond[group]]}
    if "not" in cond:
        if len(cond) != 1:
            raise InvalidRule("'not' must be the only key")
        return {"not": _condition(cond["not"], depth + 1)}

    fact, op = cond.get("fact"), cond.get("op")
    # Undefined names (parser: x.undefined, LLM: unknown.<name>) are legal and always read as missing.
    if type(fact) is not str or not (is_known_fact(fact) or fact.startswith("unknown.") or fact == "x.undefined"):
        raise InvalidRule(f"unknown fact {fact!r}: use a keyword from the table or unknown.<name>")
    if op not in OPERATORS:
        raise InvalidRule(f"bad operator {op!r}")
    return {"fact": fact, "op": op, "value": _value(op, cond.get("value"))}


def _whole(v: Any) -> Any:
    if type(v) is float and v.is_integer():
        return int(v)
    return v


def _value(op: str, value: Any) -> Any:
    value = _whole(value)
    if op == "is_missing":
        return None
    if op in ("in", "not_in", "contains_any"):
        if not isinstance(value, list):
            raise InvalidRule(f"'{op}' needs a list value")
        items = [_whole(v) for v in value]
        if any(type(v) not in (str, int, bool) for v in items):
            raise InvalidRule("list values must be strings, integers or booleans")
        if op == "contains_any" and any(type(v) is not str for v in items):
            raise InvalidRule("contains_any needs strings")
        return items
    if op in ("gt", "gte", "lt", "lte"):
        if type(value) is not int:
            raise InvalidRule(f"'{op}' needs an integer value")
        return value
    if value is not None and type(value) not in (str, int, bool):
        raise InvalidRule(f"'{op}' needs a string, integer, boolean or null value")
    return value
