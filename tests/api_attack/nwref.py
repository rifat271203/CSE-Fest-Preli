"""Night Watch reference engine (tester's model of the spec).
Used to (a) compute expected responses for hidden nights, (b) power the local stub.
Spec refs: PS = Problem Statement, RL = Rule Language."""
import re, math, unicodedata, copy
from datetime import datetime, date

TYPES = {"ANALYST_VERDICT","BENEFICIARY_ADD","BILL_PAY","CARD_TXN","DEVICE_CHANGE","LOGIN","MFS_CASHOUT",
         "PASSWORD_RESET","REMITTANCE_IN","RULES_UPDATE","SALARY_CREDIT","SESSION_END","SESSION_START","SIM_SWAP","TRANSFER"}
MONEY_IN = {"SALARY_CREDIT","REMITTANCE_IN"}
MONEY_OUT = {"TRANSFER","MFS_CASHOUT","CARD_TXN","BILL_PAY"}
MONEY = MONEY_IN | MONEY_OUT
OUT4 = ["TRANSFER","MFS_CASHOUT","CARD_TXN","BILL_PAY"]
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ACK = {"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}

def is_int(v): return isinstance(v, int) and not isinstance(v, bool)
def is_str(v): return isinstance(v, str)
def is_bool(v): return isinstance(v, bool)
def enum(*vals): return lambda v: isinstance(v, str) and v in vals
def valid_ts(v):
    if not isinstance(v, str) or not TS_RE.match(v): return False
    try: datetime.fromisoformat(v); return True
    except Exception: return False
def valid_date(v):
    if not isinstance(v, str) or not DATE_RE.match(v): return False
    try: date.fromisoformat(v); return True
    except Exception: return False

CUSTOMER = {"id":is_str,"segment":enum("STUDENT","SALARIED","BUSINESS","ELDERLY","EXPAT_FAMILY","GENERAL"),
            "age_band":enum("18-25","26-35","36-45","46-59","60+"),"account_age_days":is_int,
            "last_active_days":is_int,"avg_monthly_out":lambda v: is_int(v) and v>=0,"home_geo":is_str}
POS_AMT = lambda v: is_int(v) and v > 0
FIELDS = {
 "ANALYST_VERDICT": {"ref_seq":is_int,"verdict":enum("FRAUD","LEGIT")},
 "BENEFICIARY_ADD": {"customer":CUSTOMER,"beneficiary":{"account_id":is_str,"bank":is_str,"name":is_str}},
 "BILL_PAY": {"customer":CUSTOMER,"account_id":is_str,"amount":POS_AMT,"biller_category":is_str},
 "CARD_TXN": {"customer":CUSTOMER,"account_id":is_str,"amount":POS_AMT,"card_id":is_str,
              "merchant":{"id":is_str,"category":is_str,"country":is_str},"entry_mode":enum("ONLINE","POS")},
 "DEVICE_CHANGE": {"customer":CUSTOMER,"old_device_id":is_str,"new_device_id":is_str},
 "LOGIN": {"customer":CUSTOMER,"device_id":is_str,"geo":is_str,"success":is_bool},
 "MFS_CASHOUT": {"customer":CUSTOMER,"account_id":is_str,"amount":POS_AMT,"agent_id":is_str,"geo":is_str},
 "PASSWORD_RESET": {"customer":CUSTOMER,"device_id":is_str,"method":is_str},
 "REMITTANCE_IN": {"customer":CUSTOMER,"account_id":is_str,"amount":POS_AMT,"source_country":is_str},
 "RULES_UPDATE": {"rules":lambda v: isinstance(v, dict)},
 "SALARY_CREDIT": {"customer":CUSTOMER,"account_id":is_str,"amount":POS_AMT,"source":is_str},
 "SESSION_END": {},
 "SESSION_START": {"config":lambda v: isinstance(v, dict)},
 "SIM_SWAP": {"customer":CUSTOMER},
 "TRANSFER": {"customer":CUSTOMER,"account_id":is_str,"amount":POS_AMT,"rail":enum("NPSB","BEFTN","RTGS","INTERNAL"),
              "device_id":is_str,"geo":is_str,"counterparty":{"account_id":is_str,"bank":is_str,"name":is_str}},
}

def _check(obj, spec):
    for k, chk in spec.items():
        if k not in obj or obj[k] is None: return "MISSING_FIELD"
        v = obj[k]
        if isinstance(chk, dict):
            if not isinstance(v, dict): return "INVALID_FIELD"
            e = _check(v, chk)
            if e: return e
        elif not chk(v): return "INVALID_FIELD"
    return None

def validate_shape(ev):
    """Returns error code or None (no session/account checks). PS 8.4"""
    if not isinstance(ev, dict): return "MALFORMED_JSON"
    for k in ("session_id","seq","type","ts","received_at"):
        if k not in ev or ev[k] is None: return "MISSING_FIELD"
    if not is_str(ev["session_id"]) or not is_int(ev["seq"]) or ev["seq"] < 1: return "INVALID_FIELD"
    if not is_str(ev["type"]): return "INVALID_FIELD"
    if ev["type"] not in TYPES: return "UNKNOWN_TYPE"
    if not valid_ts(ev["ts"]) or not valid_ts(ev["received_at"]): return "INVALID_FIELD"
    t = ev["type"]
    e = _check(ev, FIELDS[t])
    if e: return e
    if t == "TRANSFER":
        cp = ev["counterparty"]
        if "first_seen" not in cp: return "MISSING_FIELD"   # key required, may be null (PS 7.6)
        if cp["first_seen"] is not None and not valid_date(cp["first_seen"]): return "INVALID_FIELD"
    if t in ("TRANSFER","MFS_CASHOUT") and ev.get("memo") is not None and not is_str(ev["memo"]): return "INVALID_FIELD"
    return None

# ---------------- rule language ----------------
def get_path(ev, path):
    cur = ev
    for p in path.split("."):
        if isinstance(cur, dict) and p in cur: cur = cur[p]
        else: return None
    return cur

def same_type(a, b):
    if is_bool(a) or is_bool(b): return is_bool(a) and is_bool(b)
    if is_int(a) or is_int(b): return is_int(a) and is_int(b)
    if is_str(a) or is_str(b): return is_str(a) and is_str(b)
    return False

def eval_leaf(fv, op, val):
    if op == "is_missing": return fv is None
    if fv is None: return False
    if op in ("eq","neq"):
        if not same_type(fv, val): return False
        return (fv == val) if op == "eq" else (fv != val)
    if op in ("gt","gte","lt","lte"):
        if not is_int(fv) or not is_int(val): return False
        return {"gt":fv>val,"gte":fv>=val,"lt":fv<val,"lte":fv<=val}[op]
    if op in ("in","not_in"):
        if not isinstance(val, list): return False
        hit = any(same_type(fv, x) and fv == x for x in val)
        return hit if op == "in" else not hit
    if op == "contains_any":
        if not is_str(fv) or not isinstance(val, list): return False
        f = unicodedata.normalize("NFC", fv).lower()
        return any(is_str(x) and unicodedata.normalize("NFC", x).lower() in f for x in val)
    return False

def cond_facts(c, out):
    if "fact" in c: out.append(c["fact"])
    elif "all" in c:
        for x in c["all"]: cond_facts(x, out)
    elif "any" in c:
        for x in c["any"]: cond_facts(x, out)
    elif "not" in c: cond_facts(c["not"], out)
    return out

def eval_cond(c, getf):
    if "fact" in c: return eval_leaf(getf(c["fact"]), c["op"], c.get("value"))
    if "all" in c: return all(eval_cond(x, getf) for x in c["all"])
    if "any" in c: return any(eval_cond(x, getf) for x in c["any"])
    if "not" in c: return not eval_cond(c["not"], getf)
    return False

# feature table: name -> (agg, types, key, filter, window, include_current, empty)
def _f(agg, types, key, window, inc=False, flt=None, field=None):
    return dict(agg=agg, types=types, key=key, window=window, inc=inc, flt=flt, field=field)
FAIL = lambda e: e.get("success") is False
FEATURES = {
 "f.agents_90m": _f("distinct",["MFS_CASHOUT"],"account_id",90,True,field="agent_id"),
 "f.bills_20m": _f("count",["BILL_PAY"],"account_id",20),
 "f.card_30m": _f("count",["CARD_TXN"],"card_id",30),
 "f.card_cnt_5m": _f("count",["CARD_TXN"],"card_id",5),
 "f.card_count_10m": _f("count",["CARD_TXN"],"card_id",10),
 "f.card_max_120m": _f("max",["CARD_TXN"],"card_id",120,True),
 "f.card_max_30m": _f("max",["CARD_TXN"],"card_id",30),
 "f.card_txn_15m": _f("count",["CARD_TXN"],"card_id",15),
 "f.cash_count_60m": _f("count",["MFS_CASHOUT"],"customer.id",60),
 "f.cash_max_45m": _f("max",["MFS_CASHOUT"],"account_id",45),
 "f.cashouts_10m": _f("count",["MFS_CASHOUT"],"account_id",10),
 "f.cp_senders_30m": _f("distinct",["TRANSFER"],"counterparty.account_id",30,True,field="account_id"),
 "f.cust_amt_60m": _f("sum",["TRANSFER","LOGIN"],"customer.id",60),
 "f.dev_big_60m": _f("count",["TRANSFER","MFS_CASHOUT"],"device_id",60,flt=lambda e: is_int(e.get("amount")) and e["amount"]>=10000),
 "f.dev_fail_30m": _f("count",["LOGIN"],"device_id",30,flt=FAIL),
 "f.dev_people_60m": _f("distinct",["LOGIN","TRANSFER"],"device_id",60,field="customer.id"),
 "f.devices_60m": _f("distinct",["LOGIN"],"customer.id",60,field="device_id"),
 "f.failed_25m": _f("count",["LOGIN"],"customer.id",25,flt=FAIL),
 "f.last_memo": _f("last",["TRANSFER"],"account_id",None,field="memo"),
 "f.last_out_memo": _f("last",["TRANSFER","MFS_CASHOUT"],"account_id",None,field="memo"),
 "f.last_reset_method": _f("last",["PASSWORD_RESET"],"customer.id",None,field="method"),
 "f.mins_since_device_change": _f("since",["DEVICE_CHANGE"],"customer.id",None),
 "f.mins_since_fail": _f("since",["LOGIN"],"customer.id",None,flt=FAIL),
 "f.mins_since_login": _f("since",["LOGIN"],"customer.id",None,flt=lambda e: e.get("success") is True),
 "f.mins_since_out": _f("since",OUT4,"account_id",None),
 "f.mins_since_reset": _f("since",["PASSWORD_RESET"],"customer.id",None),
 "f.mins_since_sim_swap": _f("since",["SIM_SWAP"],"customer.id",None),
 "f.new_device": _f("last",["DEVICE_CHANGE"],"customer.id",None,field="new_device_id"),
 "f.out_cnt_60m": _f("count",OUT4,"account_id",60),
 "f.out_new_sum_90m": _f("sum",["TRANSFER"],"account_id",90,flt=lambda e: get_path(e,"counterparty.first_seen") is None),
 "f.out_sum_30m_inc": _f("sum",OUT4,"account_id",30,True),
 "f.payers_60m": _f("distinct",["TRANSFER"],"counterparty.account_id",60,field="account_id"),
 "f.senders_15m": _f("distinct",["TRANSFER"],"counterparty.account_id",15,True,field="account_id"),
 "f.senders_to_cp_60m": _f("distinct",["TRANSFER"],"counterparty.account_id",60,True,field="account_id"),
 "f.small_card_10m": _f("count",["CARD_TXN"],"card_id",10,flt=lambda e: is_int(e.get("amount")) and e["amount"]<=100),
 "f.tr_max_60m": _f("max",["TRANSFER"],"account_id",60),
}
for N in (20,30,45,60): FEATURES[f"f.failed_logins_{N}m"] = _f("count",["LOGIN"],"customer.id",N,flt=FAIL)
for N in (10,15,20,25,30): FEATURES[f"f.out_count_{N}m"] = _f("count",OUT4,"account_id",N)
for N in (15,30,60,90): FEATURES[f"f.out_sum_{N}m"] = _f("sum",OUT4,"account_id",N)
BUILTINS = {"account.balance","txn.hour","txn.geo_is_home","txn.amount_pct_of_monthly_avg","counterparty.is_new",
            "counterparty.first_seen_days","counterparty.confirmed_fraud","counterparty.mins_since_beneficiary_add"}
def is_keyword(name):
    return name in FEATURES or name in BUILTINS or name.startswith("event.")

def ts_of(e): return datetime.fromisoformat(e["ts"])

def compute_feature(name, ev, history):
    d = FEATURES[name]
    kv = get_path(ev, d["key"])
    if kv is None: return None
    t = ts_of(ev)
    def qual(e):
        if e["type"] not in d["types"]: return False
        ek = get_path(e, d["key"])
        if ek is None or not (same_type(ek, kv) and ek == kv): return False
        if d["flt"] and not d["flt"](e): return False
        if d["window"] is not None:
            dt = (t - ts_of(e)).total_seconds()
            if dt < 0 or dt > d["window"] * 60: return False
        return True
    pool = [e for e in history if qual(e)]
    if d["inc"] and qual(ev): pool = pool + [ev]
    a = d["agg"]
    if a == "count": return len(pool)
    if a == "sum": return sum(e["amount"] for e in pool if is_int(e.get("amount")))
    if a == "max":
        vals = [e["amount"] for e in pool if is_int(e.get("amount"))]
        return max(vals) if vals else None
    if a == "distinct":
        s = set()
        for e in pool:
            v = get_path(e, d["field"])
            if v is not None: s.add((type(v).__name__, v))
        return len(s)
    if a == "last":
        if not pool: return None
        return get_path(pool[-1], d["field"])
    if a == "since":
        if not pool: return None
        return int((t - ts_of(pool[-1])).total_seconds() // 60)

class Night:
    """State of one session, processing VALID events strictly in seq order."""
    def __init__(self, start_event, compiler, multi_policy="severity"):
        cfg = start_event["config"]
        self.cfg = cfg
        self.compiler = compiler       # function(ruleset)-> list of compiled rules (with priority/enabled) or None
        self.balance = {a["account_id"]: a["balance"] for a in cfg["accounts"]}
        self.frozen = set()
        self.history = []
        self.responses = {}           # seq -> (status, body)
        self.holds = {}               # seq -> dict(open, amount, account, internal_to)
        self.hold_used = {}           # hour bucket -> count
        self.fraud_payees = set()
        self.events_by_seq = {}
        self.multi_policy = multi_policy
        self.rules = None; self.default = cfg["rules"].get("default") if isinstance(cfg.get("rules"), dict) else None
        self.last_meta = {}
        self.history.append(start_event); self.events_by_seq[1] = start_event
        st = self._set_rules(cfg.get("rules"))
        self.responses[1] = st

    def _set_rules(self, ruleset):
        compiled = self.compiler(ruleset)
        if compiled is None:
            if self.rules is None:
                self.rules = []; self.default = ruleset.get("default", {"decision":"APPROVE","reason":"NONE"})
            return (422, {"error":"COMPILATION_FAILED"})
        self.rules = compiled; self.default = ruleset["default"]
        return (200, dict(ACK))

    def builtin(self, name, ev):
        t = ev["type"]; out = t in MONEY_OUT
        if name == "account.balance": return self.balance.get(ev.get("account_id")) if out else None
        if name == "txn.hour": return ts_of(ev).hour if out else None
        if name == "txn.geo_is_home":
            if not out or "geo" not in ev or ev["geo"] is None: return None
            return ev["geo"] == get_path(ev, "customer.home_geo")
        if name == "txn.amount_pct_of_monthly_avg":
            if not out: return None
            return (ev["amount"] * 100) // max(1, ev["customer"]["avg_monthly_out"])
        if t != "TRANSFER": return None
        cp = ev["counterparty"]
        if name == "counterparty.is_new": return cp.get("first_seen") is None
        if name == "counterparty.first_seen_days":
            if cp.get("first_seen") is None: return None
            return (ts_of(ev).date() - date.fromisoformat(cp["first_seen"])).days
        if name == "counterparty.confirmed_fraud": return cp["account_id"] in self.fraud_payees
        if name == "counterparty.mins_since_beneficiary_add":
            cand = [e for e in self.history if e["type"] == "BENEFICIARY_ADD"
                    and get_path(e,"customer.id") == ev["customer"]["id"]
                    and get_path(e,"beneficiary.account_id") == cp["account_id"]]
            if not cand: return None
            return int((ts_of(ev) - ts_of(cand[-1])).total_seconds() // 60)
        return None

    def fact(self, name, ev):
        if name.startswith("event."): return get_path(ev, name[6:])
        if name in BUILTINS: return self.builtin(name, ev)
        if name in FEATURES: return compute_feature(name, ev, self.history)
        return None

    def process(self, ev):
        """ev must be valid and the next seq. Returns (status, body). Stores it."""
        seq = ev["seq"]; t = ev["type"]
        self.last_meta = {"multi_match": False}
        res = self._process(ev)
        self.responses[seq] = res
        self.events_by_seq[seq] = ev
        self.history.append(ev)
        return res

    def _process(self, ev):
        t = ev["type"]
        if t == "RULES_UPDATE": return self._set_rules(ev["rules"])
        if t == "ANALYST_VERDICT": self._verdict(ev); return (200, dict(ACK))
        if t not in MONEY: return (200, dict(ACK))
        acct = ev["account_id"]; amt = ev["amount"]
        def body(dec, codes, matched=None, actions=None, facts=None):
            b = {"decision":dec,"reason_codes":codes,"matched_rules":matched or [],"actions":actions or [],
                 "balance_after": self.balance[acct]}
            if facts is not None: b["facts"] = facts
            b["explanation"] = f"{dec} {codes}"
            return b
        if t in MONEY_IN:
            self.balance[acct] += amt
            return (200, body("APPROVE", ["NONE"]))
        if acct in self.frozen: return (200, body("DECLINE", ["ACCOUNT_FROZEN"]))
        if self.balance[acct] < amt: return (200, body("DECLINE", ["INSUFFICIENT_FUNDS"]))
        # rule engine
        rules = sorted([r for r in self.rules if r.get("enabled", True)], key=lambda r: (r["priority"], r["id"]))
        names = []
        for r in rules:
            for f in cond_facts(r["when"], []):
                if f not in names and not f.startswith("event.") and is_keyword(f): names.append(f)
        cache = {}
        def getf(n):
            if n not in cache: cache[n] = self.fact(n, ev)
            return cache[n]
        facts = {n: getf(n) for n in names}
        matched = []
        for r in rules:
            if eval_cond(r["when"], getf):
                matched.append(r)
                if r["stop"]: break
        if not matched:
            dec = self.default["decision"]; codes = [self.default["reason"]]
        elif len(matched) == 1:
            dec = matched[0]["then"]["decision"]; codes = [matched[0]["then"]["reason"]]
        else:
            self.last_meta["multi_match"] = True
            sev = {"APPROVE":0,"HOLD":1,"DECLINE":2}
            dec = max((m["then"]["decision"] for m in matched), key=lambda d: sev[d])
            codes = []
            for m in matched:
                if m["then"]["decision"] == dec and m["then"]["reason"] not in codes: codes.append(m["then"]["reason"])
        mids = [m["id"] for m in matched]
        actions = []
        if dec == "HOLD":
            hb = ev["ts"][:13]
            if self.hold_used.get(hb, 0) >= self.cfg["hold_capacity_per_hour"]:
                dec = "APPROVE"; codes = ["HOLD_CAPACITY_EXCEEDED"]
            else:
                self.hold_used[hb] = self.hold_used.get(hb, 0) + 1
        if dec == "DECLINE" and any(m["then"]["decision"] == "DECLINE" and m["then"].get("freeze") for m in matched):
            actions = [{"type":"FREEZE","account_id":acct}]; self.frozen.add(acct)
        if dec == "APPROVE":
            self.balance[acct] -= amt
            if t == "TRANSFER" and ev["rail"] == "INTERNAL":
                self.balance[ev["counterparty"]["account_id"]] += amt
        elif dec == "HOLD":
            self.balance[acct] -= amt
            self.holds[ev["seq"]] = {"open": True, "amount": amt, "account": acct,
                                     "internal_to": ev["counterparty"]["account_id"] if t == "TRANSFER" and ev["rail"] == "INTERNAL" else None}
        return (200, body(dec, codes, mids, actions, facts))

    def _verdict(self, ev):
        ref = ev["ref_seq"]; v = ev["verdict"]
        h = self.holds.get(ref)
        if h and h["open"]:
            h["open"] = False
            if v == "FRAUD": self.balance[h["account"]] += h["amount"]
            elif h["internal_to"]: self.balance[h["internal_to"]] += h["amount"]
        tgt = self.events_by_seq.get(ref)
        if v == "FRAUD" and tgt is not None and tgt["type"] == "TRANSFER":
            self.fraud_payees.add(tgt["counterparty"]["account_id"])
