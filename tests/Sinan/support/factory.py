"""Event factories and a tiny DSL for compiled rules.

A rule built with `rule(...)` travels to the service as English text ``"@json:{...}"``.
The fake compiler (see conftest.py) turns that text back into the compiled rule, so
tests can pin exact semantics without paying for, or depending on, the LLM.
"""

from __future__ import annotations

import copy
import json
import uuid
from datetime import date, datetime, timedelta
from typing import Any

ABSENT: Any = object()  # "leave this field out of the event"

DEFAULT_PROFILE = {
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 1460,
    "last_active_days": 1,
    "avg_monthly_out": 30000,
    "home_geo": "Rajshahi",
}


def acct(cid: str) -> str:
    """C-113 -> A-113 (each customer owns exactly one account)."""
    return "A-" + cid.split("-", 1)[1]


# --------------------------------------------------------------------------- rule DSL
def leaf(fact: str, op: str, value: Any = None) -> dict:
    return {"fact": fact, "op": op, "value": value}


def all_(*conds: dict) -> dict:
    return {"all": list(conds)}


def any_(*conds: dict) -> dict:
    return {"any": list(conds)}


def not_(cond: dict) -> dict:
    return {"not": cond}


ALWAYS = {"all": []}  # empty all is true
NEVER = {"any": []}  # empty any is false


def compiled(when: dict, decision="HOLD", reason="ACCOUNT_TAKEOVER", *, freeze=False, stop=False) -> dict:
    return {"when": when, "then": {"decision": decision, "reason": reason, "freeze": freeze}, "stop": stop}


def rule(rid: str, when: dict, decision="HOLD", reason="ACCOUNT_TAKEOVER", *, freeze=False, stop=False,
         priority=10, enabled=True) -> dict:
    body = compiled(when, decision, reason, freeze=freeze, stop=stop)
    return {"id": rid, "priority": priority, "enabled": enabled,
            "text": "@json:" + json.dumps(body, ensure_ascii=False)}


def text_rule(rid: str, text: str, priority=10, enabled=True) -> dict:
    return {"id": rid, "priority": priority, "enabled": enabled, "text": text}


def probe(*facts: str, rid="R-PROBE", priority=1000) -> dict:
    """A rule that never matches but reads `facts`, so the service must echo them in `facts`."""
    return rule(rid, all_(NEVER, *[leaf(f, "is_missing") for f in facts]), "APPROVE", "NONE", priority=priority)


def ruleset(rules=(), default=("APPROVE", "NONE"), version="R-T") -> dict:
    return {"version": version, "default": {"decision": default[0], "reason": default[1]}, "rules": list(rules)}


