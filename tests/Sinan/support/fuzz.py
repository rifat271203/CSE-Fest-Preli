"""Random nights for differential fuzzing against the oracle."""

from __future__ import annotations

import copy
import random
from datetime import datetime, timedelta

from support.factory import ABSENT, Night, acct, leaf, not_, rule
from support.oracle import FEATURES, FRAUD_REASONS

SEGMENTS = ["STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"]
AGES = ["18-25", "26-35", "36-45", "46-59", "60+"]
GEOS = ["Dhaka", "Rajshahi", "Khulna", "Sylhet"]
AMOUNTS = [50, 99, 100, 101, 999, 5000, 9999, 10000, 25000, 50000, 120000]
MEMOS = [ABSENT, None, "", "invest bonus", "Lottery PRIZE", "rent", "বিনিয়োগ", "café"]

NUM_FACTS = [n for n, s in FEATURES.items() if s.agg != "last"] + [
    "account.balance", "txn.hour", "txn.amount_pct_of_monthly_avg", "counterparty.first_seen_days",
    "counterparty.mins_since_beneficiary_add", "event.amount", "event.customer.avg_monthly_out",
    "event.customer.last_active_days",
]
BOOL_FACTS = ["counterparty.is_new", "counterparty.confirmed_fraud", "txn.geo_is_home"]
THRESHOLDS = [0, 1, 2, 3, 5, 10, 15, 30, 60, 90, 100, 1000, 10000, 50000]
OTHER_LEAVES = [
    leaf("event.memo", "contains_any", ["bonus", "prize"]),
    leaf("event.memo", "contains_any", ["বিনিয়োগ", "café"]),
    leaf("event.memo", "contains_any", [""]),
    leaf("event.memo", "contains_any", []),
    leaf("event.memo", "is_missing"),
    leaf("event.rail", "in", ["RTGS", "INTERNAL"]),
    leaf("event.rail", "not_in", ["NPSB"]),
    leaf("event.customer.segment", "eq", "ELDERLY"),
    leaf("event.customer.age_band", "eq", "60+"),
    leaf("event.type", "eq", "CARD_TXN"),
    leaf("event.entry_mode", "eq", "ONLINE"),
    leaf("event.merchant.country", "not_in", ["BD"]),
    leaf("f.last_memo", "is_missing"),
    leaf("f.last_out_memo", "contains_any", ["rent"]),
    leaf("f.last_reset_method", "eq", "CALL_CENTER"),
    leaf("f.new_device", "eq", "D-2"),
    leaf("f.risk_score", "gt", 1),
    leaf("f.failed_logins_50m", "gte", 0),
    leaf("counterparty.is_new", "eq", 1),
]


def _leaf(rng: random.Random) -> dict:
    r = rng.random()
    if r < 0.55:
        return leaf(rng.choice(NUM_FACTS), rng.choice(["gt", "gte", "lt", "lte", "eq", "neq"]), rng.choice(THRESHOLDS))
    if r < 0.70:
        return leaf(rng.choice(BOOL_FACTS), rng.choice(["eq", "neq"]), rng.choice([True, False]))
    if r < 0.80:
        return leaf(rng.choice(NUM_FACTS + BOOL_FACTS), "is_missing")
    return copy.deepcopy(rng.choice(OTHER_LEAVES))


def _cond(rng: random.Random, depth: int = 0) -> dict:
    if depth >= 3 or rng.random() < 0.45:
        return _leaf(rng)
    kind = rng.choice(["all", "all", "any", "not"])
    if kind == "not":
        return not_(_cond(rng, depth + 1))
    return {kind: [_cond(rng, depth + 1) for _ in range(rng.choice([0, 1, 2, 2, 3]))]}


def random_rules(rng: random.Random, all_stop: bool) -> list[dict]:
    """all_stop=True makes every rule a stop rule, so at most one rule matches and the
    result never depends on how several matches combine (the spec is silent on that)."""
    ids = rng.sample(["R-1", "R-10", "R-9", "R-a", "R-B", "R-2", "R-ATO", "R-MULE"], rng.randint(1, 5))
    out = []
    for rid in ids:
        decision = rng.choice(["APPROVE", "HOLD", "HOLD", "DECLINE", "DECLINE"])
        reason = "NONE" if decision == "APPROVE" and rng.random() < 0.7 else rng.choice(FRAUD_REASONS)
        out.append(rule(rid, _cond(rng), decision, reason,
                        freeze=decision == "DECLINE" and rng.random() < 0.4,
                        stop=all_stop or rng.random() < 0.3,
                        priority=rng.choice([5, 10, 10, 20]), enabled=rng.random() < 0.9))
    return out


