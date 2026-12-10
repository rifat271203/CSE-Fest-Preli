"""Runs one simulated night against the server and grades it with the oracle."""
import asyncio
import json
from dataclasses import dataclass
from datetime import datetime, timedelta

from .engine import Night, strict_eq
from .english import ruleset
from .keywords import MONEY
from .report import FACTS, IDEM, LEDGER, OOO, RULES, VALID

T0 = datetime(2026, 12, 10, 22, 30)


@dataclass
class Person:
    i: int
    pre: str = ""
    balance: int = 100000
    segment: str = "SALARIED"
    age: str = "26-35"
    home: str = "Rajshahi"
    avg: int = 30000
    active: int = 1
    opened: int = 1460

    @property
    def id(self): return f"C-{self.pre}{100 + self.i}"
    @property
    def acct(self): return f"A-{self.pre}{100 + self.i}"
    @property
    def card(self): return f"K-{self.pre}{100 + self.i}"
    @property
    def dev(self): return f"D-{self.pre}{100 + self.i}"

    def block(self):
        return {"id": self.id, "segment": self.segment, "age_band": self.age, "account_age_days": self.opened,
                "last_active_days": self.active, "avg_monthly_out": self.avg, "home_geo": self.home}


def people(n, **kw):
    return [Person(i, **kw) for i in range(1, n + 1)]


@dataclass
class Delivery:
    ev: dict
    kind: str                       # event | dup | error
    dim: str | None = None
    want: tuple | None = None       # (status, code) for errors
    resp: object = None
    min_ms: float | None = None
    soft: bool = False
    note: str = ""
    raw: bytes | None = None


class NightFailed(Exception):
    pass


