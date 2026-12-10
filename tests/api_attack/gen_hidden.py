"""Generates hidden-style test nights with expected responses computed by nwref.py.
Run: python3 gen_hidden.py  -> writes data/hidden_nights.json and data/compiled_lookup.json"""
import json, copy, os
from datetime import datetime, timedelta
import nwref as R

HERE = os.path.dirname(os.path.abspath(__file__))
COMPILED = {}          # rule text -> {"when","then","stop"}

# ---------- rule helpers ----------
def L(f, op, v=None): return {"fact": f, "op": op, "value": v}
def ALL(*c): return {"all": list(c)}
def ANY(*c): return {"any": list(c)}
def NOT(c): return {"not": c}
def rule(rid, prio, text, when, dec, reason, freeze=False, stop=False, enabled=True):
    comp = {"when": when, "then": {"decision": dec, "reason": reason, "freeze": freeze}, "stop": stop}
    if text in COMPILED and COMPILED[text] != comp: raise SystemExit("text reused with other meaning: " + text)
    COMPILED[text] = comp
    return {"id": rid, "priority": prio, "enabled": enabled, "text": text}
def ruleset(version, rules, default=("APPROVE", "NONE")):
    return {"version": version, "default": {"decision": default[0], "reason": default[1]}, "rules": rules}

def compiler(rs):
    out = []
    for r in rs.get("rules", []):
        c = COMPILED.get(r["text"])
        if c is None: return None
        out.append(dict(c, id=r["id"], priority=r["priority"], enabled=r["enabled"]))
    return out

CUST = {
 "C-1": dict(id="C-1", segment="SALARIED", age_band="26-35", avg_monthly_out=30000, home_geo="Rajshahi", account_age_days=1460, last_active_days=1),
 "C-2": dict(id="C-2", segment="ELDERLY", age_band="60+", avg_monthly_out=10000, home_geo="Dhaka", account_age_days=7000, last_active_days=3),
 "C-3": dict(id="C-3", segment="STUDENT", age_band="18-25", avg_monthly_out=0, home_geo="Khulna", account_age_days=200, last_active_days=0),
 "C-4": dict(id="C-4", segment="BUSINESS", age_band="36-45", avg_monthly_out=200000, home_geo="Chattogram", account_age_days=3000, last_active_days=0),
 "C-5": dict(id="C-5", segment="EXPAT_FAMILY", age_band="46-59", avg_monthly_out=15000, home_geo="Sylhet", account_age_days=4000, last_active_days=900),
}
ACCT = {"C-1": "A-1", "C-2": "A-2", "C-3": "A-3", "C-4": "A-4", "C-5": "A-5"}