def random_night(seed: int, n_events: int = 80, *, with_rules: bool = True, all_stop: bool = True,
                 gap_ms: int = 1500) -> Night:
    rng = random.Random(seed)
    cids = ["C-1", "C-2", "C-3", "C-4"]
    balances = {c: rng.choice([0, 5000, 20000, 100000, 10**6]) for c in cids}
    profiles = {c: {"segment": rng.choice(SEGMENTS), "age_band": rng.choice(AGES),
                    "avg_monthly_out": rng.choice([0, 3000, 30000]), "last_active_days": rng.choice([0, 1, 200, 400]),
                    "home_geo": rng.choice(GEOS)} for c in cids}
    defaults = [("APPROVE", "NONE")] * 4 + [("HOLD", "NONE"), ("DECLINE", "MULE_ACTIVITY")]
    n = Night(balances, rules=random_rules(rng, all_stop) if with_rules else [],
              default=rng.choice(defaults), capacity=rng.choice([0, 1, 2, 5]), profiles=profiles, gap_ms=gap_ms)
    n.start()
    t = datetime(2026, 12, 10, 22, 30)
    money: list[int] = []
    kinds = (["TRANSFER"] * 25 + ["CARD_TXN"] * 12 + ["MFS_CASHOUT"] * 8 + ["BILL_PAY"] * 5 + ["LOGIN"] * 12
             + ["SALARY_CREDIT"] * 3 + ["REMITTANCE_IN"] * 3 + ["SIM_SWAP"] * 3 + ["DEVICE_CHANGE"] * 2
             + ["PASSWORD_RESET"] * 3 + ["BENEFICIARY_ADD"] * 4 + ["ANALYST_VERDICT"] * 6
             + (["RULES_UPDATE"] * 2 if with_rules else []))
    for _ in range(n_events):
        t += timedelta(seconds=rng.choice([1, 7, 30, 60, 61, 120, 299, 300, 600]))
        kind, c = rng.choice(kinds), rng.choice(cids)
        amount = rng.choice(AMOUNTS)
        if kind == "TRANSFER":
            other = rng.choice([x for x in cids if x != c])
            internal = rng.random() < 0.2
            ev = n.transfer(c, t, amount, to=acct(other) if internal else rng.choice(["X-1", "X-2", "X-3", "X-666"]),
                            rail="INTERNAL" if internal else rng.choice(["NPSB", "BEFTN", "RTGS"]),
                            first_seen=rng.choice([None, None, "2026-12-01", "2026-12-10", "2025-01-01"]),
                            device=rng.choice(["D-1", "D-2", "D-3"]), geo=rng.choice(GEOS), memo=rng.choice(MEMOS))
        elif kind == "CARD_TXN":
            ev = n.card(c, t, rng.choice([20, 50, 100, 101] + AMOUNTS), card=rng.choice([f"K-{c}", "K-S"]),
                        category=rng.choice(["GROCERY", "GAMBLING", "ELECTRONICS"]), country=rng.choice(["BD", "US"]),
                        entry_mode=rng.choice(["ONLINE", "POS"]))
        elif kind == "MFS_CASHOUT":
            ev = n.cashout(c, t, amount, agent=rng.choice(["AG-1", "AG-2", "AG-3", "AG-4"]), geo=rng.choice(GEOS),
                           memo=rng.choice(MEMOS))
        elif kind == "BILL_PAY":
            ev = n.bill(c, t, amount, biller=rng.choice(["ELECTRICITY", "GAS", "WATER"]))
        elif kind == "SALARY_CREDIT":
            ev = n.salary(c, t, amount)
        elif kind == "REMITTANCE_IN":
            ev = n.remit(c, t, amount, country=rng.choice(["AE", "MY", "IT"]))
        elif kind == "LOGIN":
            ev = n.login(c, t, success=rng.random() < 0.5, device=rng.choice(["D-1", "D-2", "D-3"]),
                         geo=rng.choice(GEOS))
        elif kind == "SIM_SWAP":
            ev = n.sim_swap(c, t)
        elif kind == "DEVICE_CHANGE":
            ev = n.device_change(c, t, old="D-1", new=rng.choice(["D-2", "D-3"]))
        elif kind == "PASSWORD_RESET":
            ev = n.password_reset(c, t, method=rng.choice(["SMS_OTP", "CALL_CENTER", "EMAIL"]))
        elif kind == "BENEFICIARY_ADD":
            ev = n.beneficiary_add(c, t, account=rng.choice(["X-1", "X-2", "X-3", "X-666"]))
        elif kind == "ANALYST_VERDICT":
            ref = rng.choice(money) if money and rng.random() < 0.8 else rng.randint(1, n.seq + 3)
            ev = n.verdict(t, ref, rng.choice(["FRAUD", "LEGIT"]))
        else:
            ev = n.rules_update(t, random_rules(rng, all_stop), rng.choice(defaults))
        if ev["type"] in ("TRANSFER", "CARD_TXN", "MFS_CASHOUT", "BILL_PAY"):
            money.append(ev["seq"])
    n.end(t + timedelta(seconds=1))
    return n


def waves(rng: random.Random, events: list[dict], dup_rate: float = 0.15) -> list[list[dict]]:
    """Split into grader-like waves (≤30 events), shuffled, with some exact duplicates mixed in."""
    out, i = [], 0
    while i < len(events):
        size = rng.choice([1, 1, 2, 3, 5, 8, 13, 30])
        wave = list(events[i:i + size])
        wave += [copy.deepcopy(e) for e in wave if rng.random() < dup_rate]
        rng.shuffle(wave)
        out.append(wave)
        i += size
    return out