class NightRun:
    """Build events with .ev(), deliver them with .send()/.wave()/.dup()/.bad(), then .finish() to grade.

    An event that is built but never delivered counts as lost."""

    def __init__(self, run, attack, who, rules=None, cap=50, dim=None, sid=None, start=T0):
        self.run, self.attack, self.who, self.dim = run, attack, who, dim
        self.sid = sid or run.new_sid()
        self.t, self.seq, self.log, self.live_rules = start, 0, [], {}
        self.cfg = {"night_start": self.ts(start), "night_end": self.ts(start + timedelta(hours=6)),
                    "hold_capacity_per_hour": cap, "gap_timeout_ms": 1500,
                    "accounts": [{"account_id": p.acct, "customer_id": p.id, "balance": p.balance} for p in who],
                    "rules": rules or ruleset()}

    @staticmethod
    def ts(t): return t.strftime("%Y-%m-%dT%H:%M:%S+06:00")

    @staticmethod
    def start_dt(e): return datetime.fromisoformat(e["ts"]).replace(tzinfo=None)

    # ---------- building ----------
    def ev(self, type, p=None, dt=60, at=None, **kw):
        self.seq += 1
        new = at if at is not None else self.t + timedelta(seconds=dt)
        assert new > self.t or self.seq == 1, "ts must strictly increase"
        self.t = new
        e = {"session_id": self.sid, "seq": self.seq, "type": type, "ts": self.ts(new),
             "received_at": self.ts(new + timedelta(seconds=self.run.rng.randrange(0, 240)))}
        if p is not None:
            e["customer"] = p.block()
            if type in MONEY:
                e["account_id"], e["amount"] = p.acct, 1000
            e.update({
                "TRANSFER": dict(rail="NPSB", device_id=p.dev, geo=p.home, memo="rent",
                                 counterparty={"account_id": "X-900", "bank": "Eastern Bank", "name": "Rakib Traders", "first_seen": "2026-10-01"}),
                "MFS_CASHOUT": dict(agent_id="AG-1", geo=p.home, memo=None),
                "CARD_TXN": dict(card_id=p.card, merchant={"id": "M-1", "category": "GROCERY", "country": "BD"}, entry_mode="POS"),
                "BILL_PAY": dict(biller_category="ELECTRICITY"),
                "SALARY_CREDIT": dict(source="RUET"), "REMITTANCE_IN": dict(source_country="SA"),
                "LOGIN": dict(device_id=p.dev, geo=p.home, success=True),
                "DEVICE_CHANGE": dict(old_device_id=p.dev, new_device_id=p.dev + "-new"),
                "PASSWORD_RESET": dict(device_id=p.dev, method="SMS_OTP"),
                "BENEFICIARY_ADD": dict(beneficiary={"account_id": "X-900", "bank": "Eastern Bank", "name": "Rakib Traders"}),
            }.get(type, {}))
        for k, v in kw.items():
            if k == "cp": e["counterparty"] = {**e["counterparty"], **v}
            else: e[k] = v
        return e

    def internal(self, p, to, amount, **kw):
        return self.ev("TRANSFER", p, amount=amount, rail="INTERNAL",
                       cp={"account_id": to.acct, "bank": "Byte City Bank", "name": to.id}, **kw)

    def verdict(self, ref, v, **kw):
        return self.ev("ANALYST_VERDICT", ref_seq=ref if isinstance(ref, int) else ref["seq"], verdict=v, **kw)

    def update(self, rs, **kw): return self.ev("RULES_UPDATE", rules=rs, **kw)

    # ---------- delivering ----------
    async def _go(self, d, delay=0):
        self.log.append(d)
        if delay: await asyncio.sleep(delay)
        if d.ev.get("type") == "RULES_UPDATE": self.run.count_rules(d.ev.get("rules"))
        d.resp = await self.run.decide(d.raw if d.raw is not None else json.dumps(d.ev, ensure_ascii=False).encode())
        return d.resp

    async def start(self):
        e = self.ev("SESSION_START", at=self.t, config=self.cfg)
        self.start_ev = e
        self.run.count_rules(self.cfg["rules"])
        r = await self._go(Delivery(e, "event"))
        if r.status not in (200, 422):
            self._grade()
            raise NightFailed(f"SESSION_START got {r.status} {r.raw[:120]} {r.err or ''}")
        return r

    async def send(self, e, **kw): return await self._go(Delivery(e, "event", **kw))

    async def wave(self, evs, stagger=0.0, **kw):
        """Deliver concurrently, `stagger` seconds apart, in the order given."""
        return await asyncio.gather(*[self._go(Delivery(e, "event", **kw), i * stagger) for i, e in enumerate(evs)])

    async def seqd(self, *evs, **kw):
        for e in evs: await self.send(e, **kw)

    async def dup(self, e, raw=None, dim=IDEM, soft=False, note="", delay=0):
        return await self._go(Delivery(e, "dup", dim, raw=raw, soft=soft, note=note), delay)

    async def bad(self, e, status, code, dim=VALID, soft=False, note="", raw=None, delay=0):
        return await self._go(Delivery(e, "error", dim, (status, code), soft=soft, note=note, raw=raw), delay)

    async def _late_ok(self, e, delay):
        """A slow event that still makes it before the gap timeout."""
        return await self._go(Delivery(e, "event"), delay)

    def _grade_tail(self):
        """Grade only the late copies sent after finish()."""
        for d in self.log[self._graded:]:
            if d.kind == "error" and d.resp: self._err(d)

    async def late(self, e, dim=OOO): return await self.bad(e, 409, "STALE_SEQ", dim, note="late copy of a lost event")

    # ---------- grading ----------
    async def finish(self, end=True):
        if end: await self.send(self.ev("SESSION_END"))
        self._grade()

    def _c(self, dim, what, ok, d, want, got, soft=False, rules=False):
        det = {"want": want, "got": got, "where": f"{self.sid} seq {d.ev.get('seq')} {d.ev.get('type')} {d.note} ({d.resp.ms:.0f} ms)",
               "event": d.ev}
        if rules and not ok:
            det["rules"] = [(i, t) for i, t in self.live_rules.items()]
        self.run.rep.check(dim, self.attack, what, ok, det, soft)

    def _set_live(self, rs): self.live_rules = {r["id"]: r["text"] for r in rs["rules"] if r["enabled"]}

    def _grade(self):
        o = Night(self.cfg)
        self._set_live(self.cfg["rules"])
        first = {}
        for d in sorted((d for d in self.log if d.kind == "event" and d.resp), key=lambda d: d.ev["seq"]):
            first[d.ev["seq"]] = d
            self._event(o, d)
        for d in self.log:
            if d.resp is None: continue
            if d.kind == "dup": self._dup(first, d)
            elif d.kind == "error": self._err(d)
        self._graded = len(self.log)

    def _dead(self, d):
        r = d.resp
        return r.err or f"HTTP {r.status} {r.raw[:200]}"

    def _event(self, o, d):
        e, r = d.ev, d.resp
        x = o.expect(e)
        dim = lambda natural: self.dim or d.dim or natural
        money = e["type"] in MONEY
        home = dim(LEDGER if money else RULES)
        good = r.status == 200 and isinstance(r.body, dict)
        self._c(home, "HTTP status" if not r.err else "no usable answer", good, d, 200, r.status if not r.err else self._dead(d), rules=e["type"] == "RULES_UPDATE")
        if not good:
            for k in x.body:
                if k != "facts": self._c(dim(LEDGER if k == "balance_after" else RULES), k, False, d, x.body[k], self._dead(d))
            for n, v in x.body.get("facts", {}).items(): self._c(dim(FACTS), f"fact {n}", False, d, v, self._dead(d))
        else:
            b = r.body
            for k in ("decision", "reason_codes", "matched_rules", "actions"):
                ok = k in b and strict_eq(b[k], x.body[k])
                nd = dim(LEDGER if money and not x.reached and k != "matched_rules" else RULES)
                if x.gap and k in ("decision", "reason_codes", "actions") and not ok:
                    self.run.rep.readings[f"{k}: expected {x.body[k]}, server said {b.get(k)} with rules {x.body['matched_rules']}"] += 1
                    if k == "reason_codes" and any(strict_eq(b.get(k), a) for a in x.alts.get(k, [])) or k in ("decision", "actions"):
                        self._c(nd, k + " when several rules match", False, d, x.body[k], b.get(k), soft=True)
                        continue
                self._c(nd, k, ok, d, x.body[k], b.get(k, "<absent>"), rules=True)
            if money:
                want = x.body["balance_after"]
                if x.gap and b.get("decision") != x.body["decision"]:   # grade the balance against their reading
                    want = o.bal[e["account_id"]] - (0 if b.get("decision") == "DECLINE" else e["amount"])
                self._c(dim(LEDGER), "balance_after", strict_eq(b.get("balance_after"), want), d, want, b.get("balance_after"))
                if not isinstance(b.get("explanation"), str) or not b.get("explanation"):
                    self._c(home, "explanation missing on a money event", False, d, "a string", b.get("explanation"), soft=True)
            elif b.get("balance_after") is not None:
                self._c(home, "balance_after on a non-money event", False, d, None, b["balance_after"], soft=True)
            if x.reached:
                f = b.get("facts") if isinstance(b.get("facts"), dict) else {}
                for n, v in x.body["facts"].items():
                    got = f.get(n, "<absent>")
                    self._c(dim(FACTS), f"fact {n}", n in f and strict_eq(f[n], v), d, v, got, rules=True)
                extra = [n for n in f if n not in x.body["facts"] and f[n] is not None]
                if extra: self._c(FACTS, "extra facts echoed", False, d, [], extra, soft=True)
        if d.min_ms and r.ms < d.min_ms:
            self._c(home, "gave up on a missing event too early", False, d, f">= {d.min_ms:.0f} ms", f"{r.ms:.0f} ms", soft=True)
        o.settle(e, r.status, r.body if good else None)
        if e["type"] == "RULES_UPDATE" and r.status != 422: self._set_live(e["rules"])

    def _dup(self, first, d):
        f = first.get(d.ev.get("seq"))
        if not f: return
        a, b = f.resp, d.resp
        ok = a.status is not None and a.status == b.status and strict_eq(a.body, b.body)
        loose = False
        if not ok and a.status == b.status and isinstance(a.body, dict) and isinstance(b.body, dict):
            loose = {k: v for k, v in a.body.items() if k != "explanation"} == {k: v for k, v in b.body.items() if k != "explanation"}
            if loose: self._c(d.dim, "duplicate's explanation differs", False, d, a.body, b.body, soft=True)
        self._c(d.dim, "duplicate gets the first response", ok or loose, d, a.body or a.err, b.body or self._dead(d), soft=d.soft)

    def _err(self, d):
        r = d.resp
        got = (r.status, r.body.get("error") if isinstance(r.body, dict) else self._dead(d))
        self._c(d.dim, f"{d.note or 'error'} -> {d.want[0]} {d.want[1]}", got == d.want, d, d.want, got, soft=d.soft)
