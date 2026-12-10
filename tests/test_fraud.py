"""Fraud-path tests for POST /decide.

Speaks to the in-process app through FastAPI's TestClient, or to BASE_URL
(via requests) when that env var is set. Does not import the rule engine to
decide outcomes: every check is an HTTP response.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Night 0 rule texts, verbatim.
# ---------------------------------------------------------------------------

_DEFAULT = {"decision": "APPROVE", "reason": "NONE"}

_R1_ATO = (
    "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee "
    "they have never paid before, and on top of both of those either the amount is 50000 Taka or more "
    "or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments "
    "or bill payments) in the 10 minutes before this one, then decline it as an account takeover, "
    "freeze the account, and don't check any further rules."
)
_R2_ATO = (
    "Decline it as an account takeover and freeze the account when three things come together: "
    "the customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer "
    "has never paid before, and either the amount is at least 50000 Taka or this account already made "
    "at least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill payment) in the 10 minutes "
    "before this one. Once that matches, don't check any further rules."
)
_R2_HOLD = (
    "If the customer has failed to log in 2 or more times in the 45 minutes before this event, "
    "and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, "
    "and keep checking the rest."
)

R1_TEXT_RULES = {
    "version": "R-1",
    "default": dict(_DEFAULT),
    "rules": [{"id": "R-ATO-02", "priority": 10, "enabled": True, "text": _R1_ATO}],
}
R2_RULES = {
    "version": "R-2",
    "default": dict(_DEFAULT),
    "rules": [
        {"id": "R-ATO-02", "priority": 10, "enabled": True, "text": _R2_ATO},
        {"id": "R-ATO-03", "priority": 20, "enabled": True, "text": _R2_HOLD},
    ],
}

_CONFIRMED = (
    "Hold it for the analysts with no fraud reason when the payee has been confirmed as a fraudster "
    "by the analysts, and keep checking the rest."
)
_NOT_SIM = (
    "If it is not the case that the customer's latest SIM swap was 60 minutes ago or less, "
    "then approve it with no fraud reason, and keep checking the rest."
)
_NEQ_MEMO = 'If the memo is not equal to "rent", decline it as card testing, and keep checking the rest.'
_NOT_IN_MEMO = 'If the memo is none of these: "rent", decline it as mule activity, and keep checking the rest.'
_NUMBER_ONE = (
    "If whether the payee is new equals the number 1, then decline it as card testing, "
    "and keep checking the rest."
)
_UNDEF_12 = (
    "If a count of failed logins in the 12 minutes before this event is 2 or more, "
    "hold it for the analysts as an account takeover, and keep checking the rest."
)

TZ = timezone(timedelta(hours=6))
BASE = "2026-12-10T22:30:00+06:00"
CUSTOMER = {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 1460,
    "last_active_days": 1,
    "avg_monthly_out": 30000,
    "home_geo": "Rajshahi",
}
PAYEE = {
    "account_id": "X-771",
    "bank": "Eastern Bank",
    "name": "Rakib Traders",
    "first_seen": None,
}
FREEZE_A1 = [{"type": "FREEZE", "account_id": "A-1"}]
_ROWS: list[tuple[str, str, str]] = []
_CLIENT = None


def new_session() -> str:
    return "S-" + uuid.uuid4().hex[:12]


def _rules(rules: list[dict], version: str = "R-X", default: dict | None = None) -> dict:
    return {"version": version, "default": dict(default or _DEFAULT), "rules": rules}


def _rule(rule_id: str, priority: int, text: str, enabled: bool = True) -> dict:
    return {"id": rule_id, "priority": priority, "enabled": enabled, "text": text}


def r2_facts(mins, is_new: bool, out_count: int, fails: int) -> dict:
    """The only facts an enabled R-2 ruleset is allowed to echo."""
    return {
        "f.mins_since_sim_swap": mins,
        "counterparty.is_new": is_new,
        "f.out_count_10m": out_count,
        "f.failed_logins_45m": fails,
    }


def r1_facts(mins, is_new: bool, out_count: int) -> dict:
    return {
        "f.mins_since_sim_swap": mins,
        "counterparty.is_new": is_new,
        "f.out_count_10m": out_count,
    }


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

class _Remote:
    """requests session with the same post/json surface as TestClient."""

    def __init__(self, base: str) -> None:
        import requests

        self._http = requests.Session()
        self._base = base.rstrip("/")

    def post(self, path: str, json: dict):  # noqa: A002
        return self._http.post(self._base + path, json=json, timeout=30)


@pytest.fixture
def http():
    """One client for this test. BASE_URL switches the whole suite to the deployment."""
    global _CLIENT
    base = os.environ.get("BASE_URL")
    if base:
        client = _Remote(base)
        _CLIENT = client
        yield client
        _CLIENT = None
        return
    from app.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        _CLIENT = client
        yield client
        _CLIENT = None


def send(event: dict) -> tuple[int, dict]:
    """POST /decide. Returns (status, json body)."""
    response = _CLIENT.post("/decide", json=event)
    try:
        body = response.json()
    except Exception:
        body = {"_raw": getattr(response, "text", "")}
    return response.status_code, body


# ---------------------------------------------------------------------------
# Event builders. Seq and ts only move forward.
# ---------------------------------------------------------------------------

def _fmt(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat()


class Book:
    """One night: unique session_id, strictly increasing seq and ts."""

    def __init__(
        self,
        rules: dict | None = None,
        hold_cap: int = 5,
        gap_ms: int = 60_000,
        accounts: list[dict] | None = None,
        balance: int = 80_000,
    ) -> None:
        self.sid = new_session()
        self.seq = 0
        self.clock: datetime | None = None
        self.rules = rules if rules is not None else R2_RULES
        self.hold_cap = hold_cap
        self.gap_ms = gap_ms
        self.accounts = accounts or [
            {"account_id": "A-1", "customer_id": "C-1", "balance": balance}
        ]

    def _stamp(self, ts: str | None) -> str:
        if ts is None:
            self.clock = (self.clock or datetime.fromisoformat(BASE)) + (
                timedelta(0) if self.clock is None else timedelta(seconds=1)
            )
            if self.seq == 0 and ts is None:
                self.clock = datetime.fromisoformat(BASE)
        else:
            parsed = datetime.fromisoformat(ts)
            if self.clock is not None and parsed < self.clock:
                raise ValueError(f"ts {ts} is before the previous event { _fmt(self.clock) }")
            self.clock = parsed
        assert self.clock is not None
        return _fmt(self.clock)

    def _emit(self, kind: str, ts: str | None, **fields) -> dict:
        # First event with no ts sits on the base instant; later ones move forward.
        if ts is None and self.clock is None:
            stamp = self._stamp(BASE)
        elif ts is None:
            assert self.clock is not None
            stamp = self._stamp(_fmt(self.clock + timedelta(seconds=1)))
        else:
            stamp = self._stamp(ts)
        self.seq += 1
        return {
            "session_id": self.sid,
            "seq": self.seq,
            "type": kind,
            "ts": stamp,
            "received_at": stamp,
            **fields,
        }

    def session_start(self, rules: dict | None = None, accounts: list[dict] | None = None,
                      hold_cap: int | None = None, gap_ms: int | None = None, ts: str | None = None) -> dict:
        return self._emit(
            "SESSION_START",
            ts,
            config={
                "night_start": "2026-12-10T22:30:00+06:00",
                "night_end": "2026-12-11T04:00:00+06:00",
                "hold_capacity_per_hour": self.hold_cap if hold_cap is None else hold_cap,
                "gap_timeout_ms": self.gap_ms if gap_ms is None else gap_ms,
                "accounts": accounts if accounts is not None else self.accounts,
                "rules": rules if rules is not None else self.rules,
            },
        )

    def transfer(self, amount: int = 1000, ts: str | None = None, *, account: str = "A-1",
                 rail: str = "NPSB", first_seen: str | None = None, payee: str = "X-771",
                 device_id: str = "D-1", geo: str = "Dhaka", customer: dict | None = None) -> dict:
        counterparty = dict(PAYEE)
        counterparty["account_id"] = payee
        counterparty["first_seen"] = first_seen
        return self._emit(
            "TRANSFER",
            ts,
            customer=dict(customer or CUSTOMER),
            account_id=account,
            amount=amount,
            rail=rail,
            device_id=device_id,
            geo=geo,
            counterparty=counterparty,
        )

    def login_fail(self, ts: str | None = None, device_id: str = "D-1", geo: str = "Dhaka") -> dict:
        return self._emit(
            "LOGIN", ts, customer=dict(CUSTOMER), device_id=device_id, geo=geo, success=False,
        )

    def sim_swap(self, ts: str | None = None) -> dict:
        return self._emit("SIM_SWAP", ts, customer=dict(CUSTOMER))

    def rules_update(self, rules: dict, ts: str | None = None) -> dict:
        return self._emit("RULES_UPDATE", ts, rules=rules)

    def verdict(self, ref_seq: int, verdict: str, ts: str | None = None) -> dict:
        return self._emit("ANALYST_VERDICT", ts, ref_seq=ref_seq, verdict=verdict)

    def session_end(self, ts: str | None = None) -> dict:
        return self._emit("SESSION_END", ts)

    def mfs(self, amount: int, ts: str | None = None) -> dict:
        return self._emit(
            "MFS_CASHOUT", ts, customer=dict(CUSTOMER), account_id="A-1", amount=amount,
            agent_id="AG-1", geo="Dhaka",
        )

    def card(self, amount: int, ts: str | None = None) -> dict:
        return self._emit(
            "CARD_TXN", ts, customer=dict(CUSTOMER), account_id="A-1", amount=amount,
            card_id="CARD-1", entry_mode="ONLINE",
            merchant={"id": "M-1", "category": "GROCERY", "country": "BD"},
        )

    def bill(self, amount: int, ts: str | None = None) -> dict:
        return self._emit(
            "BILL_PAY", ts, customer=dict(CUSTOMER), account_id="A-1", amount=amount,
            biller_category="ELECTRICITY",
        )

    def salary(self, amount: int, ts: str | None = None, account: str = "A-1") -> dict:
        return self._emit(
            "SALARY_CREDIT", ts, customer=dict(CUSTOMER), account_id=account, amount=amount, source="ACME",
        )

    def remittance(self, amount: int, ts: str | None = None) -> dict:
        return self._emit(
            "REMITTANCE_IN", ts, customer=dict(CUSTOMER), account_id="A-1", amount=amount,
            source_country="AE",
        )


def start(book: Book, **kwargs) -> dict:
    status, body = send(book.session_start(**kwargs))
    assert status == 200 and body.get("decision") == "ACK", (status, body)
    return body


def expect(status: int, body: dict, decision: str, reasons: list[str], matched: list[str],
           actions: list | None = None, balance: int | None = None, facts: dict | None = None,
           money: bool = True) -> None:
    assert status == 200, body
    assert body.get("decision") == decision, body
    assert body.get("reason_codes") == reasons, body
    assert body.get("matched_rules") == matched, body
    if actions is not None:
        assert body.get("actions") == actions, body
    if balance is not None:
        assert body.get("balance_after") == balance, body
    if facts is not None:
        assert body.get("facts") == facts, body.get("facts")
    if money:
        explanation = body.get("explanation")
        assert isinstance(explanation, str) and explanation.strip(), body


def expect_ack(status: int, body: dict) -> None:
    assert status == 200, body
    assert body.get("decision") == "ACK", body
    assert body.get("reason_codes") == ["NONE"], body
    assert body.get("matched_rules") == [], body
    assert body.get("actions") == [], body
    assert body.get("balance_after") is None, body


def expect_error(status: int, body: dict, code: int, error: str) -> None:
    assert status == code, body
    assert body == {"error": error}, body


def _oneline(exc: BaseException) -> str:
    text = " ".join(str(exc).split())
    return text[:140] if text else type(exc).__name__


def track(fn):
    """Record PASS/FAIL for the end-of-suite table. The test id is the function suffix."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        tid = fn.__name__.removeprefix("test_")
        try:
            fn(*args, **kwargs)
        except BaseException as exc:
            kind = type(exc).__name__
            if kind == "XFailed":
                _ROWS.append((tid, "XFAIL", _oneline(exc) or "undocumented"))
            elif kind == "Skipped":
                _ROWS.append((tid, "SKIP", _oneline(exc)))
            elif isinstance(exc, Exception):
                _ROWS.append((tid, "FAIL", _oneline(exc)))
            else:
                raise
            raise
        else:
            note = ((fn.__doc__ or "").strip().splitlines() or [""])[0][:110]
            _ROWS.append((tid, "PASS", note))

    return wrapper


