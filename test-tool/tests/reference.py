"""A correct in-memory server, plus switchable bugs. No sockets: it exists to test Venom itself."""
import asyncio
import json
import re
import time
import unicodedata
from datetime import date, datetime

import venom.engine as eng
from venom.attacks.validation import CUSTOMER, REQUIRED
from venom.client import Resp
from venom.engine import Night
from venom.keywords import FEATURES, MONEY, TYPES, Feat

TS = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+06:00$")
ENUM = {"rail": {"NPSB", "BEFTN", "RTGS", "INTERNAL"}, "entry_mode": {"ONLINE", "POS"}, "verdict": {"FRAUD", "LEGIT"},
        "customer.segment": {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}, "customer.age_band": {"18-25", "26-35", "36-45", "46-59", "60+"}}
INTS = {"amount", "ref_seq", "customer.account_age_days", "customer.last_active_days", "customer.avg_monthly_out"}
OBJ = {"customer", "counterparty", "merchant", "beneficiary", "rules", "config"}


class Err(Exception):
    pass


def ts_ok(v):
    if not isinstance(v, str) or not TS.match(v): return False
    try: datetime.fromisoformat(v); return True
    except ValueError: return False


def dig(e, p):
    for k in p.split("."):
        if not isinstance(e, dict): raise Err(400, "INVALID_FIELD")
        if e.get(k) is None: raise Err(400, "MISSING_FIELD")
        e = e[k]
    return e


def validate(e):
    isint = lambda v: type(v) is int
    for p in ("session_id", "seq", "type"): dig(e, p)
    if e["type"] not in TYPES: raise Err(400, "UNKNOWN_TYPE")
    for p in ("ts", "received_at"): dig(e, p)
    if not isinstance(e["session_id"], str) or not isint(e["seq"]) or e["seq"] < 1: raise Err(400, "INVALID_FIELD")
    if not ts_ok(e["ts"]) or not ts_ok(e["received_at"]): raise Err(400, "INVALID_FIELD")
    req = list(REQUIRED.get(e["type"], []))
    if "customer" in req: req += [f"customer.{k}" for k in CUSTOMER]
    if e["type"] == "SESSION_START": req = ["config"] + [f"config.{k}" for k in ("night_start", "night_end", "hold_capacity_per_hour", "gap_timeout_ms", "accounts", "rules")]
    for p in req:
        v = dig(e, p)
        if p in OBJ or p == "config.rules": ok = isinstance(v, dict)
        elif p == "config.accounts": ok = isinstance(v, list)
        elif p.startswith("config.night"): ok = ts_ok(v)
        elif p in INTS or p.startswith("config."): ok = isint(v) and (p != "amount" or v > 0)
        elif p == "success": ok = isinstance(v, bool)
        else: ok = isinstance(v, str) and (p not in ENUM or v in ENUM[p])
        if not ok: raise Err(400, "INVALID_FIELD")
    if e["type"] in ("TRANSFER", "MFS_CASHOUT") and not isinstance(e.get("memo"), (str, type(None))): raise Err(400, "INVALID_FIELD")
    if e["type"] == "TRANSFER":
        cp = e["counterparty"]
        if "first_seen" not in cp: raise Err(400, "MISSING_FIELD")
        if cp["first_seen"] is not None:
            try: date.fromisoformat(cp["first_seen"])
            except (ValueError, TypeError): raise Err(400, "INVALID_FIELD")


class Session:
    def __init__(self):
        self.next, self.pending, self.payload, self.fut, self.timer = 1, {}, {}, {}, None


