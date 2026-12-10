"""The oracle: an independent reading of the spec that says what the one correct answer is.

It deliberately shares no code with the server under test.
Like the real grader it follows the *server's* night: settle() adopts the server's actual decision and
balance, so one mistake is reported once and not again on every later event.
"""
import unicodedata
from datetime import date, datetime

from .keywords import ACC, BUILTINS, ECHOED, FEATURES, IN, MONEY, OUT, WHERE

TEXTS: dict[str, dict] = {}     # rule text -> {"when","then","stop"}: filled by english.py


def get(e, path):
    for p in path.split("."):
        if not isinstance(e, dict):
            return None
        e = e.get(p)
    return e


def when(e):
    return datetime.fromisoformat(e["ts"])


# ---------- conditions ----------
def jtype(v):
    if isinstance(v, bool): return "bool"
    if isinstance(v, (int, float)): return "num"
    if isinstance(v, str): return "str"
    return "other"


def norm(s):
    return unicodedata.normalize("NFC", s).lower()


def leaf(op, v, val):
    if op == "is_missing":
        return v is None
    if v is None:
        return False
    if op in ("eq", "neq"):
        if jtype(v) != jtype(val) or jtype(v) == "other":
            return False
        return (v == val) == (op == "eq")
    if op in ("gt", "gte", "lt", "lte"):
        if jtype(v) != "num" or jtype(val) != "num":
            return False
        return {"gt": v > val, "gte": v >= val, "lt": v < val, "lte": v <= val}[op]
    if op in ("in", "not_in"):
        if not isinstance(val, list) or jtype(v) == "other":
            return False
        hit = any(jtype(x) == jtype(v) and x == v for x in val)
        return hit == (op == "in")
    if op == "contains_any":
        if not isinstance(v, str):
            return False
        return any(isinstance(x, str) and norm(x) in norm(v) for x in val)
    raise ValueError(op)


def holds(c, look):
    if "all" in c: return all(holds(x, look) for x in c["all"])
    if "any" in c: return any(holds(x, look) for x in c["any"])
    if "not" in c: return not holds(c["not"], look)
    return leaf(c["op"], look(c["fact"]), c.get("value"))


def facts_in(c):
    if "all" in c or "any" in c:
        return set().union(*[facts_in(x) for x in c.get("all", c.get("any"))]) if c.get("all", c.get("any")) else set()
    if "not" in c: return facts_in(c["not"])
    return {c["fact"]}


SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}


def uniq(xs):
    return list(dict.fromkeys(xs))


class Expected:
    def __init__(self, body, reached=False, gap=None, alts=None):
        self.status, self.body, self.reached = 200, body, reached
        self.gap = gap              # name of a spec gap this answer depends on
        self.alts = alts or {}      # field -> other readings we also accept


ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}


