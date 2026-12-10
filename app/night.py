"""One night's bank state and the decision pipeline (Problem Statement §10)."""

from collections import Counter
from typing import Any

from app.engine import Ruleset, evaluate
from app.features import compute_fact
from app.keywords import MONEY_IN, MONEY_OUT


def ack() -> dict:
    return {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


class Night:
    def __init__(self, config: dict) -> None:
        self.available: dict[str, int] = {a["account_id"]: a["balance"] for a in config["accounts"]}
        self.capacity: int = config["hold_capacity_per_hour"]
        self.gap_seconds: float = config["gap_timeout_ms"] / 1000
        # Until SESSION_START compiles (or if it fails), events get the ruleset's default.
        self.ruleset = Ruleset(config["rules"]["default"])
        self.frozen: set[str] = set()
        self.holds: dict[int, dict] = {}
        self.holds_used: Counter[str] = Counter()
        self.fraud_payees: set[str] = set()
        self.history: list[dict] = []  # processed events in seq order
        self.by_seq: dict[int, dict] = {}

    def record(self, event: dict) -> None:
        self.history.append(event)
        self.by_seq[event["seq"]] = event

    def process(self, event: dict) -> dict:
        """Apply one in-order event that is not SESSION_START or RULES_UPDATE."""
        kind = event["type"]
        if kind in MONEY_IN:
            self.available[event["account_id"]] += event["amount"]  # credited even when frozen
            body = self._money(event, "APPROVE", ["NONE"])
        elif kind in MONEY_OUT:
            body = self._money_out(event)
        else:
            if kind == "ANALYST_VERDICT":
                self._verdict(event)
            body = ack()
        self.record(event)
        return body

    def _money_out(self, event: dict) -> dict:
        account, amount = event["account_id"], event["amount"]
        if account in self.frozen:
            return self._money(event, "DECLINE", ["ACCOUNT_FROZEN"])
        if self.available[account] < amount:
            return self._money(event, "DECLINE", ["INSUFFICIENT_FUNDS"])

        values: dict[str, Any] = {}

        def get(name: str) -> Any:
            if name not in values:
                values[name] = compute_fact(name, event, self)
            return values[name]

        facts = {name: get(name) for name in self.ruleset.reported_facts}
        outcome = evaluate(self.ruleset, get)
        decision, reasons = outcome.decision, outcome.reason_codes
        matched = [r["id"] for r in outcome.matched]

        if decision == "HOLD":
            hour = event["ts"][:13]  # Dhaka clock hour of the event
            if self.holds_used[hour] >= self.capacity:
                decision, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
            else:
                self.holds_used[hour] += 1

        actions = []
        if decision == "DECLINE" and any(
            r["then"]["decision"] == "DECLINE" and r["then"].get("freeze") for r in outcome.matched
        ):
            actions = [{"type": "FREEZE", "account_id": account}]
            self.frozen.add(account)

        receiver = None
        if event["type"] == "TRANSFER" and event["rail"] == "INTERNAL":
            receiver = event["counterparty"]["account_id"]
        if decision == "APPROVE":
            self.available[account] -= amount
            if receiver is not None:
                self.available[receiver] += amount
        elif decision == "HOLD":
            self.available[account] -= amount
            self.holds[event["seq"]] = {"account": account, "amount": amount, "receiver": receiver, "open": True}

        return self._money(event, decision, reasons, matched, actions, facts)

    def _verdict(self, event: dict) -> None:
        ref = event["ref_seq"]
        hold = self.holds.get(ref)
        if hold is not None and hold["open"]:
            hold["open"] = False
            if event["verdict"] == "FRAUD":
                self.available[hold["account"]] += hold["amount"]  # released
            elif hold["receiver"] is not None:
                self.available[hold["receiver"]] += hold["amount"]  # captured, credited inside the bank
        target = self.by_seq.get(ref)
        if event["verdict"] == "FRAUD" and target is not None and target["type"] == "TRANSFER":
            self.fraud_payees.add(target["counterparty"]["account_id"])

    def _money(self, event, decision, reasons, matched=(), actions=(), facts=None) -> dict:
        body = {
            "decision": decision,
            "reason_codes": list(reasons),
            "matched_rules": list(matched),
            "actions": list(actions),
            "balance_after": self.available[event["account_id"]],
        }
        if facts is not None:
            body["facts"] = facts
        body["explanation"] = _explain(decision, reasons, matched, facts)
        return body


def _explain(decision: str, reasons: list[str], matched: list[str], facts: dict | None) -> str:
    text = f"{decision} by {', '.join(matched)}" if matched else decision
    text += f" ({', '.join(reasons)})"
    if facts:
        text += "; facts: " + ", ".join(f"{k}={_show(v)}" for k, v in facts.items())
    return text + "."


def _show(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)
