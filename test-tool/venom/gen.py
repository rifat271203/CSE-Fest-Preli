"""Random but legal nights, biased toward window edges, clock edges and type traps."""
from datetime import timedelta

from .english import A, L, N, O, UNKNOWN, fact_type, rule, ruleset
from .keywords import BUILTINS, FEATURES, REASONS

WINDOWS = sorted({f.window for f in FEATURES.values() if f.window})
BANGLA = ["বিনিয়োগ করলে লাভ", "টাকা পাঠাও", "Invest BONUS now", "lottery জিতেছেন", "eid gift", "", "rent"]


def next_time(n, rng):
    """Often land exactly on, one second inside, or one second outside some window of an earlier event."""
    if n.log and rng.random() < .55:
        c = []
        for d in n.log[-14:]:
            if "ts" not in d.ev: continue
            past = n.start_dt(d.ev)
            for w in WINDOWS:
                for x in (-1, 0, 1):
                    t = past + timedelta(seconds=w * 60 + x)
                    if timedelta(0) < t - n.t < timedelta(minutes=12): c.append(t)
        if c: return rng.choice(c)
    return n.t + timedelta(seconds=rng.choice([1, 5, 20, 59, 60, 61, 90, 150, 300]))


def random_event(n, rng):
    """One plausible event. Customers deliberately share devices, payees and agents."""
    p = rng.choice(n.who)
    kw = {"at": next_time(n, rng)}
    devs = [q.dev for q in n.who[:2]]
    amt = rng.choice([1, 50, 99, 100, 101, 500, 1000, 5000, 9999, 10000, 10001, 15000, 25000, 49999, 50000, rng.randrange(1, 60000)])
    geo = rng.choice([p.home, p.home, "Dhaka", p.home.lower(), p.home + " "])
    ty = rng.choices(["TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY", "LOGIN", "SIM_SWAP", "DEVICE_CHANGE", "PASSWORD_RESET",
                      "BENEFICIARY_ADD", "SALARY_CREDIT", "REMITTANCE_IN", "ANALYST_VERDICT"],
                     [30, 10, 14, 7, 12, 3, 3, 3, 5, 3, 3, 7])[0]
    if ty == "TRANSFER":
        day = n.t.date()
        cp = {"account_id": rng.choice(["X-900", "X-901", "X-902"]), "name": rng.choice(["Rakib Traders", "Lucky Agency", "মা স্টোর"]),
              "bank": rng.choice(["Eastern Bank", "City Bank"]),
              "first_seen": rng.choice([None, None, "2026-10-01", day.isoformat(), (day - timedelta(days=1)).isoformat()])}
        others = [q for q in n.who if q is not p]
        if others and rng.random() < .25:
            return n.internal(p, rng.choice(others), amt, device_id=rng.choice(devs), geo=geo, **kw)
        e = n.ev(ty, p, amount=amt, cp=cp, rail=rng.choice(["NPSB", "BEFTN", "RTGS"]), device_id=rng.choice(devs), geo=geo,
                 memo=rng.choice(BANGLA + [None]), **kw)
        if rng.random() < .15: del e["memo"]
        return e
    if ty == "MFS_CASHOUT":
        return n.ev(ty, p, amount=amt, agent_id=rng.choice(["AG-1", "AG-2", "AG-3"]), geo=geo, memo=rng.choice(BANGLA + [None]), **kw)
    if ty == "CARD_TXN":
        return n.ev(ty, p, amount=rng.choice([amt, 20, 100, 101]), entry_mode=rng.choice(["ONLINE", "POS"]),
                    merchant={"id": rng.choice(["M-1", "M-2"]), "category": rng.choice(["GROCERY", "GAMING"]), "country": rng.choice(["BD", "US"])}, **kw)
    if ty == "BILL_PAY": return n.ev(ty, p, amount=amt, biller_category=rng.choice(["ELECTRICITY", "GAS"]), **kw)
    if ty == "LOGIN": return n.ev(ty, p, device_id=rng.choice(devs + ["D-new"]), geo=geo, success=rng.random() < .5, **kw)
    if ty == "BENEFICIARY_ADD":
        return n.ev(ty, p, beneficiary={"account_id": rng.choice(["X-900", "X-901"]), "bank": "City Bank", "name": "x"}, **kw)
    if ty == "PASSWORD_RESET": return n.ev(ty, p, method=rng.choice(["SMS_OTP", "CALL_CENTER"]), **kw)
    if ty in ("SALARY_CREDIT", "REMITTANCE_IN"): return n.ev(ty, p, amount=amt, **kw)
    if ty == "ANALYST_VERDICT":
        return n.verdict(rng.randrange(1, n.seq + 3), rng.choice(["FRAUD", "LEGIT"]), **kw)
    if ty == "DEVICE_CHANGE": return n.ev(ty, p, new_device_id=rng.choice(["D-n1", "D-n2"]), **kw)
    return n.ev(ty, p, **kw)