@pytest.fixture(scope="session", autouse=True)
def _fraud_table(request):
    yield
    reporter = request.config.pluginmanager.get_plugin("terminalreporter")
    lines = ["", "test   | result | note", "-------|--------|-----"]
    lines.extend(f"{tid:<6} | {result:<6} | {note}" for tid, result, note in _ROWS)
    block = "\n".join(lines)
    if reporter is not None:
        reporter.write_sep("-", "fraud suite")
        reporter.write_line(block)
    else:
        print(block)


# ---------------------------------------------------------------------------
# N0
# ---------------------------------------------------------------------------

def _night0_path() -> Path:
    env = os.environ.get("NIGHT0")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[1] / "problem_set" / "Night_Watch_Night_0.json"


def _same_body(got: dict, expected: dict) -> None:
    left = {k: v for k, v in got.items() if k != "explanation"}
    right = {k: v for k, v in expected.items() if k != "explanation"}
    assert left == right, (left, right)


@track
def test_N0(http):
    """Problem Statement §6 and §8.2; Rule Language §1.7 Night 0 (P-03)."""
    path = _night0_path()
    night = json.loads(path.read_text(encoding="utf-8"))
    ooo = next(wave["order"] for wave in night["waves"] if wave["kind"] == "ooo")
    ooo_set = set(ooo)
    fired = False
    by_seq = {d["event"]["seq"]: d for d in night["deliveries"]}

    def check_delivery(delivery: dict, status: int, body: dict) -> None:
        assert status == delivery["status"], (delivery["event"]["seq"], status, body)
        _same_body(body, delivery["body"])
        if "balance_after" in delivery["body"]:
            assert isinstance(body.get("explanation"), str) and body["explanation"].strip()

    def fire_ooo() -> None:
        results: dict[int, tuple[int, dict]] = {}

        def run(seq: int, delay: float) -> None:
            if delay:
                time.sleep(delay)
            results[seq] = send(by_seq[seq]["event"])

        # Wave order says seq 4, then seq 3 about 30 ms later, overlapping.
        first = threading.Thread(target=run, args=(ooo[0], 0.0))
        second = threading.Thread(target=run, args=(ooo[1], 0.03))
        first.start()
        second.start()
        first.join(8)
        second.join(8)
        assert not first.is_alive() and not second.is_alive(), "ooo wave did not finish"
        for seq in ooo:
            check_delivery(by_seq[seq], *results[seq])

    for delivery in night["deliveries"]:
        seq = delivery["event"]["seq"]
        if seq in ooo_set:
            if not fired:
                fire_ooo()
                fired = True
            continue
        check_delivery(delivery, *send(delivery["event"]))

    held = by_seq[6]["body"]
    assert held["decision"] == "HOLD"
    assert held["reason_codes"] == ["ACCOUNT_TAKEOVER"]
    assert held["matched_rules"] == ["R-ATO-03"]
    assert held["actions"] == []
    assert held["balance_after"] == 65000
    assert held["facts"] == r2_facts(15, True, 0, 2)