class Night:
    def __init__(self, cfg):
        self.bal = {a["account_id"]: a["balance"] for a in cfg["accounts"]}
        self.cap = cfg["hold_capacity_per_hour"]
        self.frozen, self.fraud, self.holds_used = set(), set(), {}
        self.open_holds, self.by_seq, self.history = {}, {}, []
        self.load(cfg["rules"])

    def load(self, rs):
        self.default = rs["default"]
        self.rules = []
        for r in sorted((r for r in rs["rules"] if r["enabled"]), key=lambda r: (r["priority"], r["id"])):
            c = TEXTS[r["text"]]
            self.rules.append({"id": r["id"], **c})
        self.reads = set().union(*[facts_in(r["when"]) for r in self.rules]) if self.rules else set()

    # ---------- facts ----------
    def feature(self, f, e):
        key = get(e, f.key)
        if key is None:
            return None
        t = when(e)
        pool = [p for p in self.history if p["type"] in f.types and get(p, f.key) == key and WHERE[f.where](p)]
        if f.inc and e["type"] in f.types and WHERE[f.where](e):
            pool.append(e)
        if f.window is not None:
            pool = [p for p in pool if 0 <= (t - when(p)).total_seconds() <= f.window * 60]
        if f.agg == "count":
            return len(pool)
        if f.agg == "since":
            return int((t - when(pool[-1])).total_seconds() // 60) if pool else None
        if f.agg == "last":
            return get(pool[-1], f.field) if pool else None
        vals = [v for v in (get(p, f.field) for p in pool) if v is not None]
        if f.agg == "sum": return sum(vals)
        if f.agg == "max": return max(vals) if vals else None
        if f.agg == "distinct": return len({(jtype(v), v) for v in vals})

    def fact(self, name, e):
        if name.startswith("event."):
            return get(e, name[6:])
        if name in FEATURES:
            return self.feature(FEATURES[name], e)
        if name not in BUILTINS:
            return None
        out, tr = e["type"] in OUT, e["type"] == "TRANSFER"
        t = when(e)
        if name == "account.balance": return self.bal[e[ACC]] if out else None
        if name == "txn.hour": return t.hour if out else None
        if name == "txn.geo_is_home":
            return e["geo"] == e["customer"]["home_geo"] if out and e.get("geo") is not None else None
        if name == "txn.amount_pct_of_monthly_avg":
            return e["amount"] * 100 // max(1, e["customer"]["avg_monthly_out"]) if out else None
        if not tr:
            return None
        cp = e["counterparty"]
        if name == "counterparty.is_new": return cp["first_seen"] is None
        if name == "counterparty.first_seen_days":
            return (t.date() - date.fromisoformat(cp["first_seen"])).days if cp["first_seen"] else None
        if name == "counterparty.confirmed_fraud": return cp["account_id"] in self.fraud
        adds = [p for p in self.history if p["type"] == "BENEFICIARY_ADD"
                and p["customer"]["id"] == e["customer"]["id"] and p["beneficiary"]["account_id"] == cp["account_id"]]
        return int((t - when(adds[-1])).total_seconds() // 60) if adds else None

    # ---------- decision ----------
    def expect(self, e):
        if e["type"] not in MONEY:
            return Expected(dict(ACK))
        a, amt = e[ACC], e["amount"]
        b = self.bal[a]
        base = {"matched_rules": [], "actions": []}
        if e["type"] in IN:
            return Expected({"decision": "APPROVE", "reason_codes": ["NONE"], **base, "balance_after": b + amt})
        if a in self.frozen:
            return Expected({"decision": "DECLINE", "reason_codes": ["ACCOUNT_FROZEN"], **base, "balance_after": b})
        if b < amt:
            return Expected({"decision": "DECLINE", "reason_codes": ["INSUFFICIENT_FUNDS"], **base, "balance_after": b})
        cache = {}

        def look(n):
            if n not in cache: cache[n] = self.fact(n, e)
            return cache[n]
        hit = []
        for r in self.rules:
            if holds(r["when"], look):
                hit.append(r)
                if r["stop"]:
                    break
        gap, alts = None, {}
        if hit:
            dec = max((r["then"]["decision"] for r in hit), key=SEVERITY.get)
            own = uniq(r["then"]["reason"] for r in hit if r["then"]["decision"] == dec)
            every = uniq(r["then"]["reason"] for r in hit)
            strip = lambda xs: [x for x in xs if x != "NONE"] or ["NONE"]
            reasons = strip(own)
            reads = [strip(every), own, every, [hit[0]["then"]["reason"]]]
            if len(hit) > 1:
                alts["reason_codes"] = [x for x in reads if x != reasons]
                if len({r["then"]["decision"] for r in hit}) > 1 or len(set(every)) > 1:
                    gap = "several rules matched: spec never says how decisions/reasons combine (assumed strictest decision, its reasons in evaluation order)"
        else:
            dec, reasons = self.default["decision"], [self.default["reason"]]
        freeze = dec == "DECLINE" and any(r["then"]["decision"] == "DECLINE" and r["then"].get("freeze") for r in hit)
        if dec == "HOLD" and self.holds_used.get(e["ts"][:13], 0) >= self.cap:
            dec, reasons = "APPROVE", ["HOLD_CAPACITY_EXCEEDED"]
            alts.pop("reason_codes", None)
        body = {"decision": dec, "reason_codes": reasons, "matched_rules": [r["id"] for r in hit],
                "actions": [{"type": "FREEZE", "account_id": a}] if freeze else [],
                "balance_after": b if dec == "DECLINE" else b - amt,
                "facts": {n: look(n) for n in sorted(self.reads & ECHOED)}}
        return Expected(body, reached=True, gap=gap, alts=alts)

    def settle(self, e, status=200, body=None):
        """Apply the event as the server answered it. body=None means: answered as expected()."""
        exp = self.expect(e)
        body = exp.body if body is None and status == 200 else body
        ty = e["type"]
        if ty == "RULES_UPDATE":
            if status != 422:
                self.load(e["rules"])
        elif ty == "ANALYST_VERDICT":
            ref = self.by_seq.get(e["ref_seq"])
            h = self.open_holds.pop(e["ref_seq"], None)
            if h:
                if e["verdict"] == "FRAUD":
                    self.bal[h[ACC]] += h["amount"]
                elif h.get("rail") == "INTERNAL":
                    self.bal[h["counterparty"]["account_id"]] += h["amount"]
            if e["verdict"] == "FRAUD" and ref and ref["type"] == "TRANSFER":
                self.fraud.add(ref["counterparty"]["account_id"])
        elif ty in MONEY and status == 200 and isinstance(body, dict):
            a, amt, dec = e[ACC], e["amount"], body.get("decision")
            if ty in IN:
                self.bal[a] += amt
            elif dec in ("APPROVE", "HOLD"):
                self.bal[a] -= amt
                if dec == "HOLD":
                    self.open_holds[e["seq"]] = e
                    self.holds_used[e["ts"][:13]] = self.holds_used.get(e["ts"][:13], 0) + 1
                elif e.get("rail") == "INTERNAL":
                    self.bal[e["counterparty"]["account_id"]] += amt
            elif dec == "DECLINE" and body.get("actions"):
                self.frozen.add(a)
            got = body.get("balance_after")
            if type(got) is int:
                self.bal[a] = got
        self.by_seq[e["seq"]] = e
        self.history.append(e)


def strict_eq(a, b):
    """Equality the way JSON means it: true is not 1."""
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(strict_eq, a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(strict_eq(a[k], b[k]) for k in a)
    return jtype(a) == jtype(b) and a == b
