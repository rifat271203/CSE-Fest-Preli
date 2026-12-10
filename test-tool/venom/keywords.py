"""The keyword table (Rule Language section 2) as data. Everything else derives from this file."""
from dataclasses import dataclass

OUT = ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY")
IN = ("SALARY_CREDIT", "REMITTANCE_IN")
MONEY = OUT + IN
TYPES = MONEY + ("LOGIN", "DEVICE_CHANGE", "SIM_SWAP", "PASSWORD_RESET", "BENEFICIARY_ADD",
                 "ANALYST_VERDICT", "RULES_UPDATE", "SESSION_START", "SESSION_END")

ACC, CUS, CARD, DEV, CP = "account_id", "customer.id", "card_id", "device_id", "counterparty.account_id"

WHERE = {
    None: lambda e: True,
    "fail": lambda e: e.get("success") is False,
    "ok": lambda e: e.get("success") is True,
    "big": lambda e: (e.get("amount") or 0) >= 10000,
    "small": lambda e: e.get("amount") is not None and e["amount"] <= 100,
    "newcp": lambda e: (e.get("counterparty") or {}).get("first_seen") is None,
}


@dataclass(frozen=True)
class Feat:
    agg: str            # count | distinct | sum | max | last | since
    types: tuple
    key: str
    window: int | None = None
    field: str | None = None
    where: str | None = None
    inc: bool = False   # the current event also counts


def _f():
    c, d, s, m, l, n = "count", "distinct", "sum", "max", "last", "since"
    MFS, CT, TR, LG, BP = ("MFS_CASHOUT",), ("CARD_TXN",), ("TRANSFER",), ("LOGIN",), ("BILL_PAY",)
    F = {
        "agents_90m": Feat(d, MFS, ACC, 90, "agent_id", inc=True),
        "bills_20m": Feat(c, BP, ACC, 20),
        "card_30m": Feat(c, CT, CARD, 30),
        "card_cnt_5m": Feat(c, CT, CARD, 5),
        "card_count_10m": Feat(c, CT, CARD, 10),
        "card_max_120m": Feat(m, CT, CARD, 120, "amount", inc=True),
        "card_max_30m": Feat(m, CT, CARD, 30, "amount"),
        "card_txn_15m": Feat(c, CT, CARD, 15),
        "cash_count_60m": Feat(c, MFS, CUS, 60),
        "cash_max_45m": Feat(m, MFS, ACC, 45, "amount"),
        "cashouts_10m": Feat(c, MFS, ACC, 10),
        "cp_senders_30m": Feat(d, TR, CP, 30, "account_id", inc=True),
        "cust_amt_60m": Feat(s, TR + LG, CUS, 60, "amount"),
        "dev_big_60m": Feat(c, TR + MFS, DEV, 60, where="big"),
        "dev_fail_30m": Feat(c, LG, DEV, 30, where="fail"),
        "dev_people_60m": Feat(d, LG + TR, DEV, 60, "customer.id"),
        "devices_60m": Feat(d, LG, CUS, 60, "device_id"),
        "failed_25m": Feat(c, LG, CUS, 25, where="fail"),
        "last_memo": Feat(l, TR, ACC, field="memo"),
        "last_out_memo": Feat(l, TR + MFS, ACC, field="memo"),
        "last_reset_method": Feat(l, ("PASSWORD_RESET",), CUS, field="method"),
        "mins_since_device_change": Feat(n, ("DEVICE_CHANGE",), CUS),
        "mins_since_fail": Feat(n, LG, CUS, where="fail"),
        "mins_since_login": Feat(n, LG, CUS, where="ok"),
        "mins_since_out": Feat(n, OUT, ACC),
        "mins_since_reset": Feat(n, ("PASSWORD_RESET",), CUS),
        "mins_since_sim_swap": Feat(n, ("SIM_SWAP",), CUS),
        "new_device": Feat(l, ("DEVICE_CHANGE",), CUS, field="new_device_id"),
        "out_cnt_60m": Feat(c, OUT, ACC, 60),
        "out_new_sum_90m": Feat(s, TR, ACC, 90, "amount", "newcp"),
        "out_sum_30m_inc": Feat(s, OUT, ACC, 30, "amount", inc=True),
        "payers_60m": Feat(d, TR, CP, 60, "account_id"),
        "senders_15m": Feat(d, TR, CP, 15, "account_id", inc=True),
        "senders_to_cp_60m": Feat(d, TR, CP, 60, "account_id", inc=True),
        "small_card_10m": Feat(c, CT, CARD, 10, where="small"),
        "tr_max_60m": Feat(m, TR, ACC, 60, "amount"),
    }
    for w in (20, 30, 45, 60):
        F[f"failed_logins_{w}m"] = Feat(c, LG, CUS, w, where="fail")
    for w in (10, 15, 20, 25, 30):
        F[f"out_count_{w}m"] = Feat(c, OUT, ACC, w)
    for w in (15, 30, 60, 90):
        F[f"out_sum_{w}m"] = Feat(s, OUT, ACC, w, "amount")
    return {"f." + k: v for k, v in F.items()}


FEATURES = _f()
BUILTINS = ("account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg",
            "counterparty.is_new", "counterparty.first_seen_days", "counterparty.confirmed_fraud",
            "counterparty.mins_since_beneficiary_add")
ECHOED = set(FEATURES) | set(BUILTINS)

REASONS = ("ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM", "CARD_TESTING",
           "DORMANT_REACTIVATION", "NONE")