# ---------------------------------------------------------------------------
# Fraud rules on R-2
# ---------------------------------------------------------------------------

def _open(hold_cap: int = 5, gap_ms: int = 60_000, accounts=None, rules=None, balance: int = 80_000,
          ts: str | None = None) -> Book:
    book = Book(rules=rules if rules is not None else R2_RULES, hold_cap=hold_cap, gap_ms=gap_ms,
                accounts=accounts, balance=balance)
    status, body = send(book.session_start(ts=ts))
    assert status == 200 and body.get("decision") == "ACK", (status, body)
    return book


@track
def test_F1(http):
    """Problem Statement §10.2 step 4 and §10.5; Rule Language stop flag on R-ATO-02."""
    book = _open()
    # Two failed logins so R-ATO-03 would also match if the stop flag were ignored.
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:00:00+06:00")))
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:01:00+06:00")))
    expect_ack(*send(book.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    status, body = send(book.transfer(50_000, ts="2026-12-10T23:15:00+06:00"))
    expect(
        status, body, "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-02"],
        actions=FREEZE_A1, balance=80_000,
        facts=r2_facts(10, True, 0, 2),
    )
    assert "R-ATO-03" not in body["matched_rules"]


@track
def test_F2(http):
    """Rule Language §1.4 gte boundary: 49999 is below 50000, 50000 matches."""
    low = _open()
    expect_ack(*send(low.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    status, body = send(low.transfer(49_999, ts="2026-12-10T23:10:00+06:00"))
    expect(
        status, body, "APPROVE", ["NONE"], [], actions=[], balance=80_000 - 49_999,
        facts=r2_facts(5, True, 0, 0),
    )
    assert "R-ATO-02" not in body["matched_rules"]

    high = _open()
    expect_ack(*send(high.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    status, body = send(high.transfer(50_000, ts="2026-12-10T23:10:00+06:00"))
    expect(
        status, body, "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-02"],
        actions=FREEZE_A1, balance=80_000, facts=r2_facts(5, True, 0, 0),
    )


@track
def test_F3(http):
    """Rule Language §1.6 item 4: window [t-W, t], both ends included."""
    def run(gap_s: int) -> tuple[int, dict]:
        book = _open()
        t0 = datetime(2026, 12, 10, 23, 0, tzinfo=TZ)
        second = t0 + timedelta(seconds=gap_s)
        sim = second - timedelta(minutes=5)
        expect(*send(book.transfer(100, _fmt(t0), first_seen="2026-12-01")),
               "APPROVE", ["NONE"], [], actions=[], balance=79_900, facts=r2_facts(None, False, 0, 0))
        expect_ack(*send(book.sim_swap(_fmt(sim))))
        return send(book.transfer(100, _fmt(second)))

    status, body = run(600)
    expect(
        status, body, "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-02"],
        actions=FREEZE_A1, balance=79_900, facts=r2_facts(5, True, 1, 0),
    )
    status, body = run(601)
    expect(
        status, body, "APPROVE", ["NONE"], [], actions=[], balance=79_800,
        facts=r2_facts(5, True, 0, 0),
    )
    assert "R-ATO-02" not in body["matched_rules"]


@track
def test_F4(http):
    """Rule Language §1.6: minutes since a SIM swap are floored; a missing fact does not match."""
    def scene(sim: str | None, transfer: str, mins) -> tuple[int, dict]:
        book = _open()
        if sim is not None:
            expect_ack(*send(book.sim_swap(sim)))
        return send(book.transfer(50_000, transfer))

    status, body = scene("2026-12-10T23:05:00+06:00", "2026-12-11T00:05:59+06:00", 60)
    expect(
        status, body, "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-02"],
        actions=FREEZE_A1, balance=80_000, facts=r2_facts(60, True, 0, 0),
    )
    status, body = scene("2026-12-10T23:05:00+06:00", "2026-12-11T00:06:00+06:00", 61)
    expect(
        status, body, "APPROVE", ["NONE"], [], actions=[], balance=30_000,
        facts=r2_facts(61, True, 0, 0),
    )
    status, body = scene(None, "2026-12-10T23:10:00+06:00", None)
    expect(
        status, body, "APPROVE", ["NONE"], [], actions=[], balance=30_000,
        facts=r2_facts(None, True, 0, 0),
    )


@track
def test_F5(http):
    """Rule Language §1.5: first_seen set means the payee is not new, so R-ATO-02 does not match."""
    book = _open()
    expect_ack(*send(book.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    status, body = send(book.transfer(50_000, ts="2026-12-10T23:10:00+06:00", first_seen="2026-12-01"))
    expect(
        status, body, "APPROVE", ["NONE"], [], actions=[], balance=30_000,
        facts=r2_facts(5, False, 0, 0),
    )
    assert "R-ATO-02" not in body["matched_rules"]


@track
def test_F6(http):
    """Problem Statement §10.2 step 2 and §10.5; §10.1 money in is credited to a frozen account."""
    book = _open()
    expect_ack(*send(book.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    expect(
        *send(book.transfer(50_000, ts="2026-12-10T23:10:00+06:00")),
        "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-02"], actions=FREEZE_A1, balance=80_000,
        facts=r2_facts(5, True, 0, 0),
    )
    expect(
        *send(book.transfer(100, ts="2026-12-10T23:11:00+06:00")),
        "DECLINE", ["ACCOUNT_FROZEN"], [], actions=[], balance=80_000,
    )
    status, body = send(book.salary(1000, ts="2026-12-10T23:12:00+06:00"))
    expect(status, body, "APPROVE", ["NONE"], [], actions=[], balance=81_000)
    assert "facts" not in body or body["facts"] in ({}, None)
    expect(
        *send(book.bill(100, ts="2026-12-10T23:13:00+06:00")),
        "DECLINE", ["ACCOUNT_FROZEN"], [], actions=[], balance=81_000,
    )


@track
def test_F7(http):
    """Problem Statement §10.2 step 3: funds are checked before the rule engine."""
    book = _open()
    expect_ack(*send(book.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    # 80001 would also satisfy R-ATO-02, but the funds check must win.
    expect(
        *send(book.transfer(80_001, ts="2026-12-10T23:10:00+06:00")),
        "DECLINE", ["INSUFFICIENT_FUNDS"], [], actions=[], balance=80_000,
    )
    # The declined 80001 transfer is still history, so it counts inside the 10-minute window.
    expect(
        *send(book.transfer(80_000, ts="2026-12-10T23:11:00+06:00")),
        "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-02"], actions=FREEZE_A1, balance=80_000,
        facts=r2_facts(6, True, 1, 0),
    )


@track
def test_F8(http):
    """Problem Statement §10.1: a HOLD reserves the amount and lowers the available balance."""
    book = _open()
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:00:00+06:00")))
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:01:00+06:00")))
    expect_ack(*send(book.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    expect(
        *send(book.transfer(15_000, ts="2026-12-10T23:10:00+06:00")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=65_000,
        facts=r2_facts(5, True, 0, 2),
    )
    expect(
        *send(book.transfer(70_000, ts="2026-12-10T23:12:00+06:00")),
        "DECLINE", ["INSUFFICIENT_FUNDS"], [], actions=[], balance=65_000,
    )
    # The held transfer is already in history, inside this 10-minute window.
    expect(
        *send(book.transfer(65_000, ts="2026-12-10T23:14:00+06:00")),
        "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-02"], actions=FREEZE_A1, balance=65_000,
        facts=r2_facts(9, True, 2, 2),
    )


@track
def test_F9(http):
    """Rule Language §1.6: failed_logins_45m counts [t-45min, t]; R-ATO-03 also needs the SIM swap."""
    def play(steps: list[tuple[str, str]], transfer: str) -> tuple[int, dict]:
        first = min([transfer, *(ts for ts, _ in steps)])
        opened = datetime.fromisoformat(first) - timedelta(minutes=1)
        book = _open(ts=_fmt(opened))
        for ts, kind in sorted(steps):
            event = book.login_fail(ts) if kind == "login" else book.sim_swap(ts)
            expect_ack(*send(event))
        return send(book.transfer(1000, transfer))

    at = "2026-12-10T23:10:00+06:00"
    # One failure inside the window is not enough.
    status, body = play([("2026-12-10T23:09:00+06:00", "login"), ("2026-12-10T23:05:00+06:00", "sim")], at)
    expect(status, body, "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts=r2_facts(5, True, 0, 1))

    # t-45min-1s is outside; only the recent failure counts.
    status, body = play([
        ("2026-12-10T22:24:59+06:00", "login"),
        ("2026-12-10T23:09:00+06:00", "login"),
        ("2026-12-10T23:05:00+06:00", "sim"),
    ], at)
    expect(status, body, "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts=r2_facts(5, True, 0, 1))

    # Exactly t-45min is inside, together with a second failure.
    status, body = play([
        ("2026-12-10T22:25:00+06:00", "login"),
        ("2026-12-10T23:09:00+06:00", "login"),
        ("2026-12-10T23:05:00+06:00", "sim"),
    ], at)
    expect(
        status, body, "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=79_000,
        facts=r2_facts(5, True, 0, 2),
    )

    # Two recent failures, but the SIM swap is 61 minutes before the transfer.
    status, body = play([
        ("2026-12-10T22:09:00+06:00", "sim"),
        ("2026-12-10T23:08:00+06:00", "login"),
        ("2026-12-10T23:09:00+06:00", "login"),
    ], at)
    expect(status, body, "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts=r2_facts(61, True, 0, 2))


@track
def test_F10(http):
    """Problem Statement §8.2: non-money events are ACK and carry no balance."""
    book = _open()
    events = [
        book.login_fail(ts="2026-12-10T23:00:00+06:00"),
        book.sim_swap(ts="2026-12-10T23:01:00+06:00"),
        book._emit("DEVICE_CHANGE", "2026-12-10T23:02:00+06:00", customer=dict(CUSTOMER),
                   old_device_id="D-0", new_device_id="D-1"),
        book._emit("PASSWORD_RESET", "2026-12-10T23:03:00+06:00", customer=dict(CUSTOMER),
                   device_id="D-1", method="SMS_OTP"),
        book._emit("BENEFICIARY_ADD", "2026-12-10T23:04:00+06:00", customer=dict(CUSTOMER),
                   beneficiary={"account_id": "X-1", "bank": "Eastern Bank", "name": "Ada"}),
        book.session_end(ts="2026-12-10T23:05:00+06:00"),
    ]
    assert [e["type"] for e in events] == [
        "LOGIN", "SIM_SWAP", "DEVICE_CHANGE", "PASSWORD_RESET", "BENEFICIARY_ADD", "SESSION_END",
    ]
    for event in events:
        expect_ack(*send(event))


@track
def test_F11(http):
    """Problem Statement §10.1: salary and remittance are credited, and the rules are not run."""
    book = _open()
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:00:00+06:00")))
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:01:00+06:00")))
    expect_ack(*send(book.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    status, body = send(book.salary(1000, ts="2026-12-10T23:06:00+06:00"))
    expect(status, body, "APPROVE", ["NONE"], [], actions=[], balance=81_000)
    assert "facts" not in body
    status, body = send(book.remittance(500, ts="2026-12-10T23:07:00+06:00"))
    expect(status, body, "APPROVE", ["NONE"], [], actions=[], balance=81_500)
    assert "facts" not in body


@track
def test_F12(http):
    """Problem Statement §10.1 money-out kinds. f.out_count_10m excludes the current event, so three earlier payments count as 3."""
    book = _open()
    expect(
        *send(book.mfs(100, ts="2026-12-10T23:00:00+06:00")),
        "APPROVE", ["NONE"], [], actions=[], balance=79_900, facts=r2_facts(None, None, 0, 0),
    )
    expect(
        *send(book.card(100, ts="2026-12-10T23:01:00+06:00")),
        "APPROVE", ["NONE"], [], actions=[], balance=79_800, facts=r2_facts(None, None, 1, 0),
    )
    expect(
        *send(book.bill(100, ts="2026-12-10T23:02:00+06:00")),
        "APPROVE", ["NONE"], [], actions=[], balance=79_700, facts=r2_facts(None, None, 2, 0),
    )
    # No SIM swap, so R-ATO-02 does not decline this transfer; it is debited too.
    status, body = send(book.transfer(100, ts="2026-12-10T23:03:00+06:00"))
    expect(
        status, body, "APPROVE", ["NONE"], [], actions=[], balance=79_600,
        facts=r2_facts(None, True, 3, 0),
    )


@track
def test_F13(http):
    """Problem Statement §10.1: an approved INTERNAL transfer credits the receiver; a held one waits for LEGIT."""
    accounts = [
        {"account_id": "A-1", "customer_id": "C-1", "balance": 80_000},
        {"account_id": "A-2", "customer_id": "C-1", "balance": 80_000},
    ]
    book = _open(accounts=accounts)
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:00:00+06:00", rail="INTERNAL", payee="A-2")),
        "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts=r2_facts(None, True, 0, 0),
    )
    # Funds check on A-2 reports the balance after the credit, without applying this debit.
    expect(
        *send(book.transfer(81_001, ts="2026-12-10T23:01:00+06:00", account="A-2")),
        "DECLINE", ["INSUFFICIENT_FUNDS"], [], actions=[], balance=81_000,
    )

    held = _open(accounts=accounts)
    expect_ack(*send(held.login_fail(ts="2026-12-10T23:00:00+06:00")))
    expect_ack(*send(held.login_fail(ts="2026-12-10T23:01:00+06:00")))
    expect_ack(*send(held.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    held_tx = held.transfer(15_000, ts="2026-12-10T23:10:00+06:00", rail="INTERNAL", payee="A-2")
    expect(
        *send(held_tx),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=65_000,
        facts=r2_facts(5, True, 0, 2),
    )
    ref = held_tx["seq"]
    expect(
        *send(held.transfer(80_001, ts="2026-12-10T23:11:00+06:00", account="A-2")),
        "DECLINE", ["INSUFFICIENT_FUNDS"], [], actions=[], balance=80_000,
    )
    expect_ack(*send(held.verdict(ref, "LEGIT", ts="2026-12-10T23:12:00+06:00")))
    expect(
        *send(held.transfer(95_001, ts="2026-12-10T23:13:00+06:00", account="A-2")),
        "DECLINE", ["INSUFFICIENT_FUNDS"], [], actions=[], balance=95_000,
    )


# ---------------------------------------------------------------------------
# Verdicts and capacity
# ---------------------------------------------------------------------------

def _confirmed_rules() -> dict:
    return _rules([_rule("R-CF", 10, _CONFIRMED)])


@track
def test_V1(http):
    """Problem Statement §10.4: FRAUD on a hold returns the reserve and marks the payee."""
    book = _open()
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:00:00+06:00")))
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:01:00+06:00")))
    expect_ack(*send(book.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    expect(
        *send(book.transfer(15_000, ts="2026-12-10T23:10:00+06:00")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=65_000,
    )
    expect_ack(*send(book.verdict(5, "FRAUD", ts="2026-12-10T23:11:00+06:00")))
    expect_ack(*send(book.rules_update(_confirmed_rules(), ts="2026-12-10T23:12:00+06:00")))
    status, body = send(book.transfer(70_000, ts="2026-12-10T23:13:00+06:00"))
    expect(
        status, body, "HOLD", ["NONE"], ["R-CF"], actions=[], balance=10_000,
        facts={"counterparty.confirmed_fraud": True},
    )


@track
def test_V2(http):
    """Problem Statement §10.4: LEGIT keeps the debit, and credits an INTERNAL receiver."""
    book = _open()
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:00:00+06:00")))
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:01:00+06:00")))
    expect_ack(*send(book.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    expect(
        *send(book.transfer(15_000, ts="2026-12-10T23:10:00+06:00", first_seen="2026-12-01")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=65_000,
    )
    expect_ack(*send(book.verdict(5, "LEGIT", ts="2026-12-10T23:11:00+06:00")))
    # Past the 45-minute login window, so R-ATO-03 does not hold again. The reserve stayed debited.
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:47:00+06:00", first_seen="2026-12-01")),
        "APPROVE", ["NONE"], [], actions=[], balance=64_000,
        facts=r2_facts(42, False, 0, 0),
    )

    accounts = [
        {"account_id": "A-1", "customer_id": "C-1", "balance": 80_000},
        {"account_id": "A-2", "customer_id": "C-1", "balance": 80_000},
    ]
    internal = _open(accounts=accounts)
    expect_ack(*send(internal.login_fail(ts="2026-12-10T23:00:00+06:00")))
    expect_ack(*send(internal.login_fail(ts="2026-12-10T23:01:00+06:00")))
    expect_ack(*send(internal.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    expect(
        *send(internal.transfer(15_000, ts="2026-12-10T23:10:00+06:00", rail="INTERNAL", payee="A-2")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=65_000,
    )
    expect_ack(*send(internal.verdict(5, "LEGIT", ts="2026-12-10T23:12:00+06:00")))
    expect(
        *send(internal.transfer(95_001, ts="2026-12-10T23:13:00+06:00", account="A-2")),
        "DECLINE", ["INSUFFICIENT_FUNDS"], [], actions=[], balance=95_000,
    )


@track
def test_V3(http):
    """Problem Statement §10.4: a verdict changes money only for an open HOLD, and only once."""
    book = _open()
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:00:00+06:00")))
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:01:00+06:00")))
    expect_ack(*send(book.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    expect(
        *send(book.transfer(15_000, ts="2026-12-10T23:10:00+06:00", first_seen="2026-12-01")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=65_000,
    )
    expect_ack(*send(book.verdict(5, "FRAUD", ts="2026-12-10T23:11:00+06:00")))
    expect_ack(*send(book.verdict(5, "FRAUD", ts="2026-12-10T23:12:00+06:00")))
    # Refunded once, back to 80000, then this hold reserves 1000. A second FRAUD must not credit 15000 again.
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:13:00+06:00", first_seen="2026-12-01")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=79_000,
        facts=r2_facts(8, False, 1, 2),
    )

    def untouched(build_verdict) -> None:
        night = _open()
        expect(
            *send(night.transfer(1000, ts="2026-12-10T23:00:00+06:00", first_seen="2026-12-01")),
            "APPROVE", ["NONE"], [], actions=[], balance=79_000,
        )
        expect_ack(*send(build_verdict(night)))
        expect(
            *send(night.transfer(1000, ts="2026-12-10T23:05:00+06:00", first_seen="2026-12-01")),
            "APPROVE", ["NONE"], [], actions=[], balance=78_000,
        )

    untouched(lambda n: n.verdict(2, "FRAUD", ts="2026-12-10T23:01:00+06:00"))  # approved transfer
    # Declined transfer: amount above both the balance and the rule, so funds wins and nothing is reserved.
    declined = _open()
    expect(
        *send(declined.transfer(80_001, ts="2026-12-10T23:00:00+06:00")),
        "DECLINE", ["INSUFFICIENT_FUNDS"], [], actions=[], balance=80_000,
    )
    expect_ack(*send(declined.verdict(2, "FRAUD", ts="2026-12-10T23:01:00+06:00")))
    expect(
        *send(declined.transfer(1000, ts="2026-12-10T23:02:00+06:00", first_seen="2026-12-01")),
        "APPROVE", ["NONE"], [], actions=[], balance=79_000,
    )
    # ref_seq never processed, a future seq, and a non-money event.
    other = _open()
    expect_ack(*send(other.login_fail(ts="2026-12-10T23:00:00+06:00")))
    expect_ack(*send(other.verdict(99, "FRAUD", ts="2026-12-10T23:01:00+06:00")))
    expect_ack(*send(other.verdict(50, "LEGIT", ts="2026-12-10T23:02:00+06:00")))
    expect_ack(*send(other.verdict(2, "FRAUD", ts="2026-12-10T23:03:00+06:00")))
    expect(
        *send(other.transfer(1000, ts="2026-12-10T23:04:00+06:00", first_seen="2026-12-01")),
        "APPROVE", ["NONE"], [], actions=[], balance=79_000,
    )


@track
def test_V4(http):
    """Problem Statement §10.4: FRAUD on an approved transfer does not move money, but the payee is confirmed."""
    book = _open()
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:00:00+06:00")),
        "APPROVE", ["NONE"], [], actions=[], balance=79_000,
    )
    expect_ack(*send(book.verdict(2, "FRAUD", ts="2026-12-10T23:01:00+06:00")))
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:02:00+06:00", first_seen="2026-12-01")),
        "APPROVE", ["NONE"], [], actions=[], balance=78_000,
    )
    expect_ack(*send(book.rules_update(_confirmed_rules(), ts="2026-12-10T23:03:00+06:00")))
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:04:00+06:00")),
        "HOLD", ["NONE"], ["R-CF"], actions=[], balance=77_000,
        facts={"counterparty.confirmed_fraud": True},
    )


def _arm_hold(book: Book, logins: list[str], sim: str) -> None:
    steps = [(ts, "login") for ts in logins] + [(sim, "sim")]
    for ts, kind in sorted(steps):
        event = book.login_fail(ts) if kind == "login" else book.sim_swap(ts)
        expect_ack(*send(event))


@track
def test_C1(http):
    """Problem Statement §10.3: one hold per hour, not restored by a verdict, reset on the next hour."""
    book = _open(hold_cap=1)
    _arm_hold(
        book,
        ["2026-12-10T23:09:00+06:00", "2026-12-10T23:09:30+06:00"],
        "2026-12-10T23:05:00+06:00",
    )
    expect(
        *send(book.transfer(5_000, ts="2026-12-10T23:10:00+06:00", first_seen="2026-12-01")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=75_000,
    )
    expect(
        *send(book.transfer(5_000, ts="2026-12-10T23:50:00+06:00", first_seen="2026-12-01")),
        "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-ATO-03"], actions=[], balance=70_000,
        facts=r2_facts(45, False, 0, 2),
    )
    expect_ack(*send(book.verdict(5, "LEGIT", ts="2026-12-10T23:51:00+06:00")))
    # Same hour, after the hold was resolved: capacity does not come back.
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:52:00+06:00")))
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:52:30+06:00")))
    expect(
        *send(book.transfer(5_000, ts="2026-12-10T23:55:00+06:00", first_seen="2026-12-01")),
        "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-ATO-03"], actions=[], balance=65_000,
    )
    expect(
        *send(book.transfer(5_000, ts="2026-12-11T00:05:00+06:00", first_seen="2026-12-01")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=60_000,
    )


@track
def test_C2(http):
    """Problem Statement §10.3: a HOLD converted to APPROVE does not consume a fresh hour's capacity."""
    book = _open(hold_cap=1)
    _arm_hold(
        book,
        ["2026-12-10T23:09:00+06:00", "2026-12-10T23:09:30+06:00"],
        "2026-12-10T23:05:00+06:00",
    )
    expect(
        *send(book.transfer(5_000, ts="2026-12-10T23:10:00+06:00", first_seen="2026-12-01")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=75_000,
    )
    expect(
        *send(book.transfer(5_000, ts="2026-12-10T23:40:00+06:00", first_seen="2026-12-01")),
        "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-ATO-03"], actions=[], balance=70_000,
    )
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:50:00+06:00")))
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:51:00+06:00")))
    expect(
        *send(book.transfer(5_000, ts="2026-12-11T00:05:00+06:00", first_seen="2026-12-01")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=65_000,
    )


# ---------------------------------------------------------------------------
# Rule engine
# ---------------------------------------------------------------------------

def _both_hold(rule_id: str, priority: int, reason_phrase: str) -> dict:
    text = (
        f"If the amount is at least 1, hold it for the analysts {reason_phrase}, "
        "and keep checking the rest."
    )
    return _rule(rule_id, priority, text)


@track
def test_E1(http):
    """Problem Statement §1.2 / Rule Language §1.2: lower priority first, then id ascending."""
    tie = _open(rules=_rules([
        _both_hold("R-M", 10, "as mule activity"),
        _both_hold("R-A", 10, "as card testing"),
    ]))
    status, body = send(tie.transfer(1000, ts="2026-12-10T23:00:00+06:00"))
    expect(status, body, "HOLD", ["CARD_TESTING", "MULE_ACTIVITY"], ["R-A", "R-M"], actions=[], balance=79_000)

    ordered = _open(rules=_rules([
        _both_hold("R-A", 30, "as card testing"),
        _both_hold("R-Z", 10, "as mule activity"),
    ]))
    status, body = send(ordered.transfer(1000, ts="2026-12-10T23:00:00+06:00"))
    expect(status, body, "HOLD", ["MULE_ACTIVITY", "CARD_TESTING"], ["R-Z", "R-A"], actions=[], balance=79_000)


@track
def test_E2(http):
    """Rule Language §1.2: enabled false skips the rule and its facts are not echoed."""
    rules = _rules([
        _rule("R-OFF", 10, "If the account balance is 1 or more, decline it as card testing, "
              "and don't check any further rules.", enabled=False),
        _rule("R-ON", 20, "If it's a transfer to a payee they have never paid before, "
              "hold it for the analysts as mule activity, and keep checking the rest."),
    ])
    book = _open(rules=rules)
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:00:00+06:00")),
        "HOLD", ["MULE_ACTIVITY"], ["R-ON"], actions=[], balance=79_000,
        facts={"counterparty.is_new": True},
    )


@track
def test_E3(http):
    """Rule Language §1.2: stop ends evaluation only when that rule matches."""
    rules = _rules([
        _rule("R-STOP", 10, "If the amount is at least 1, decline it as card testing, "
              "and don't check any further rules."),
        _rule("R-LATER", 20, "If the amount is at least 1, hold it for the analysts as mule activity, "
              "and keep checking the rest."),
    ])
    book = _open(rules=rules)
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:00:00+06:00")),
        "DECLINE", ["CARD_TESTING"], ["R-STOP"], actions=[], balance=80_000,
    )

    quiet = _rules([
        _rule("R-STOP", 10, "If the amount is more than 999999, decline it as card testing, "
              "and don't check any further rules."),
        _rule("R-LATER", 20, "If the amount is at least 1, hold it for the analysts as mule activity, "
              "and keep checking the rest."),
    ])
    book = _open(rules=quiet)
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:00:00+06:00")),
        "HOLD", ["MULE_ACTIVITY"], ["R-LATER"], actions=[], balance=79_000,
    )


@track
def test_E4(http):
    """Rule Language §1.2: the ruleset default is used when no rule matches."""
    rules = _rules([
        _rule("R-MISS", 10, "If the amount is more than 999999, decline it as card testing, "
              "and keep checking the rest."),
    ])
    book = _open(rules=rules)
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:00:00+06:00")),
        "APPROVE", ["NONE"], [], actions=[], balance=79_000,
    )


@track
def test_E5(http):
    """Rule Language §1.6 and §1.8: an undefined window is not a 422 and is not echoed in facts."""
    book = _open(rules=_rules([_rule("R-UNK", 10, _UNDEF_12)]))
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:00:00+06:00")))
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:01:00+06:00")))
    status, body = send(book.transfer(1000, ts="2026-12-10T23:02:00+06:00"))
    assert status == 200, body
    expect(status, body, "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts={})
    assert "x.undefined" not in body.get("facts", {})
    assert not any("12" in key for key in body.get("facts", {}))


@track
def test_E6(http):
    """Rule Language §1.4: a missing fact makes the leaf false, so NOT of it is true; neq and not_in stay false."""
    book = _open(rules=_rules([_rule("R-NOT", 10, _NOT_SIM)]))
    status, body = send(book.transfer(1000, ts="2026-12-10T23:00:00+06:00"))
    expect(
        status, body, "APPROVE", ["NONE"], ["R-NOT"], actions=[], balance=79_000,
        facts={"f.mins_since_sim_swap": None},
    )

    neq = _open(rules=_rules([_rule("R-NEQ", 10, _NEQ_MEMO)]))
    status, body = send(neq.transfer(1000, ts="2026-12-10T23:00:00+06:00"))
    expect(status, body, "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts={})

    not_in = _open(rules=_rules([_rule("R-OUT", 10, _NOT_IN_MEMO)]))
    status, body = send(not_in.transfer(1000, ts="2026-12-10T23:00:00+06:00"))
    expect(status, body, "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts={})


@track
def test_E7(http):
    """Rule Language §1.4: true is not the number 1, so the leaf never matches a new payee."""
    book = _open(rules=_rules([_rule("R-NUM", 10, _NUMBER_ONE)]))
    status, body = send(book.transfer(1000, ts="2026-12-10T23:00:00+06:00"))
    expect(
        status, body, "APPROVE", ["NONE"], [], actions=[], balance=79_000,
        facts={"counterparty.is_new": True},
    )


@track
def test_E8(http):
    """Rule Language §1.6: a feature read after RULES_UPDATE still sees earlier events. §10 decisions stay stored."""
    book = _open(rules=_rules([]))
    first = book.login_fail(ts="2026-12-10T23:00:00+06:00")
    status, body = send(first)
    expect_ack(status, body)
    expect_ack(*send(book.login_fail(ts="2026-12-10T23:01:00+06:00")))
    expect_ack(*send(book.rules_update(R2_RULES, ts="2026-12-10T23:02:00+06:00")))
    expect_ack(*send(book.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:10:00+06:00")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=79_000,
        facts=r2_facts(5, True, 0, 2),
    )
    # The login's ACK is unchanged after the ruleset that reads it arrived.
    again_status, again_body = send(first)
    assert (again_status, {k: v for k, v in again_body.items() if k != "explanation"}) == (
        status, {k: v for k, v in body.items() if k != "explanation"},
    )


@track
def test_E9(http, monkeypatch):
    """Rule Language §1.8: a failed compile is 422; start keeps the default, update keeps the previous ruleset."""
    if os.environ.get("BASE_URL"):
        pytest.skip("forcing a compile failure needs the in-process compiler")

    async def _boom(text: str) -> dict:
        raise RuntimeError(f"forced failure for {text!r}")

    monkeypatch.setattr("app.compiler.llm.compile_rule", _boom)
    bad = _rules([_rule("R-BAD", 10, "this sentence has no decision word at all")])

    book = Book(rules=bad, gap_ms=60_000)
    status, body = send(book.session_start())
    expect_error(status, body, 422, "COMPILATION_FAILED")
    status, body = send(book.transfer(1000, ts="2026-12-10T23:00:00+06:00"))
    expect(status, body, "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts={})

    live = _open()
    expect_ack(*send(live.login_fail(ts="2026-12-10T23:00:00+06:00")))
    expect_ack(*send(live.login_fail(ts="2026-12-10T23:01:00+06:00")))
    expect_ack(*send(live.sim_swap(ts="2026-12-10T23:05:00+06:00")))
    status, body = send(live.rules_update(bad, ts="2026-12-10T23:06:00+06:00"))
    expect_error(status, body, 422, "COMPILATION_FAILED")
    expect(
        *send(live.transfer(1000, ts="2026-12-10T23:10:00+06:00")),
        "HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], actions=[], balance=79_000,
        facts=r2_facts(5, True, 0, 2),
    )


@track
def test_E10(http):
    """Rule Language §1.2: several non-stop matches at once. The final decision is not specified."""
    rules = _rules([
        _rule("R-HOLD", 10, "If the amount is at least 1, hold it for the analysts as card testing, "
              "and keep checking the rest."),
        _rule("R-DEC", 20, "If the amount is at least 1, decline it as mule activity, "
              "and keep checking the rest."),
    ])
    book = _open(rules=rules)
    status, body = send(book.transfer(1000, ts="2026-12-10T23:00:00+06:00"))
    assert status == 200, body
    observed = (
        f"decision={body.get('decision')} reason_codes={body.get('reason_codes')} "
        f"matched_rules={body.get('matched_rules')}"
    )
    print(observed)
    pytest.xfail("undocumented: " + observed)


# ---------------------------------------------------------------------------
# Idempotency, ordering, concurrency
# ---------------------------------------------------------------------------

@track
def test_I1(http):
    """Problem Statement §8.4: a duplicate seq replays the stored body and does not debit again."""
    book = _open(rules=_rules([]))
    original = book.transfer(1000, ts="2026-12-10T23:00:00+06:00", first_seen="2026-12-01")
    status, body = send(original)
    expect(status, body, "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts={})
    expect_ack(*send(book.rules_update(R2_RULES, ts="2026-12-10T23:01:00+06:00")))
    dup_status, dup_body = send(original)
    assert (dup_status, dup_body) == (status, body)
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:10:00+06:00", first_seen="2026-12-01")),
        "APPROVE", ["NONE"], [], actions=[], balance=78_000,
    )


@track
def test_I2(http):
    """Problem Statement §8.4: the same seq with a different payload is PAYLOAD_MISMATCH."""
    book = _open(rules=_rules([]))
    original = book.transfer(1000, ts="2026-12-10T23:00:00+06:00", first_seen="2026-12-01")
    expect(*send(original), "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts={})
    changed = dict(original)
    changed["amount"] = 2000
    expect_error(*send(changed), 409, "PAYLOAD_MISMATCH")
    expect(
        *send(book.transfer(1000, ts="2026-12-10T23:05:00+06:00", first_seen="2026-12-01")),
        "APPROVE", ["NONE"], [], actions=[], balance=78_000, facts={},
    )


@track
def test_I3(http):
    """Problem Statement §6: a later seq waits, and balance_after follows seq order."""
    book = _open(rules=_rules([]), gap_ms=60_000)
    # _open already sent seq 1. Build seq 2 and seq 3, then send 3 first.
    first = book.transfer(1000, ts="2026-12-10T23:01:00+06:00", first_seen="2026-12-01")
    second = book.transfer(1000, ts="2026-12-10T23:02:00+06:00", first_seen="2026-12-01")
    assert first["seq"] + 1 == second["seq"]
    box: dict[int, tuple[int, dict]] = {}

    def run(event: dict) -> None:
        box[event["seq"]] = send(event)

    late = threading.Thread(target=run, args=(second,))
    late.start()
    time.sleep(0.1)
    run(first)
    late.join(8)
    assert not late.is_alive(), "out-of-order request did not finish"
    expect(*box[first["seq"]], "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts={})
    expect(*box[second["seq"]], "APPROVE", ["NONE"], [], actions=[], balance=78_000, facts={})


@track
def test_I4(http):
    """Problem Statement §6: a missing seq is given up after the gap; a late copy is STALE_SEQ."""
    book = Book(rules=_rules([]), gap_ms=1500)
    start(book)
    missing = book.transfer(1000, ts="2026-12-10T23:01:00+06:00", first_seen="2026-12-01")
    early = book.transfer(1000, ts="2026-12-10T23:02:00+06:00", first_seen="2026-12-01")
    box: dict[str, tuple[int, dict]] = {}

    def run() -> None:
        box["out"] = send(early)

    began = time.perf_counter()
    worker = threading.Thread(target=run)
    worker.start()
    worker.join(8)
    elapsed = time.perf_counter() - began
    assert not worker.is_alive(), "gap wait exceeded 8s"
    assert elapsed < 8, f"answered after {elapsed:.2f}s"
    expect(*box["out"], "APPROVE", ["NONE"], [], actions=[], balance=79_000, facts={})
    remain = 4.0 - (time.perf_counter() - began)
    if remain > 0:
        time.sleep(remain)
    expect_error(*send(missing), 409, "STALE_SEQ")


@track
def test_I5(http):
    """Problem Statement §8.4: an invalid event is 400, changes nothing, and does not consume its seq."""
    book = _open(rules=_rules([]))
    cases = [
        ("amount", -5, "INVALID_FIELD"),
        ("amount", "100", "INVALID_FIELD"),
        ("rail", "SWIFT", "INVALID_FIELD"),
        ("counterparty", None, "MISSING_FIELD"),
    ]
    balance = 80_000
    for field, bad, code in cases:
        event = book.transfer(100, ts=None, first_seen="2026-12-01")
        if field == "counterparty":
            event.pop("counterparty")
        else:
            event[field] = bad
        expect_error(*send(event), 400, code)
        fixed = book.transfer(100, ts=None, first_seen="2026-12-01")
        fixed["seq"] = event["seq"]
        fixed["ts"] = event["ts"]
        fixed["received_at"] = event["received_at"]
        # transfer() already consumed a seq number; put the counter back so the next case continues.
        book.seq = event["seq"]
        balance -= 100
        expect(*send(fixed), "APPROVE", ["NONE"], [], actions=[], balance=balance, facts={})


@track
def test_K1(http):
    """Problem Statement §10.1: concurrent debits on one account cannot overspend."""
    book = _open(rules=_rules([]), gap_ms=60_000)
    events = []
    moment = datetime(2026, 12, 10, 23, 0, tzinfo=TZ)
    for i in range(30):
        events.append(book.transfer(
            5_000, _fmt(moment + timedelta(seconds=i)), first_seen="2026-12-01",
        ))
    box: dict[int, tuple[int, dict]] = {}
    lock = threading.Lock()

    def run(event: dict) -> None:
        result = send(event)
        with lock:
            box[event["seq"]] = result

    threads = [threading.Thread(target=run, args=(event,)) for event in events]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert not any(thread.is_alive() for thread in threads), "a concurrent transfer did not finish"
    assert len(box) == 30
    ordered = [box[event["seq"]] for event in events]
    approved = [body for status, body in ordered if body.get("decision") == "APPROVE"]
    refused = [body for status, body in ordered if body.get("reason_codes") == ["INSUFFICIENT_FUNDS"]]
    assert len(approved) == 16, [body.get("decision") for _, body in ordered]
    assert len(refused) == 14
    balances = [body["balance_after"] for _, body in ordered]
    assert all(value >= 0 for value in balances)
    assert balances == [80_000 - 5_000 * (i + 1) for i in range(16)] + [0] * 14
    for status, body in ordered:
        assert status == 200
        assert isinstance(body.get("explanation"), str) and body["explanation"].strip()


@track
def test_K2(http):
    """Problem Statement §6: nights are isolated. A freeze or debit in one session does not touch another."""
    results: dict[int, tuple[int, dict]] = {}

    def run(index: int) -> None:
        book = _open()
        if index == 0:
            expect_ack(*send(book.sim_swap(ts="2026-12-10T23:05:00+06:00")))
            results[index] = send(book.transfer(50_000, ts="2026-12-10T23:10:00+06:00"))
        else:
            results[index] = send(book.transfer(1000, ts="2026-12-10T23:10:00+06:00", first_seen="2026-12-01"))

    threads = [threading.Thread(target=run, args=(i,)) for i in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert not any(thread.is_alive() for thread in threads), "a session did not finish"
    expect(
        *results[0], "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-02"],
        actions=FREEZE_A1, balance=80_000, facts=r2_facts(5, True, 0, 0),
    )
    for index in range(1, 5):
        expect(
            *results[index], "APPROVE", ["NONE"], [], actions=[], balance=79_000,
            facts=r2_facts(None, False, 0, 0),
        )