class NB:
    def __init__(self, nid, category, title, spec, rs, balances=None, hold_cap=5, gap=1500,
                 night_start="2026-12-10T21:50:00+06:00", night_end="2026-12-11T04:00:00+06:00"):
        self.nid, self.category, self.title, self.spec = nid, category, title, spec
        self.sid = "H-" + nid
        self.seq = 0
        self.last_ts = None
        self.steps = []
        self.notes = {}
        balances = balances or {"A-1": 100000, "A-2": 50000, "A-3": 20000, "A-4": 500000, "A-5": 80000}
        accounts = [{"account_id": a, "customer_id": c, "balance": balances[a]} for c, a in ACCT.items() if a in balances]
        cfg = {"night_start": night_start, "night_end": night_end, "hold_capacity_per_hour": hold_cap,
               "gap_timeout_ms": gap, "accounts": accounts, "rules": rs}
        self.start = self.ev("SESSION_START", night_start[11:19], config=cfg, _date=night_start[:10])
        self.send(self.start, "session start ACK")
        self.date = night_start[:10]

    def ev(self, type_, at, cust=None, _date=None, delay=3, **f):
        """at = 'HH:MM:SS' (date auto-rolls past midnight) or full ts"""
        if "T" in at: ts = datetime.fromisoformat(at)
        else:
            d = _date or self.date
            ts = datetime.fromisoformat(f"{d}T{at}+06:00")
            if self.last_ts and ts <= self.last_ts:
                ts += timedelta(days=1)
                print(f"  note: {self.nid} seq {self.seq+1} at {at} rolled to next day")
                if ts <= self.last_ts: raise SystemExit(f"{self.nid}: ts not increasing at {at}")
        self.last_ts = ts
        self.seq += 1
        e = {"session_id": self.sid, "seq": self.seq, "received_at": (ts + timedelta(seconds=delay)).isoformat(),
             "ts": ts.isoformat(), "type": type_}
        if cust: e["customer"] = dict(CUST[cust])
        e.update(f)
        return e

    # convenience constructors
    def login(self, at, c, ok, dev="D-1", geo="Dhaka"): return self.ev("LOGIN", at, c, device_id=dev, geo=geo, success=ok)
    def sim(self, at, c): return self.ev("SIM_SWAP", at, c)
    def devchg(self, at, c, old="D-1", new="D-2"): return self.ev("DEVICE_CHANGE", at, c, old_device_id=old, new_device_id=new)
    def reset(self, at, c, method="SMS_OTP", dev="D-1"): return self.ev("PASSWORD_RESET", at, c, device_id=dev, method=method)
    def benef(self, at, c, acct="X-9"): return self.ev("BENEFICIARY_ADD", at, c, beneficiary={"account_id": acct, "bank": "City Bank", "name": "Payee"})
    def tr(self, at, c, amt, cp="X-9", first_seen=None, rail="NPSB", dev="D-1", geo="Dhaka", memo="__absent__", **kw):
        f = dict(account_id=ACCT[c], amount=amt, rail=rail, device_id=dev, geo=geo,
                 counterparty={"account_id": cp, "bank": "Byte City Bank" if cp.startswith("A-") else "Eastern Bank",
                               "name": "Rakib Traders", "first_seen": first_seen})
        if memo != "__absent__": f["memo"] = memo
        f.update(kw)
        return self.ev("TRANSFER", at, c, **f)
    def cash(self, at, c, amt, agent="AG-1", geo="Dhaka", memo="__absent__"):
        f = dict(account_id=ACCT[c], amount=amt, agent_id=agent, geo=geo)
        if memo != "__absent__": f["memo"] = memo
        return self.ev("MFS_CASHOUT", at, c, **f)
    def card(self, at, c, amt, card="K-1", mode="ONLINE", cat="GROCERY", country="BD", merchant="M-1"):
        return self.ev("CARD_TXN", at, c, account_id=ACCT[c], amount=amt, card_id=card,
                       merchant={"id": merchant, "category": cat, "country": country}, entry_mode=mode)
    def bill(self, at, c, amt, cat="ELECTRICITY"): return self.ev("BILL_PAY", at, c, account_id=ACCT[c], amount=amt, biller_category=cat)
    def salary(self, at, c, amt): return self.ev("SALARY_CREDIT", at, c, account_id=ACCT[c], amount=amt, source="Acme Ltd")
    def remit(self, at, c, amt): return self.ev("REMITTANCE_IN", at, c, account_id=ACCT[c], amount=amt, source_country="AE")
    def verdict(self, at, ref, v): return self.ev("ANALYST_VERDICT", at, ref_seq=ref, verdict=v)
    def update(self, at, rs): return self.ev("RULES_UPDATE", at, rules=rs)
    def end(self, at): return self.ev("SESSION_END", at)

    # ---------- delivery steps ----------
    def send(self, e, note=""): self.steps.append({"kind": "send", "event": e, "note": note}); return e
    def sends(self, *es):
        for e in es: self.send(e)
    def ooo(self, es, note="", stagger_ms=50):
        self.steps.append({"kind": "ooo", "events": es, "stagger_ms": stagger_ms, "note": note})
    def rush(self, es, note=""):
        self.steps.append({"kind": "rush", "events": es, "note": note})
    def drop(self, e, note=""): self.steps.append({"kind": "drop", "event": e, "note": note})
    def late(self, e, wait_ms=5000, note="late copy of given-up event"):
        self.steps.append({"kind": "late", "event": e, "wait_ms": wait_ms, "note": note})
    def dup(self, e, note="duplicate"): self.steps.append({"kind": "dup", "event": copy.deepcopy(e), "note": note})
    def mismatch(self, e, mutate, note="same seq, different payload"):
        m = copy.deepcopy(e); mutate(m)
        self.steps.append({"kind": "mismatch", "event": m, "note": note})
    def invalid(self, e, mutate, code, note, raw=None):
        m = copy.deepcopy(e)
        if mutate: mutate(m)
        st = {"kind": "invalid", "event": m, "expect_error": code, "note": note}
        if raw is not None: st["raw_body"] = raw; del st["event"]; st["seq"] = e["seq"]
        self.steps.append(st)
    def expect_fact_note(self, e, text): self.notes[e["seq"]] = text

    # ---------- build expected ----------
    def build(self):
        valid = {}
        dropped = set()
        for st in self.steps:
            if st["kind"] in ("send",):
                valid[st["event"]["seq"]] = st["event"]
            elif st["kind"] in ("ooo", "rush"):
                for e in st["events"]: valid[e["seq"]] = e
            elif st["kind"] == "drop": dropped.add(st["event"]["seq"])
        night = None
        exp, meta = {}, {}
        manual_from = None
        for s in sorted(valid):
            e = valid[s]
            if s == 1:
                night = R.Night(e, compiler); exp[1] = night.responses[1]; meta[1] = {}
                continue
            exp[s] = night.process(e)
            meta[s] = dict(night.last_meta)
            if meta[s].get("multi_match"):
                # decision/reason when >1 rule matches is not defined by the spec -> manual
                meta[s]["manual"] = ["decision", "reason_codes", "actions", "balance_after"]
                if manual_from is None: manual_from = s
            elif manual_from is not None and e["type"] in R.MONEY:
                meta[s]["manual"] = ["decision", "reason_codes", "actions", "balance_after", "facts.account.balance"]
        out_steps = []
        for st in self.steps:
            st = copy.deepcopy(st)
            k = st["kind"]
            def attach(e):
                s = e["seq"]
                d = {"status": exp[s][0], "body": exp[s][1], "money": e["type"] in R.MONEY}
                if meta.get(s, {}).get("manual"): d["manual_fields"] = meta[s]["manual"]
                if s in self.notes: d["note"] = self.notes[s]
                return d
            if k == "send": st["expect"] = attach(st["event"])
            elif k in ("ooo", "rush"): st["expects"] = [attach(e) for e in st["events"]]
            elif k == "dup":
                s = st["event"]["seq"]
                st["expect"] = attach(st["event"]) if s in exp else {"status": 409, "body": {"error": "STALE_SEQ"}}
            elif k == "mismatch":
                s = st["event"]["seq"]
                st["expect"] = {"status": 409, "body": {"error": "STALE_SEQ" if s in dropped else "PAYLOAD_MISMATCH"}}
            elif k == "late": st["expect"] = {"status": 409, "body": {"error": "STALE_SEQ"}}
            elif k == "invalid": st["expect"] = {"status": 400, "body": {"error": st.pop("expect_error")}}
            elif k == "drop": st["expect"] = None
            out_steps.append(st)
        return {"night": self.nid, "session_id": self.sid, "category": self.category, "title": self.title,
                "spec": self.spec, "gap_timeout_ms": self.start["config"]["gap_timeout_ms"], "steps": out_steps}

