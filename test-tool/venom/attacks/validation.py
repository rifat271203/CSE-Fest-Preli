"""Every way an event can be wrong. Each bad event has exactly one problem, like the grader's."""
import asyncio
import copy
import json

from ..english import ruleset
from ..night import people
from ..report import VALID
from ..runner import attack

MF, IF, UT, UA = "MISSING_FIELD", "INVALID_FIELD", "UNKNOWN_TYPE", "UNKNOWN_ACCOUNT"
GONE = object()
CUSTOMER = ("id", "segment", "age_band", "account_age_days", "last_active_days", "avg_monthly_out", "home_geo")
REQUIRED = {
    "TRANSFER": ["customer", "account_id", "amount", "rail", "device_id", "geo", "counterparty", "counterparty.account_id", "counterparty.bank", "counterparty.name"],
    "MFS_CASHOUT": ["customer", "account_id", "amount", "agent_id", "geo"],
    "CARD_TXN": ["customer", "account_id", "amount", "card_id", "merchant", "merchant.id", "merchant.category", "merchant.country", "entry_mode"],
    "BILL_PAY": ["customer", "account_id", "amount", "biller_category"],
    "SALARY_CREDIT": ["customer", "account_id", "amount", "source"],
    "REMITTANCE_IN": ["customer", "account_id", "amount", "source_country"],
    "LOGIN": ["customer", "device_id", "geo", "success"],
    "DEVICE_CHANGE": ["customer", "old_device_id", "new_device_id"],
    "SIM_SWAP": ["customer"],
    "PASSWORD_RESET": ["customer", "device_id", "method"],
    "BENEFICIARY_ADD": ["customer", "beneficiary", "beneficiary.account_id", "beneficiary.bank", "beneficiary.name"],
    "ANALYST_VERDICT": ["ref_seq", "verdict"],
    "RULES_UPDATE": ["rules"],
}
BAD = {  # path -> [(value, soft?)]
    "amount": [(0, 0), (-5, 0), (100.5, 0), ("100", 0), (True, 0), ([], 0), (1e3, 1)],
    "rail": [("SWIFT", 0), ("npsb", 0), (1, 0)], "entry_mode": [("CHIP", 0), ("online", 0)],
    "customer": [("C-1", 0), ([], 0)], "customer.segment": [("VIP", 0), ("elderly", 0)], "customer.age_band": [("60", 0), (60, 0)],
    "customer.account_age_days": [("5", 0), (1.5, 0), (True, 0)], "customer.avg_monthly_out": [("0", 0)], "customer.home_geo": [(7, 0)],
    "customer.id": [(113, 0)], "customer.last_active_days": [(-1, 1), (None, 0)],
    "ts": [("yesterday", 0), ("2026-13-45T25:00:00+06:00", 0), (1765382400, 0), ("", 0), ("2026-12-10", 0), ("2026-12-10T23:20:00", 1), ("2026-12-10T17:20:00Z", 1), ("2026-12-10T23:20:00.500+06:00", 1)],
    "received_at": [("soon", 0), (0, 0)], "seq": [("5", 0), (1.5, 0), (0, 0), (-1, 0), (True, 0)], "session_id": [(14, 0)],
    "success": [("false", 0), (0, 0)], "verdict": [("MAYBE", 0), ("fraud", 0)], "ref_seq": [("3", 0), (2.5, 0), (True, 0)],
    "counterparty": [("X-1", 0)], "counterparty.first_seen": [("last year", 0), (20261001, 0), (False, 0), ("2026-02-30", 0)], "counterparty.account_id": [(5, 0)],
    "merchant": [("M-1", 0)], "merchant.country": [(880, 0)], "beneficiary": [("X-1", 0)], "memo": [(5, 0), (["x"], 0)],
    "geo": [(0, 0)], "device_id": [(9, 0)], "card_id": [(4111, 0)], "agent_id": [(1, 0)], "method": [(1, 0)], "source": [(1, 0)], "source_country": [({}, 0)],
    "biller_category": [(False, 0)], "account_id": [(113, 0)], "rules": [("be nice", 0), ([], 0)],
}