def random_leaf(rng, f=None):
    pool = list(FEATURES) * 2 + list(BUILTINS) * 4 + ["event.amount"] * 6 + [
        "event.rail", "event.memo", "event.geo", "event.customer.segment", "event.customer.age_band", "event.customer.account_age_days",
        "event.customer.last_active_days", "event.customer.avg_monthly_out", "event.counterparty.bank", "event.counterparty.name",
        "event.merchant.category", "event.merchant.country", "event.entry_mode", "event.biller_category", "event.agent_id"]
    f = f or rng.choice(pool)
    t = fact_type(f)
    if rng.random() < .05: f, t = rng.choice(list(UNKNOWN)), "num"
    if rng.random() < .07: return L(f, "is_missing")
    if t == "bool": return L(f, "eq", rng.random() < .75) if rng.random() < .9 else L(f, "eq", 1)
    if t == "num":
        if "amount" in f or "sum" in f or "max" in f or "amt" in f: v = rng.choice([100, 1000, 5000, 10000, 15000, 25000, 50000])
        elif f == "account.balance": v = rng.choice([1000, 50000, 100000])
        elif "mins" in f: v = rng.choice([1, 5, 10, 20, 30, 60])
        elif f == "txn.hour": v = rng.choice([0, 1, 22, 23])
        elif "pct" in f: v = rng.choice([16, 50, 83, 100])
        elif "days" in f: v = rng.choice([0, 1, 7, 70, 365])
        elif f.endswith("avg_monthly_out"): v = rng.choice([0, 30000])
        else: v = rng.choice([0, 1, 2, 3])
        return L(f, rng.choices(["gte", "lte", "gt", "lt", "eq", "neq"], [6, 4, 3, 2, 1, 1])[0], v)
    vals = {"event.rail": ["NPSB", "BEFTN", "RTGS", "INTERNAL"], "event.geo": ["Dhaka", "Rajshahi"], "event.customer.segment": ["ELDERLY", "SALARIED", "STUDENT"],
            "event.customer.age_band": ["60+", "26-35"], "event.counterparty.bank": ["Eastern Bank", "City Bank"], "event.counterparty.name": ["Lucky Agency", "মা স্টোর"],
            "event.merchant.category": ["GROCERY", "GAMING"], "event.merchant.country": ["BD", "US"], "event.entry_mode": ["ONLINE", "POS"],
            "event.biller_category": ["ELECTRICITY", "GAS"], "event.agent_id": ["AG-1", "AG-2"], "f.last_reset_method": ["SMS_OTP", "CALL_CENTER"],
            "f.new_device": ["D-n1", "D-n2"]}.get(f)
    if vals is None or "memo" in f:
        return L(f, "contains_any", rng.sample(["invest", "BONUS", "বিনিয়োগ", "lottery", "টাকা"], rng.choice([1, 2, 3])))
    op = rng.choice(["eq", "neq", "in", "not_in"])
    return L(f, op, rng.choice(vals) if op in ("eq", "neq") else rng.sample(vals, rng.randrange(1, len(vals))))


def random_cond(rng, depth=2):
    x = rng.random()
    if depth == 0 or x < .25: return random_leaf(rng)
    kids = [random_cond(rng, depth - 1) for _ in range(rng.choice([2, 2, 3]))]
    if x < .65: return A(*kids)
    if x < .9: return O(*kids)
    return N(kids[0])


def random_ruleset(rng, size=5, depth=2):
    rs = []
    for i in range(size):
        dec = rng.choices(["APPROVE", "HOLD", "DECLINE"], [2, 3, 3])[0]
        rs.append(rule(f"R-{i}", rng.choice([10, 20, 20, 30]), A(random_leaf(rng, "event.amount"), random_cond(rng, depth)) if rng.random() < .5 else random_cond(rng, depth),
                       dec, rng.choice(REASONS), freeze=dec == "DECLINE" and rng.random() < .15, stop=rng.random() < .4,
                       enabled=rng.random() < .9, rng=rng))
    return ruleset(*rs)