class RefServer:
    def __init__(self, *bugs):
        self.bugs, self.sessions = set(bugs), {}

    async def __aenter__(self): return self
    async def __aexit__(self, *a): pass
    async def health(self): return Resp(200, {"status": "ok"}, "", 1)
    async def request(self, *a): return Resp(404, {}, "", 1)

    async def decide(self, data, timeout=8.0):
        t = time.perf_counter()
        try:
            st, body = await asyncio.wait_for(asyncio.shield(asyncio.ensure_future(self.handle(data))), timeout)
        except asyncio.TimeoutError:
            return Resp(None, None, "", timeout * 1000, "TIMEOUT")
        raw = json.dumps(body)
        return Resp(st, json.loads(raw), raw, (time.perf_counter() - t) * 1000)

    async def handle(self, data):
        try:
            try:
                e = json.loads(data.decode(), parse_constant=lambda c: 1 / 0)
            except (ValueError, RecursionError, ZeroDivisionError): raise Err(400, "MALFORMED_JSON")
            if not isinstance(e, dict): raise Err(400, "MALFORMED_JSON")
            validate({**e, 'amount': 1} if 'accepts_bool' in self.bugs and e.get('amount') is True else e)
            s = self.sessions.get("all" if "shared_sessions" in self.bugs and e["type"] != "SESSION_START" and "all" in self.sessions else e["session_id"])
            if e["type"] == "SESSION_START" and (s is None or "start_resets" in self.bugs):
                s = self.sessions[e["session_id"]] = Session()
                s.night = Night(e["config"]); self.patch(s.night)
                s.payload[1], s.fut[1], s.next = e, asyncio.get_running_loop().create_future(), 2
                s.fut[1].set_result((200, dict(eng.ACK))); s.night.settle(e)
                return s.fut[1].result()
            if s is None: raise Err(400, "UNKNOWN_SESSION")
            if e["type"] in MONEY:
                need = [e["account_id"]] + ([e["counterparty"]["account_id"]] if e.get("rail") == "INTERNAL" else [])
                if any(a not in s.night.bal for a in need): raise Err(400, "UNKNOWN_ACCOUNT")
            q = e["seq"]
            if q in s.payload:
                if s.payload[q] != e:
                    raise Err(409, "PAYLOAD_MISMATCH" if "mismatch_as_dup" not in self.bugs else "STALE_SEQ")
                if "dup_reexecutes" in self.bugs and s.fut[q].done(): return self.process(s, e)
                return await asyncio.shield(s.fut[q])
            if "no_order" in self.bugs:
                s.payload[q], s.fut[q] = e, asyncio.get_running_loop().create_future()
                s.fut[q].set_result(self.process(s, e)); return s.fut[q].result()
            if q < s.next:
                if "late_accepted" in self.bugs: return self.process(s, e)
                raise Err(409, "STALE_SEQ")
            s.payload[q], s.fut[q] = e, asyncio.get_running_loop().create_future()
            s.pending[q] = time.monotonic()
            self.pump(s)
            return await asyncio.shield(s.fut[q])
        except Err as x:
            return x.args[0], {"error": x.args[1]}

    def pump(self, s):
        wait = .3 if "gap_short" in self.bugs else 1.5
        while True:
            while s.next in s.pending:
                s.pending.pop(s.next); q = s.next; s.next += 1
                s.fut[q].set_result(self.process(s, s.payload[q]))
                if "gap_serial" in self.bugs: s.pending = {k: time.monotonic() for k in s.pending}
            if not s.pending: return
            if "gap_forever" in self.bugs: return
            left = min(s.pending.values()) + wait - time.monotonic()
            if left > 0:
                if s.timer: s.timer.cancel()
                s.timer = asyncio.get_running_loop().call_later(left, self.pump, s)
                return
            s.next = min(s.pending)

    def process(self, s, e):
        n = s.night
        x = n.expect(e)
        b = json.loads(json.dumps(x.body))
        B = self.bugs
        if e["type"] in MONEY: b["explanation"] = "because"
        if "hold_not_reserved" in B and b["decision"] == "HOLD": b["balance_after"] += e["amount"]
        if "extra_decline" in B and e["type"] == "MFS_CASHOUT" and e["amount"] >= 10000 and b["decision"] == "APPROVE":
            b.update(decision="DECLINE", balance_after=n.bal[e["account_id"]])
        if "facts_short" in B and "facts" in b: b["facts"] = {k: v for k, v in b["facts"].items() if v is not None}
        n.settle(e, 200, b)
        if "ids_unsorted" in B: b["matched_rules"] = b["matched_rules"][::-1]
        return 200, b

    def patch(self, n):
        B, base = self.bugs, n.fact
        if "window_exclusive" in B:
            n.feature = lambda f, e, o=n.feature: o(Feat(f.agg, f.types, f.key, f.window - 1 / 60, f.field, f.where, f.inc) if f.window else f, e)
        if "inc_ignored" in B:
            n.feature = lambda f, e, o=n.feature: o(Feat(f.agg, f.types, f.key, f.window, f.field, f.where, False), e)
        if "utc_hour" in B:
            n.fact = lambda k, e: (base(k, e) - 6) % 24 if k == "txn.hour" and base(k, e) is not None else base(k, e)
        if "new_is_false_elsewhere" in B:
            n.fact = lambda k, e: False if k == "counterparty.is_new" and e["type"] != "TRANSFER" else base(k, e)
        if "cap_forever" in B:
            n.cap = min(n.cap, 1)