def put(e, path, v):
    e = copy.deepcopy(e)
    *up, last = path.split(".")
    o = e
    for p in up: o = o[p]
    if v is GONE: o.pop(last)
    else: o[last] = v
    return e


def has(e, path):
    for p in path.split("."):
        if not isinstance(e, dict) or p not in e: return False
        e = e[p]
    return True


def mutants(e, full):
    """(event, code, soft, note) for one valid event."""
    req = ["ts", "received_at"] + REQUIRED[e["type"]]
    if "customer" in req: req += [f"customer.{k}" for k in CUSTOMER]
    for p in req:
        yield put(e, p, GONE), MF, False, f"{p} absent"
        yield put(e, p, None), MF, False, f"{p} null"
    if e["type"] == "TRANSFER": yield put(e, "counterparty.first_seen", GONE), MF, False, "first_seen key absent"
    for p, vals in BAD.items():
        shared = p.startswith("customer") or p in ("ts", "received_at", "seq", "session_id")
        if not has(e, p) and not (p == "memo" and e["type"] in ("TRANSFER", "MFS_CASHOUT")) or shared and not full: continue
        for v, soft in vals:
            if v is None: continue
            yield put(e, p, v), IF, bool(soft), f"{p} = {v!r}"
    if full:
        for p in ("session_id", "seq", "type"): yield put(e, p, GONE), MF, False, f"{p} absent"
        yield put(e, "seq", None), MF, False, "seq null"
        yield put(e, "type", "CRYPTO_BUY"), UT, False, "unknown type"
        yield put(e, "type", "transfer"), UT, False, "type in lower case"
        yield put(e, "type", ""), UT, True, "type empty"
        yield put(e, "type", 7), UT, True, "type is a number"
    if "account_id" in e: yield put(e, "account_id", "A-999999"), UA, False, "account not in config"
    if e["type"] == "TRANSFER":
        for x in ("A-999999", "X-900"):
            yield put({**e, "rail": "INTERNAL"}, "counterparty.account_id", x), UA, False, f"internal transfer to {x}"


@attack(VALID, "about 300 invalid events: absent, null, wrong type, impossible value, for every event type")
async def invalid_events(run):
    async def part(types, full):
        a, b = people(2, balance=90000)

        async def fresh():
            n = run.night("invalid_events", [a, b])
            await n.start()
            return n
        n, poisoned = await fresh(), 0
        for ty in types:
            todo = None
            while todo is None or todo:
                e = (n.verdict(2, "LEGIT") if ty == "ANALYST_VERDICT" else n.update(ruleset()) if ty == "RULES_UPDATE" else n.ev(ty, a))
                ms = list(mutants(e, full and ty == "TRANSFER"))
                todo = list(range(len(ms))) if todo is None else todo
                again, accepted = [], False
                for c in range(0, len(todo), 12):
                    chunk = todo[c:c + 12]
                    if accepted: again += chunk; continue
                    before = len(n.log)
                    await asyncio.gather(*[n.bad(ms[k][0], 400, ms[k][1], soft=ms[k][2], note=f"{ty}: {ms[k][3]}") for k in chunk])
                    sent = n.log[before:]
                    accepted = any(d.resp.status == 200 for d in sent)
                    if accepted:                    # a bad event took this seq, so its neighbours' 409s prove nothing: retry them
                        for k, d in zip(chunk, sent):
                            if d.resp.status == 409: d.resp = None; again.append(k)
                if not accepted:
                    await n.send(e, dim=VALID)                              # the same seq, valid: accepted as if nothing happened
                    await n.send(n.ev("CARD_TXN", a, amount=1), dim=VALID)  # and no money moved
                    break
                n._grade()
                poisoned += 1
                n, todo = await fresh(), again
                if poisoned > 25:
                    run.rep.note(f"invalid_events: the server accepts too many bad events, {len(todo)} of {ty} left untested")
                    poisoned, todo = 0, []
        await n.finish()
    names = list(REQUIRED)
    await asyncio.gather(*[part(names[i::3], i == 0) for i in range(3)])