# --------------------------------------------------------------------------- night builder
class Night:
    """Builds the events of one night with auto-numbered seq and strictly increasing ts.

    Times are "HH:MM" or "HH:MM:SS" on the Dhaka clock; hours before 12:00 belong to the
    next calendar day (the night runs 22:30 -> 04:00).  Pass `seq=` to craft an event
    outside the normal sequence (it is then not tracked).
    """

    def __init__(self, accounts: dict[str, int] | None = None, *, rules=(), default=("APPROVE", "NONE"),
                 capacity=5, gap_ms=1500, day=date(2026, 12, 10), start="22:30", end="04:00",
                 profiles: dict[str, dict] | None = None, session_id: str | None = None):
        self.sid = session_id or f"T-{uuid.uuid4().hex[:12]}"
        self.day = day
        accounts = {"C-113": 80000} if accounts is None else accounts
        self.balances = dict(accounts)
        self.customers = {
            cid: {"id": cid, **DEFAULT_PROFILE, **(profiles or {}).get(cid, {})} for cid in accounts
        }
        self.rules, self.default = list(rules), default
        self.capacity, self.gap_ms = capacity, gap_ms
        self.start_at, self.end_at = start, end
        self.seq = 0
        self.last_ts: str | None = None
        self.events: list[dict] = []

    # -- time
    def ts(self, at: str | datetime) -> str:
        if isinstance(at, datetime):
            dt = at
        else:
            parts = [int(p) for p in at.split(":")]
            h, m, s = parts[0], parts[1], parts[2] if len(parts) > 2 else 0
            d = self.day if h >= 12 else self.day + timedelta(days=1)
            dt = datetime(d.year, d.month, d.day, h, m, s)
        return dt.strftime("%Y-%m-%dT%H:%M:%S") + "+06:00"

    def _ev(self, type_: str, at, seq: int | None = None, **fields) -> dict:
        ts = self.ts(at)
        tracked = seq is None
        if tracked:
            seq = self.seq + 1
            assert self.last_ts is None or ts > self.last_ts, f"ts must increase with seq ({ts} after {self.last_ts})"
            self.seq, self.last_ts = seq, ts
        ev = {"session_id": self.sid, "seq": seq, "type": type_, "ts": ts, "received_at": ts}
        ev.update({k: v for k, v in fields.items() if v is not ABSENT})
        if tracked:
            self.events.append(ev)
        return ev

    def cust(self, cid: str) -> dict:
        return copy.deepcopy(self.customers[cid])

    # -- envelope events
    def start(self, at: str | None = None, **config_overrides) -> dict:
        config = {
            "night_start": self.ts(self.start_at),
            "night_end": self.ts(self.end_at),
            "hold_capacity_per_hour": self.capacity,
            "gap_timeout_ms": self.gap_ms,
            "accounts": [{"account_id": acct(c), "customer_id": c, "balance": b} for c, b in self.balances.items()],
            "rules": ruleset(self.rules, self.default, "R-1"),
            **config_overrides,
        }
        return self._ev("SESSION_START", at or self.start_at, config=config)

    def rules_update(self, at, rules=(), default=("APPROVE", "NONE"), version="R-2", seq=None) -> dict:
        return self._ev("RULES_UPDATE", at, seq, rules=ruleset(rules, default, version))

    def end(self, at="03:59", seq=None) -> dict:
        return self._ev("SESSION_END", at, seq)

    def verdict(self, at, ref_seq: int, verdict="FRAUD", seq=None) -> dict:
        return self._ev("ANALYST_VERDICT", at, seq, ref_seq=ref_seq, verdict=verdict)

    # -- customer events
    def login(self, cid, at, success=False, device="D-1", geo="Dhaka", seq=None) -> dict:
        return self._ev("LOGIN", at, seq, customer=self.cust(cid), device_id=device, geo=geo, success=success)

    def sim_swap(self, cid, at, seq=None) -> dict:
        return self._ev("SIM_SWAP", at, seq, customer=self.cust(cid))

    def device_change(self, cid, at, old="D-1", new="D-2", seq=None) -> dict:
        return self._ev("DEVICE_CHANGE", at, seq, customer=self.cust(cid), old_device_id=old, new_device_id=new)

    def password_reset(self, cid, at, method="SMS_OTP", device="D-1", seq=None) -> dict:
        return self._ev("PASSWORD_RESET", at, seq, customer=self.cust(cid), device_id=device, method=method)

    def beneficiary_add(self, cid, at, account="X-771", bank="Eastern Bank", name="Rakib Traders", seq=None) -> dict:
        return self._ev("BENEFICIARY_ADD", at, seq, customer=self.cust(cid),
                        beneficiary={"account_id": account, "bank": bank, "name": name})

    # -- money events
    def transfer(self, cid, at, amount, to="X-771", rail="NPSB", first_seen=None, device="D-1", geo="Dhaka",
                 memo=ABSENT, bank="Eastern Bank", name="Rakib Traders", seq=None) -> dict:
        if rail == "INTERNAL" and to.startswith("C-"):
            to = acct(to)
        return self._ev("TRANSFER", at, seq, customer=self.cust(cid), account_id=acct(cid), amount=amount,
                        rail=rail, device_id=device, geo=geo,
                        counterparty={"account_id": to, "bank": bank, "name": name, "first_seen": first_seen},
                        memo=memo)

    def card(self, cid, at, amount, card="K-1", merchant="M-1", category="GROCERY", country="BD",
             entry_mode="POS", seq=None) -> dict:
        return self._ev("CARD_TXN", at, seq, customer=self.cust(cid), account_id=acct(cid), amount=amount,
                        card_id=card, merchant={"id": merchant, "category": category, "country": country},
                        entry_mode=entry_mode)

    def bill(self, cid, at, amount, biller="ELECTRICITY", seq=None) -> dict:
        return self._ev("BILL_PAY", at, seq, customer=self.cust(cid), account_id=acct(cid), amount=amount,
                        biller_category=biller)

    def cashout(self, cid, at, amount, agent="AG-1", geo="Dhaka", memo=ABSENT, seq=None) -> dict:
        return self._ev("MFS_CASHOUT", at, seq, customer=self.cust(cid), account_id=acct(cid), amount=amount,
                        agent_id=agent, geo=geo, memo=memo)

    def salary(self, cid, at, amount, source="Acme Ltd", seq=None) -> dict:
        return self._ev("SALARY_CREDIT", at, seq, customer=self.cust(cid), account_id=acct(cid), amount=amount,
                        source=source)

    def remit(self, cid, at, amount, country="AE", seq=None) -> dict:
        return self._ev("REMITTANCE_IN", at, seq, customer=self.cust(cid), account_id=acct(cid), amount=amount,
                        source_country=country)


def mutate(event: dict, path: str, value: Any) -> dict:
    """Copy of `event` with dotted `path` set to `value` (ABSENT removes it)."""
    ev = copy.deepcopy(event)
    *parents, last = path.split(".")
    cur = ev
    for p in parents:
        cur = cur[p]
    if value is ABSENT:
        cur.pop(last, None)
    else:
        cur[last] = value
    return ev
