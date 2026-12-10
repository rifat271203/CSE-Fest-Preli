"""Reference model of Night Watch (Problem Statement §10, Rule Language §1-2).

The test-suite uses this as an *oracle*:

* the differential fuzz tests compare the service with this model, event by event;
* ``pytest --target reference`` runs the whole suite against an ASGI wrapper of it
  (``support/reference_app.py``) to check that the hand-written expectations agree
  with the spec as modelled here.

It processes the events of one night **in seq order** (ordering, gaps, duplicates
and validation live in ``reference_app.py``). Where the spec is silent, the choice
made here is marked ``AMBIGUOUS`` and has a matching test in ``test_ambiguities.py``.
"""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Iterable

DHAKA = timezone(timedelta(hours=6))
MONEY_IN = frozenset({"SALARY_CREDIT", "REMITTANCE_IN"})
MONEY_OUT = frozenset({"TRANSFER", "CARD_TXN", "BILL_PAY", "MFS_CASHOUT"})
MONEY = MONEY_IN | MONEY_OUT
OUTGOING = MONEY_OUT  # "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)"
SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}
FRAUD_REASONS = (
    "ACCOUNT_TAKEOVER",
    "MULE_ACTIVITY",
    "SOCIAL_ENGINEERING_SCAM",
    "CARD_TESTING",
    "DORMANT_REACTIVATION",
)


class _Missing:
    __slots__ = ()

    def __repr__(self) -> str:
        return "MISSING"


MISSING: Any = _Missing()