@attack(VALID, "events that look wrong but are valid: null memo, null first_seen, unknown extra fields, odd strings")
async def valid_oddities(run):
    a, b = people(2, balance=90000)
    n = run.night("valid_oddities", [a, b], dim=VALID)
    await n.start()
    e = n.ev("TRANSFER", a, memo=None, cp={"first_seen": None}); await n.send(e)
    e = n.ev("TRANSFER", a); del e["memo"]; await n.send(e)
    await n.send(n.ev("TRANSFER", a, extra={"nested": [1, 2, {"x": None}]}, risk_score=99, decision="APPROVE"))
    await n.send(n.ev("CARD_TXN", a, rail="SWIFT", verdict=None))                        # rail is not a CARD_TXN field
    await n.send(n.ev("TRANSFER", a, rail="NPSB", cp={"account_id": "A-777777"}))        # only INTERNAL needs a known payee
    await n.send(n.ev("TRANSFER", a, rail="NPSB", cp={"account_id": b.acct}, amount=10))
    await n.send(n.ev("BILL_PAY", b, biller_category="🔥 new kind")); await n.send(n.ev("PASSWORD_RESET", a, method="carrier pigeon"))
    await n.send(n.ev("SALARY_CREDIT", a, source="", memo=5)); await n.send(n.ev("REMITTANCE_IN", b, source_country="Narnia"))
    e = n.ev("LOGIN", a); e["customer"]["nickname"] = None; await n.send(e)
    await n.finish()


@attack(VALID, "bodies that are not JSON objects, unknown sessions, and broken session starts")
async def malformed_bodies(run):
    a, = people(1, balance=90000)
    n = run.night("malformed_bodies", [a])
    await n.start()
    ok = n.ev("CARD_TXN", a)
    s = json.dumps(ok).encode()
    for note, raw, soft in [("empty body", b"", 0), ("broken", b"{oops", 0), ("truncated", s[:-20], 0), ("array", b"[" + s + b"]", 0), ("string", b'"hi"', 0), ("number", b"42", 0),
                            ("null", b"null", 0), ("true", b"true", 0), ("trailing junk", s + b"}", 0), ("two objects", s + s, 0), ("single quotes", s.replace(b'"', b"'"), 0),
                            ("invalid utf-8", s.replace(b"GROCERY", b"\xff\xfe\xfa"), 1), ("NaN amount", s.replace(b'"amount": 1000', b'"amount": NaN'), 1),
                            ("100000 brackets", b"[" * 100000, 0), ("trailing comma", s[:-1] + b",}", 0), ("html", b"<html></html>", 0)]:
        await n.bad({"seq": 0, "type": note}, 400, "MALFORMED_JSON", raw=raw, soft=bool(soft), note=f"body: {note}")
    await n.send(ok, dim=VALID)
    await n.bad({**ok, "session_id": n.sid + "-ghost"}, 400, "UNKNOWN_SESSION", note="session never started")
    await n.finish()
    m = run.night("malformed_bodies", [a])
    early = {**ok, "session_id": m.sid, "seq": 2}
    await m.bad(early, 400, "UNKNOWN_SESSION", note="before session start")
    start = {"session_id": m.sid, "seq": 1, "type": "SESSION_START", "ts": m.ts(m.t), "received_at": m.ts(m.t), "config": m.cfg}
    for p, v, code in [("config", GONE, MF), ("config", None, MF), ("config.accounts", GONE, MF), ("config.rules", GONE, MF), ("config.hold_capacity_per_hour", None, MF),
                       ("config.gap_timeout_ms", GONE, MF), ("config.night_start", GONE, MF), ("config", "x", IF), ("config.accounts", {}, IF), ("config.hold_capacity_per_hour", "5", IF), ("config.night_end", "late", IF)]:
        await m.bad(put(start, p, v), 400, code, note=f"session start: {p} {'absent' if v is GONE else repr(v)}")
    await m.bad(early, 400, "UNKNOWN_SESSION", note="broken starts must not create the night")
    await m.start()                                                   # now a good one
    await m.send(m.ev("CARD_TXN", a), dim=VALID)
    await m.finish()