NIGHTS = []
def night(fn): NIGHTS.append(fn); return fn

from hidden_defs import define_all
define_all(NB, rule, ruleset, L, ALL, ANY, NOT, night)

# Public Night 0 (P-03) texts, compiled as shown in Rule Language §1.7 (used by verify_public.py and the stub)
_P03 = ALL(L("f.mins_since_sim_swap", "lte", 60), L("counterparty.is_new", "eq", True),
           ANY(L("event.amount", "gte", 50000), L("f.out_count_10m", "gte", 1)))
rule("R-ATO-02", 10, "Decline it as an account takeover and freeze the account when three things come together: the customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer has never paid before, and either the amount is at least 50000 Taka or this account already made at least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before this one. Once that matches, don't check any further rules.",
     _P03, "DECLINE", "ACCOUNT_TAKEOVER", freeze=True, stop=True)
rule("R-ATO-03", 20, "If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.",
     ALL(L("f.failed_logins_45m", "gte", 2), L("f.mins_since_sim_swap", "lte", 60)), "HOLD", "ACCOUNT_TAKEOVER")

if __name__ == "__main__":
    built = [fn().build() for fn in NIGHTS]
    json.dump(built, open(os.path.join(HERE, "data", "hidden_nights.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    json.dump(COMPILED, open(os.path.join(HERE, "data", "compiled_lookup.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    n = sum(1 for b in built for s in b["steps"] if s["kind"] != "drop" for _ in (s.get("events") or [0]))
    print(f"{len(built)} nights, {n} deliveries")