def ack() -> dict:
    return {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


def parse_ts(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z")


def dhaka(s: str) -> datetime:
    return parse_ts(s).astimezone(DHAKA)


def get_path(obj: Any, path: str) -> Any:
    """Dotted lookup. Absent or null -> MISSING (Rule Language §1.5)."""
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return MISSING
        cur = cur[part]
    return MISSING if cur is None else cur


def is_num(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)  # booleans are not numbers


def jtype(v: Any) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "num"
    if isinstance(v, str):
        return "str"
    return "other"


def same(a: Any, b: Any) -> bool:
    """JSON equality with strict types: True != 1, "1" != 1."""
    t = jtype(a)
    return t != "other" and t == jtype(b) and a == b


def _norm(s: str) -> str:
    return unicodedata.normalize("NFC", s).lower()


# --------------------------------------------------------------------------- features
_KEY_PATHS = {
    "account": "account_id",
    "customer": "customer.id",
    "card": "card_id",
    "device": "device_id",
    "payee": "counterparty.account_id",
}


@dataclass(frozen=True)
class Feature:
    agg: str  # count | distinct | sum | max | since | last
    types: frozenset
    key: str
    window: int | None = None
    current: bool = False  # "The current event also counts if it qualifies"
    where: Callable[[dict], bool] | None = None
    field: str | None = None


def _f(agg, types, key, window=None, current=False, where=None, field=None) -> Feature:
    return Feature(agg, frozenset(types), key, window, current, where, field)


def _failed(e: dict) -> bool:
    return e.get("success") is False


def _succeeded(e: dict) -> bool:
    return e.get("success") is True


def _amount_at_least(n: int):
    return lambda e: is_num(e.get("amount")) and e["amount"] >= n


def _amount_at_most(n: int):
    return lambda e: is_num(e.get("amount")) and e["amount"] <= n


FEATURES: dict[str, Feature] = {
    "f.agents_90m": _f("distinct", ["MFS_CASHOUT"], "account", 90, True, field="agent_id"),
    "f.bills_20m": _f("count", ["BILL_PAY"], "account", 20),
    "f.card_30m": _f("count", ["CARD_TXN"], "card", 30),
    "f.card_cnt_5m": _f("count", ["CARD_TXN"], "card", 5),
    "f.card_count_10m": _f("count", ["CARD_TXN"], "card", 10),
    "f.card_max_120m": _f("max", ["CARD_TXN"], "card", 120, True),
    "f.card_max_30m": _f("max", ["CARD_TXN"], "card", 30),
    "f.card_txn_15m": _f("count", ["CARD_TXN"], "card", 15),
    "f.cash_count_60m": _f("count", ["MFS_CASHOUT"], "customer", 60),
    "f.cash_max_45m": _f("max", ["MFS_CASHOUT"], "account", 45),
    "f.cashouts_10m": _f("count", ["MFS_CASHOUT"], "account", 10),
    "f.cp_senders_30m": _f("distinct", ["TRANSFER"], "payee", 30, True, field="account_id"),
    "f.cust_amt_60m": _f("sum", ["TRANSFER", "LOGIN"], "customer", 60),
    "f.dev_big_60m": _f("count", ["TRANSFER", "MFS_CASHOUT"], "device", 60, where=_amount_at_least(10000)),
    "f.dev_fail_30m": _f("count", ["LOGIN"], "device", 30, where=_failed),
    "f.dev_people_60m": _f("distinct", ["LOGIN", "TRANSFER"], "device", 60, field="customer.id"),
    "f.devices_60m": _f("distinct", ["LOGIN"], "customer", 60, field="device_id"),
    "f.failed_25m": _f("count", ["LOGIN"], "customer", 25, where=_failed),
    **{f"f.failed_logins_{n}m": _f("count", ["LOGIN"], "customer", n, where=_failed) for n in (20, 30, 45, 60)},
    "f.last_memo": _f("last", ["TRANSFER"], "account", field="memo"),
    "f.last_out_memo": _f("last", ["TRANSFER", "MFS_CASHOUT"], "account", field="memo"),
    "f.last_reset_method": _f("last", ["PASSWORD_RESET"], "customer", field="method"),
    "f.mins_since_device_change": _f("since", ["DEVICE_CHANGE"], "customer"),
    "f.mins_since_fail": _f("since", ["LOGIN"], "customer", where=_failed),
    "f.mins_since_login": _f("since", ["LOGIN"], "customer", where=_succeeded),
    "f.mins_since_out": _f("since", OUTGOING, "account"),
    "f.mins_since_reset": _f("since", ["PASSWORD_RESET"], "customer"),
    "f.mins_since_sim_swap": _f("since", ["SIM_SWAP"], "customer"),
    "f.new_device": _f("last", ["DEVICE_CHANGE"], "customer", field="new_device_id"),
    "f.out_cnt_60m": _f("count", OUTGOING, "account", 60),
    **{f"f.out_count_{n}m": _f("count", OUTGOING, "account", n) for n in (10, 15, 20, 25, 30)},
    "f.out_new_sum_90m": _f(
        "sum", ["TRANSFER"], "account", 90, where=lambda e: get_path(e, "counterparty.first_seen") is MISSING
    ),
    "f.out_sum_30m_inc": _f("sum", OUTGOING, "account", 30, True),
    **{f"f.out_sum_{n}m": _f("sum", OUTGOING, "account", n) for n in (15, 30, 60, 90)},
    "f.payers_60m": _f("distinct", ["TRANSFER"], "payee", 60, field="account_id"),
    "f.senders_15m": _f("distinct", ["TRANSFER"], "payee", 15, True, field="account_id"),
    "f.senders_to_cp_60m": _f("distinct", ["TRANSFER"], "payee", 60, True, field="account_id"),
    "f.small_card_10m": _f("count", ["CARD_TXN"], "card", 10, where=_amount_at_most(100)),
    "f.tr_max_60m": _f("max", ["TRANSFER"], "account", 60),
}

BUILTINS = (
    "account.balance",
    "txn.hour",
    "txn.geo_is_home",
    "txn.amount_pct_of_monthly_avg",
    "counterparty.is_new",
    "counterparty.first_seen_days",
    "counterparty.confirmed_fraud",
    "counterparty.mins_since_beneficiary_add",
)


def is_echoed_fact(name: str) -> bool:
    """Facts that go into the response's `facts` (built-ins and features, never event.*)."""
    return name in FEATURES or name in BUILTINS


def _mins(later: str, earlier: str) -> int:
    return int((parse_ts(later) - parse_ts(earlier)).total_seconds() // 60)


def feature_value(name: str, ev: dict, history: list[dict]) -> Any:
    spec = FEATURES[name]
    kp = _KEY_PATHS[spec.key]
    key = get_path(ev, kp)
    if key is MISSING:
        return MISSING  # "If the current event has no value there, the feature is missing."
    t = parse_ts(ev["ts"])

    def qualifies(e: dict) -> bool:
        return (
            e["type"] in spec.types
            and same(get_path(e, kp), key)
            and (spec.where is None or spec.where(e))
        )

    pool = [e for e in history if qualifies(e)]
    if spec.window is not None:
        lo = t - timedelta(minutes=spec.window)
        pool = [e for e in pool if lo <= parse_ts(e["ts"]) <= t]
    if spec.current and qualifies(ev):
        pool.append(ev)

    if spec.agg == "count":
        return len(pool)
    if spec.agg == "distinct":
        vals = {(jtype(v), v) for v in (get_path(e, spec.field) for e in pool) if jtype(v) != "other"}
        return len(vals)
    amounts = [e["amount"] for e in pool if is_num(e.get("amount"))]
    if spec.agg == "sum":
        return sum(amounts)
    if spec.agg == "max":
        return max(amounts) if amounts else MISSING
    if not pool:
        return MISSING
    if spec.agg == "since":
        return _mins(ev["ts"], pool[-1]["ts"])
    if spec.agg == "last":
        return get_path(pool[-1], spec.field)
    raise AssertionError(spec.agg)


# --------------------------------------------------------------------------- conditions
def leaf_facts(cond: dict) -> Iterable[str]:
    if "all" in cond:
        for c in cond["all"]:
            yield from leaf_facts(c)
    elif "any" in cond:
        for c in cond["any"]:
            yield from leaf_facts(c)
    elif "not" in cond:
        yield from leaf_facts(cond["not"])
    else:
        yield cond["fact"]


def eval_leaf(f: Any, op: str, v: Any) -> bool:
    if op == "is_missing":
        return f is MISSING or f is None
    if f is MISSING or f is None:
        return False  # also for neq / not_in
    if op == "eq":
        return same(f, v)
    if op == "neq":
        return jtype(f) != "other" and jtype(f) == jtype(v) and f != v
    if op in ("gt", "gte", "lt", "lte"):
        if not (is_num(f) and is_num(v)):
            return False
        return {"gt": f > v, "gte": f >= v, "lt": f < v, "lte": f <= v}[op]
    if op in ("in", "not_in"):
        if not isinstance(v, list):
            return False
        hit = any(same(f, x) for x in v)
        return hit if op == "in" else not hit
    if op == "contains_any":
        if not isinstance(f, str) or not isinstance(v, list):
            return False
        nf = _norm(f)
        return any(isinstance(x, str) and _norm(x) in nf for x in v)
    return False


def eval_cond(cond: dict, fact: Callable[[str], Any]) -> bool:
    if "all" in cond:
        return all(eval_cond(c, fact) for c in cond["all"])
    if "any" in cond:
        return any(eval_cond(c, fact) for c in cond["any"])
    if "not" in cond:
        return not eval_cond(cond["not"], fact)
    return eval_leaf(fact(cond["fact"]), cond["op"], cond.get("value"))


def compile_ruleset(ruleset: dict, compile_text: Callable[[str], dict]) -> list[dict] | None:
    """Compile a JSON ruleset with `compile_text(text) -> {when, then, stop}`; None on failure.

    AMBIGUOUS: disabled rules are skipped completely, so they are not compiled.
    """
    out = []
    try:
        for r in ruleset["rules"]:
            if not r["enabled"]:
                continue
            c = compile_text(r["text"])
            out.append({"id": r["id"], "priority": r["priority"], "when": c["when"],
                        "then": {"freeze": False, **c["then"]}, "stop": bool(c["stop"])})
    except Exception:
        return None
    return out


# --------------------------------------------------------------------------- engine
class Engine:
    """State of one night; `process` must be called in seq order with valid events."""

    def __init__(self, config: dict, compiled: list[dict] | None):
        self.available = {a["account_id"]: a["balance"] for a in config["accounts"]}
        self.capacity = config["hold_capacity_per_hour"]
        self.holds_used: dict[str, int] = defaultdict(int)
        self.frozen: set[str] = set()
        self.fraud_payees: set[str] = set()
        self.history: list[dict] = []
        self.records: dict[int, dict] = {}
        self.default = config["rules"]["default"]
        self.rules = compiled or []

    @classmethod
    def start(cls, ev: dict, compiled: list[dict] | None) -> tuple["Engine", tuple[int, dict]]:
        eng = cls(ev["config"], compiled)
        eng._remember(ev, None)
        if compiled is None:
            return eng, (422, {"error": "COMPILATION_FAILED"})
        return eng, (200, ack())

    # -- public
    def process(self, ev: dict, compiled: list[dict] | None = None) -> tuple[int, dict]:
        t = ev["type"]
        if t == "RULES_UPDATE":
            self._remember(ev, None)
            if compiled is None:
                return 422, {"error": "COMPILATION_FAILED"}  # previous ruleset stays in force
            self.rules, self.default = compiled, ev["rules"]["default"]
            return 200, ack()
        if t == "ANALYST_VERDICT":
            self._verdict(ev)
            self._remember(ev, None)
            return 200, ack()
        if t not in MONEY:
            self._remember(ev, None)
            return 200, ack()
        body = self._money(ev)
        self._remember(ev, body["decision"])
        return 200, body

    # -- internals
    def _remember(self, ev: dict, decision: str | None) -> None:
        self.history.append(ev)
        self.records[ev["seq"]] = {"event": ev, "decision": decision, "open": decision == "HOLD"}

    def fact(self, name: str, ev: dict) -> Any:
        if name.startswith("event."):
            return get_path(ev, name[len("event."):])
        if name in FEATURES:
            return feature_value(name, ev, self.history)
        return self._builtin(name, ev)

    def _builtin(self, name: str, ev: dict) -> Any:
        t = ev["type"]
        if t not in MONEY_OUT or name not in BUILTINS:
            return MISSING
        if name == "account.balance":
            return self.available[ev["account_id"]]
        if name == "txn.hour":
            return dhaka(ev["ts"]).hour
        if name == "txn.geo_is_home":
            g = get_path(ev, "geo")
            return MISSING if g is MISSING else g == get_path(ev, "customer.home_geo")
        if name == "txn.amount_pct_of_monthly_avg":
            return ev["amount"] * 100 // max(1, ev["customer"]["avg_monthly_out"])
        if t != "TRANSFER":
            return MISSING  # counterparty.* facts are TRANSFER-only
        cp = ev["counterparty"]
        fs = cp.get("first_seen")
        if name == "counterparty.is_new":
            return fs is None
        if name == "counterparty.first_seen_days":
            return MISSING if fs is None else (dhaka(ev["ts"]).date() - date.fromisoformat(fs)).days
        if name == "counterparty.confirmed_fraud":
            return cp["account_id"] in self.fraud_payees
        if name == "counterparty.mins_since_beneficiary_add":
            last = None
            for e in self.history:
                if (e["type"] == "BENEFICIARY_ADD"
                        and same(get_path(e, "customer.id"), ev["customer"]["id"])
                        and same(get_path(e, "beneficiary.account_id"), cp["account_id"])):
                    last = e["ts"]
            return MISSING if last is None else _mins(ev["ts"], last)
        return MISSING

    def evaluate(self, ev: dict):
        rules = sorted(self.rules, key=lambda r: (r["priority"], r["id"]))  # str order = code points
        cache: dict[str, Any] = {}

        def fact(name: str) -> Any:
            if name not in cache:
                cache[name] = self.fact(name, ev)
            return cache[name]

        matched = []
        for r in rules:
            if eval_cond(r["when"], fact):
                matched.append(r)
                if r["stop"]:
                    break
        facts = {}
        for r in rules:  # every enabled rule, matched or not, before or after a stop
            for name in leaf_facts(r["when"]):
                if is_echoed_fact(name):
                    v = fact(name)
                    facts[name] = None if v is MISSING else v
        if not matched:
            decision, reasons = self.default["decision"], [self.default["reason"]]
        else:
            # AMBIGUOUS: the strictest decision wins (DECLINE > HOLD > APPROVE); reason codes are
            # the matched rules' reasons in evaluation order, de-duplicated, NONE dropped when a
            # fraud reason is present.
            decision = max((r["then"]["decision"] for r in matched), key=SEVERITY.__getitem__)
            reasons = []
            for r in matched:
                if r["then"]["reason"] not in reasons:
                    reasons.append(r["then"]["reason"])
            if len(reasons) > 1 and "NONE" in reasons:
                reasons.remove("NONE")
        freeze = decision == "DECLINE" and any(
            r["then"]["decision"] == "DECLINE" and r["then"].get("freeze") for r in matched
        )
        return decision, reasons, [r["id"] for r in matched], freeze, facts

    def _money(self, ev: dict) -> dict:
        acct, amt = ev["account_id"], ev["amount"]
        if ev["type"] in MONEY_IN:
            self.available[acct] += amt  # always credited, even into a frozen account
            return self._body("APPROVE", ["NONE"], [], [], acct, None, "money in: credited")
        if acct in self.frozen:
            return self._body("DECLINE", ["ACCOUNT_FROZEN"], [], [], acct, None, "account is frozen")
        if self.available[acct] < amt:
            return self._body("DECLINE", ["INSUFFICIENT_FUNDS"], [], [], acct, None, "insufficient funds")
        decision, reasons, matched, freeze, facts = self.evaluate(ev)
        if decision == "HOLD":
            hour = dhaka(ev["ts"]).strftime("%Y-%m-%dT%H")
            if self.holds_used[hour] >= self.capacity:
                decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
            else:
                self.holds_used[hour] += 1
        actions = []
        if decision == "DECLINE" and freeze:
            actions = [{"type": "FREEZE", "account_id": acct}]
            self.frozen.add(acct)
        if decision in ("APPROVE", "HOLD"):
            self.available[acct] -= amt
        if decision == "APPROVE" and self._internal(ev):
            self.available[ev["counterparty"]["account_id"]] += amt
        why = f"{decision} by {', '.join(matched) or 'default'}; facts: {facts}"
        return self._body(decision, reasons, matched, actions, acct, facts, why)

    @staticmethod
    def _internal(ev: dict) -> bool:
        return ev["type"] == "TRANSFER" and ev.get("rail") == "INTERNAL"

    def _verdict(self, ev: dict) -> None:
        rec = self.records.get(ev["ref_seq"])
        if rec is None:  # never processed, given up, or still in the future
            return
        e = rec["event"]
        if rec["decision"] == "HOLD" and rec["open"]:
            rec["open"] = False
            if ev["verdict"] == "FRAUD":
                self.available[e["account_id"]] += e["amount"]  # released
            elif self._internal(e):
                self.available[e["counterparty"]["account_id"]] += e["amount"]  # captured
        if ev["verdict"] == "FRAUD" and e["type"] == "TRANSFER":
            self.fraud_payees.add(e["counterparty"]["account_id"])

    def _body(self, decision, reasons, matched, actions, acct, facts, why) -> dict:
        body = {
            "decision": decision,
            "reason_codes": reasons,
            "matched_rules": matched,
            "actions": actions,
            "balance_after": self.available[acct],
            "explanation": why,
        }
        if facts is not None:
            body["facts"] = facts
        return body


def expected_night(events: list[dict], compile_text: Callable[[str], dict]) -> dict[int, tuple[int, dict]]:
    """Expected (status, body) per seq for a night delivered in seq order with nothing lost."""
    start = events[0]
    eng, res = Engine.start(start, compile_ruleset(start["config"]["rules"], compile_text))
    out = {start["seq"]: res}
    for ev in events[1:]:
        compiled = compile_ruleset(ev["rules"], compile_text) if ev["type"] == "RULES_UPDATE" else None
        out[ev["seq"]] = eng.process(ev, compiled)
    return out
