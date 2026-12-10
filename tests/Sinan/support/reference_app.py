"""Reference service: validation, per-night ordering, gap timeout and idempotency around the oracle.

It exists so the test-suite can be checked against an independent model of the spec:

    uv run pytest --target reference

`compile_rule_text` is a placeholder the tests replace with the fake compiler.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import re
from datetime import date, datetime

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from support import oracle

app = FastAPI(title="Night Watch reference model")


def compile_rule_text(text: str) -> dict:  # replaced by the tests
    raise RuntimeError("the reference app has no compiler of its own")


# --------------------------------------------------------------------------- validation
SEGMENTS = {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}
AGE_BANDS = {"18-25", "26-35", "36-45", "46-59", "60+"}
RAILS = {"NPSB", "BEFTN", "RTGS", "INTERNAL"}
ENTRY_MODES = {"ONLINE", "POS"}
VERDICTS = {"FRAUD", "LEGIT"}

CUSTOMER = {"id": "str", "segment": SEGMENTS, "age_band": AGE_BANDS, "account_age_days": "nonneg",
            "last_active_days": "nonneg", "avg_monthly_out": "nonneg", "home_geo": "str"}
MONEY_BASE = {"customer": CUSTOMER, "account_id": "str", "amount": "pos"}
# "~x": optional and nullable; "?x": key required but may be null
SCHEMAS: dict[str, dict] = {
    "ANALYST_VERDICT": {"ref_seq": "pos", "verdict": VERDICTS},
    "BENEFICIARY_ADD": {"customer": CUSTOMER, "beneficiary": {"account_id": "str", "bank": "str", "name": "str"}},
    "BILL_PAY": {**MONEY_BASE, "biller_category": "str"},
    "CARD_TXN": {**MONEY_BASE, "card_id": "str", "merchant": {"id": "str", "category": "str", "country": "str"},
                 "entry_mode": ENTRY_MODES},
    "DEVICE_CHANGE": {"customer": CUSTOMER, "old_device_id": "str", "new_device_id": "str"},
    "LOGIN": {"customer": CUSTOMER, "device_id": "str", "geo": "str", "success": "bool"},
    "MFS_CASHOUT": {**MONEY_BASE, "agent_id": "str", "geo": "str", "memo": "~str"},
    "PASSWORD_RESET": {"customer": CUSTOMER, "device_id": "str", "method": "str"},
    "REMITTANCE_IN": {**MONEY_BASE, "source_country": "str"},
    "RULES_UPDATE": {"rules": "obj"},
    "SALARY_CREDIT": {**MONEY_BASE, "source": "str"},
    "SESSION_END": {},
    "SESSION_START": {"config": {"night_start": "ts", "night_end": "ts", "hold_capacity_per_hour": "nonneg",
                                 "gap_timeout_ms": "nonneg", "accounts": "accounts", "rules": "obj"}},
    "SIM_SWAP": {"customer": CUSTOMER},
    "TRANSFER": {**MONEY_BASE, "rail": RAILS, "device_id": "str", "geo": "str",
                 "counterparty": {"account_id": "str", "bank": "str", "name": "str", "first_seen": "?date"},
                 "memo": "~str"},
}
ENVELOPE = {"session_id": "str", "seq": "pos", "ts": "ts", "received_at": "ts"}
_TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _valid_ts(v: str) -> bool:
    if not _TS.fullmatch(v):
        return False
    try:
        datetime.strptime(v, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return False
    return True


def _valid_date(v: str) -> bool:
    if not _DATE.fullmatch(v):
        return False
    try:
        date.fromisoformat(v)
    except ValueError:
        return False
    return True


def _ok(kind, v) -> bool:
    if isinstance(kind, set):
        return isinstance(v, str) and v in kind
    return {
        "str": lambda: isinstance(v, str),
        "pos": lambda: oracle.is_num(v) and v > 0,
        "nonneg": lambda: oracle.is_num(v) and v >= 0,
        "bool": lambda: isinstance(v, bool),
        "ts": lambda: isinstance(v, str) and _valid_ts(v),
        "date": lambda: isinstance(v, str) and _valid_date(v),
        "obj": lambda: isinstance(v, dict),
        "accounts": lambda: isinstance(v, list) and all(
            isinstance(a, dict) and isinstance(a.get("account_id"), str) and isinstance(a.get("customer_id"), str)
            and oracle.is_num(a.get("balance")) and a["balance"] >= 0 for a in v),
    }[kind]()


def _validate(obj: dict, schema: dict) -> str | None:
    for key, kind in schema.items():
        if isinstance(kind, str) and kind[0] in "~?":
            mode, kind = kind[0], kind[1:]
            if key not in obj:
                if mode == "~":
                    continue
                return "MISSING_FIELD"
            if obj[key] is None:
                continue
        elif obj.get(key) is None:
            return "MISSING_FIELD"
        v = obj[key]
        if isinstance(kind, dict):
            if not isinstance(v, dict):
                return "INVALID_FIELD"
            err = _validate(v, kind)
            if err:
                return err
        elif not _ok(kind, v):
            return "INVALID_FIELD"
    return None


def validate(ev) -> str | None:
    if not isinstance(ev, dict):
        return "MALFORMED_JSON"
    if ev.get("type") is None:
        return "MISSING_FIELD"
    if not isinstance(ev["type"], str) or ev["type"] not in SCHEMAS:
        return "UNKNOWN_TYPE"  # AMBIGUOUS for a non-string type
    return _validate(ev, ENVELOPE) or _validate(ev, SCHEMAS[ev["type"]])


def _reject_constant(name: str):
    raise ValueError(f"{name} is not JSON")


# --------------------------------------------------------------------------- nights
def _canon(ev: dict) -> str:
    # AMBIGUOUS: received_at is network metadata; a copy differing only there is a duplicate.
    return json.dumps({k: v for k, v in ev.items() if k != "received_at"}, sort_keys=True, ensure_ascii=False)


class NightState:
    def __init__(self, start: dict):
        loop = asyncio.get_running_loop()
        self.start_canon = _canon(start)
        self.ready: asyncio.Future = loop.create_future()
        self.engine: oracle.Engine | None = None
        self.accounts = {a["account_id"] for a in start["config"]["accounts"]}
        self.gap_s = start["config"]["gap_timeout_ms"] / 1000
        self.results: dict[int, tuple[int, dict, str]] = {}
        self.pending: dict[int, tuple[str, dict, asyncio.Future]] = {}
        self.given_up: set[int] = set()
        self.next_seq = 2
        self.lock = asyncio.Lock()
        self.gap_for: int | None = None


NIGHTS: dict[str, NightState] = {}


async def _compile(ruleset: dict) -> list[dict] | None:
    fn = compile_rule_text  # looked up at call time so the tests can patch it
    enabled = [r for r in ruleset.get("rules", []) if r.get("enabled")]
    try:
        if inspect.iscoroutinefunction(fn):
            outs = await asyncio.gather(*(fn(r["text"]) for r in enabled))
        else:
            outs = await asyncio.gather(*(asyncio.to_thread(fn, r["text"]) for r in enabled))
    except Exception:
        return None
    cache = iter(outs)
    return oracle.compile_ruleset(ruleset, lambda _text: next(cache))


async def _pump(night: NightState) -> None:
    async with night.lock:
        while night.next_seq in night.pending:
            s = night.next_seq
            _, ev, fut = night.pending[s]
            compiled = await _compile(ev["rules"]) if ev["type"] == "RULES_UPDATE" else None
            status, body = night.engine.process(ev, compiled)
            night.results[s] = (status, body, _canon(ev))
            del night.pending[s]
            night.next_seq += 1
            if not fut.done():
                fut.set_result((status, body))
        if night.pending and night.gap_for != night.next_seq:
            night.gap_for = night.next_seq
            asyncio.get_running_loop().create_task(_gap_timer(night, night.next_seq))


async def _gap_timer(night: NightState, s: int) -> None:
    await asyncio.sleep(night.gap_s)
    async with night.lock:
        if night.gap_for == s:
            night.gap_for = None
        if night.next_seq == s and s not in night.pending and night.pending:
            first = min(night.pending)  # give up every missing slot below the first waiting event
            night.given_up.update(range(s, first))
            night.next_seq = first
    await _pump(night)


def _reply(status: int, body: dict) -> JSONResponse:
    return JSONResponse(status_code=status, content=body)


def _err(status: int, code: str) -> JSONResponse:
    return _reply(status, {"error": code})


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/decide")
async def decide(request: Request):
    raw = await request.body()
    try:
        ev = json.loads(raw, parse_constant=_reject_constant)
    except (ValueError, UnicodeDecodeError):
        return _err(400, "MALFORMED_JSON")
    err = validate(ev)
    if err:
        return _err(400, err)
    sid, seq, typ = ev["session_id"], ev["seq"], ev["type"]

    if typ == "SESSION_START":
        night = NIGHTS.get(sid)
        if night is None:
            night = NIGHTS[sid] = NightState(ev)
            compiled = await _compile(ev["config"]["rules"])
            night.engine, (status, body) = oracle.Engine.start(ev, compiled)
            night.results[seq] = (status, body, night.start_canon)
            night.ready.set_result((status, body))
            return _reply(status, body)
        status, body = await asyncio.shield(night.ready)
        if _canon(ev) != night.start_canon:
            return _err(409, "PAYLOAD_MISMATCH")
        return _reply(status, body)

    night = NIGHTS.get(sid)
    if night is None:
        return _err(400, "UNKNOWN_SESSION")
    await asyncio.shield(night.ready)
    if typ in oracle.MONEY:
        if ev["account_id"] not in night.accounts:
            return _err(400, "UNKNOWN_ACCOUNT")
        if typ == "TRANSFER" and ev["rail"] == "INTERNAL" and ev["counterparty"]["account_id"] not in night.accounts:
            return _err(400, "UNKNOWN_ACCOUNT")

    canon = _canon(ev)
    if seq in night.results:
        status, body, c0 = night.results[seq]
        return _err(409, "PAYLOAD_MISMATCH") if canon != c0 else _reply(status, body)
    if seq in night.pending:
        c0, _, fut = night.pending[seq]
        if canon != c0:
            return _err(409, "PAYLOAD_MISMATCH")  # AMBIGUOUS while the original is still held back
        return _reply(*await asyncio.shield(fut))
    if seq in night.given_up or seq < night.next_seq:
        return _err(409, "STALE_SEQ")
    fut = asyncio.get_running_loop().create_future()
    night.pending[seq] = (canon, ev, fut)
    await _pump(night)
    return _reply(*await asyncio.shield(fut))
