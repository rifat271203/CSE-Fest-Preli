"""Small event builders shared by tests."""

from datetime import datetime, timedelta

BASE = datetime.fromisoformat("2026-12-10T22:00:00+06:00")
CUSTOMER = {
    "id": "C-1", "segment": "SALARIED", "age_band": "26-35", "avg_monthly_out": 30000,
    "home_geo": "Rajshahi", "account_age_days": 1460, "last_active_days": 1,
}


def ts(minute: float) -> str:
    return (BASE + timedelta(minutes=minute)).isoformat()


def event(seq: int, kind: str, minute: float, session: str = "S-1", **fields) -> dict:
    out = {"session_id": session, "seq": seq, "type": kind, "ts": ts(minute), "received_at": ts(minute)}
    if kind not in ("SESSION_START", "SESSION_END", "RULES_UPDATE", "ANALYST_VERDICT"):
        out["customer"] = dict(CUSTOMER)
    out.update(fields)
    return out


def transfer(seq, minute, amount, payee="X-9", first_seen=None, account="A-1", **extra):
    fields = {
        "account_id": account, "amount": amount, "rail": "NPSB", "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": payee, "bank": "Other Bank", "name": "Payee", "first_seen": first_seen},
    }
    fields.update(extra)
    return event(seq, "TRANSFER", minute, **fields)


def start(session="S-1", rules=None, balance=100000, accounts=None, gap_ms=1500, capacity=5):
    return event(1, "SESSION_START", 0, session, config={
        "night_start": ts(0), "night_end": ts(300), "hold_capacity_per_hour": capacity,
        "gap_timeout_ms": gap_ms,
        "accounts": accounts or [{"account_id": "A-1", "customer_id": "C-1", "balance": balance}],
        "rules": rules or {"version": "R-0", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []},
    })


class FakeNight:
    def __init__(self, history=(), available=None, fraud=()):
        self.history = list(history)
        self.available = available or {"A-1": 100000}
        self.fraud_payees = set(fraud)
