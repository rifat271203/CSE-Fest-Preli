"""The keyword table (Rule Language §2): the one source for parser, LLM prompt, validator and features."""

from dataclasses import dataclass
from typing import Callable

MONEY_IN = frozenset({"SALARY_CREDIT", "REMITTANCE_IN"})
MONEY_OUT = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})
EVENT_TYPES = frozenset(
    {
        "ANALYST_VERDICT", "BENEFICIARY_ADD", "BILL_PAY", "CARD_TXN", "DEVICE_CHANGE", "LOGIN",
        "MFS_CASHOUT", "PASSWORD_RESET", "REMITTANCE_IN", "RULES_UPDATE", "SALARY_CREDIT",
        "SESSION_END", "SESSION_START", "SIM_SWAP", "TRANSFER",
    }
)

DECISIONS = ("APPROVE", "HOLD", "DECLINE")
REASONS = (
    "ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM", "CARD_TESTING",
    "DORMANT_REACTIVATION", "NONE",
)
OPERATORS = ("eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing")

EVENT_FIELDS = {
    "event.type": (
        "The event type: TRANSFER, MFS_CASHOUT, CARD_TXN (a card payment), BILL_PAY, SALARY_CREDIT, REMITTANCE_IN, "
        "LOGIN, SIM_SWAP, DEVICE_CHANGE, PASSWORD_RESET, BENEFICIARY_ADD, ANALYST_VERDICT"
    ),
    "event.amount": "The amount in whole Taka (money events)",
    "event.account_id": "The customer's own account at the bank (money events)",
    "event.customer.id": "The customer",
    "event.customer.segment": "STUDENT, SALARIED, BUSINESS, ELDERLY, EXPAT_FAMILY or GENERAL",
    "event.customer.age_band": "18-25, 26-35, 36-45, 46-59 or 60+",
    "event.customer.account_age_days": "Days since the customer's account was opened",
    "event.customer.last_active_days": "Days since the customer was last active before tonight",
    "event.customer.avg_monthly_out": "The customer's average monthly outgoing amount in Taka",
    "event.customer.home_geo": "The customer's usual city or district",
    "event.geo": "Where this event was made (transfer, MFS cash-out, login)",
    "event.device_id": "The device used (transfer, login, password reset)",
    "event.rail": "The transfer rail: NPSB, BEFTN, RTGS or INTERNAL",
    "event.memo": "Free text the customer wrote on a transfer or MFS cash-out; may be absent or null",
    "event.counterparty.account_id": "The payee's account (transfer)",
    "event.counterparty.bank": "The payee's bank (transfer)",
    "event.counterparty.name": "The payee's name (transfer)",
    "event.counterparty.first_seen": "The date this customer first paid this payee, or null if never (transfer)",
    "event.agent_id": "The MFS agent who paid the cash out",
    "event.card_id": "The card used (card payment)",
    "event.merchant.id": "The merchant (card payment)",
    "event.merchant.category": "What the merchant sells, e.g. GROCERY (card payment)",
    "event.merchant.country": "The merchant's country, e.g. BD (card payment)",
    "event.entry_mode": "How the card was used: ONLINE or POS",
    "event.biller_category": "What kind of bill, e.g. ELECTRICITY (bill payment)",
    "event.source": "Who paid the salary (salary credit)",
    "event.source_country": "Where the remittance came from (incoming remittance)",
    "event.success": "Whether the login worked (login)",
    "event.old_device_id": "The device before the change (device change)",
    "event.new_device_id": "The device after the change (device change)",
    "event.method": "How the password was reset, e.g. SMS_OTP or CALL_CENTER (password reset)",
    "event.beneficiary.account_id": "The account saved as a payee (beneficiary add)",
    "event.beneficiary.bank": "The saved payee's bank (beneficiary add)",
    "event.beneficiary.name": "The saved payee's name (beneficiary add)",
    "event.ref_seq": "The seq of the earlier event the verdict is about (analyst verdict)",
    "event.verdict": "FRAUD or LEGIT (analyst verdict)",
}

BUILTINS = {
    "account.balance": "integer. What the customer could still spend from account_id just before this event. Money-out events only.",
    "txn.hour": "integer. The hour a clock in Dhaka showed when the event happened, 0-23. Money-out events only.",
    "txn.geo_is_home": "boolean. Whether geo is exactly customer.home_geo. Money-out events that carry a geo.",
    "txn.amount_pct_of_monthly_avg": "integer. floor(amount x 100 / max(1, avg_monthly_out)). Money-out events only.",
    "counterparty.is_new": "boolean. Whether this is a transfer to a payee this customer has never paid before (first_seen is null). Transfers only.",
    "counterparty.first_seen_days": "integer. How many days ago, on a Dhaka calendar, the customer first paid this payee. Missing if first_seen is null. Transfers only.",
    "counterparty.confirmed_fraud": "boolean. Whether the analysts have confirmed this payee as a fraudster (a FRAUD verdict on an earlier transfer to it). Transfers only.",
    "counterparty.mins_since_beneficiary_add": "integer. Full minutes since this customer last added this payee as a beneficiary. Missing if never. Transfers only.",
}

OUT = MONEY_OUT  # "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)"
_AMOUNT = "amount"


def _failed(e: dict) -> bool:
    return e.get("success") is False


def _succeeded(e: dict) -> bool:
    return e.get("success") is True


def _big(e: dict) -> bool:
    return type(e.get("amount")) is int and e["amount"] >= 10000


def _small(e: dict) -> bool:
    return type(e.get("amount")) is int and e["amount"] <= 100


def _new_payee(e: dict) -> bool:
    return (e.get("counterparty") or {}).get("first_seen") is None


@dataclass(frozen=True)
class Feature:
    kind: str  # count | sum | max | distinct | latest | mins_since
    types: frozenset[str]
    key: str  # dotted path shared with the current event
    window: int | None = None
    include_current: bool = False
    where: Callable[[dict], bool] | None = None
    field: str | None = None  # distinct / latest / sum / max read this path
    meaning: str = ""


def _f(kind, types, key, window=None, inc=False, where=None, field=None, meaning=""):
    return Feature(kind, frozenset(types), key, window, inc, where, field, meaning)


FEATURES: dict[str, Feature] = {
    "f.agents_90m": _f("distinct", {"MFS_CASHOUT"}, "account_id", 90, True, field="agent_id",
                       meaning="Number of different agent_id among MFS cash-outs of the same account in the 90 minutes before this event; current counts."),
    "f.bills_20m": _f("count", {"BILL_PAY"}, "account_id", 20,
                      meaning="Number of earlier bill payments of the same account in the 20 minutes before this event."),
    "f.card_30m": _f("count", {"CARD_TXN"}, "card_id", 30,
                     meaning="Number of earlier card payments of the same card in the 30 minutes before this event."),
    "f.card_cnt_5m": _f("count", {"CARD_TXN"}, "card_id", 5,
                        meaning="Number of earlier card payments of the same card in the 5 minutes before this event."),
    "f.card_count_10m": _f("count", {"CARD_TXN"}, "card_id", 10,
                           meaning="Number of earlier card payments of the same card in the 10 minutes before this event."),
    "f.card_max_120m": _f("max", {"CARD_TXN"}, "card_id", 120, True, field=_AMOUNT,
                          meaning="Largest amount among card payments of the same card in the 120 minutes before this event; current counts. Missing if none."),
    "f.card_max_30m": _f("max", {"CARD_TXN"}, "card_id", 30, field=_AMOUNT,
                         meaning="Largest amount among earlier card payments of the same card in the 30 minutes before this event. Missing if none."),
    "f.card_txn_15m": _f("count", {"CARD_TXN"}, "card_id", 15,
                         meaning="Number of earlier card payments of the same card in the 15 minutes before this event."),
    "f.cash_count_60m": _f("count", {"MFS_CASHOUT"}, "customer.id", 60,
                           meaning="Number of earlier MFS cash-outs of the same customer in the 60 minutes before this event."),
    "f.cash_max_45m": _f("max", {"MFS_CASHOUT"}, "account_id", 45, field=_AMOUNT,
                         meaning="Largest amount among earlier MFS cash-outs of the same account in the 45 minutes before this event. Missing if none."),
    "f.cashouts_10m": _f("count", {"MFS_CASHOUT"}, "account_id", 10,
                         meaning="Number of earlier MFS cash-outs of the same account in the 10 minutes before this event."),
    "f.cp_senders_30m": _f("distinct", {"TRANSFER"}, "counterparty.account_id", 30, True, field="account_id",
                           meaning="Number of different sender accounts among transfers to the same payee account in the 30 minutes before this event; current counts."),
    "f.cust_amt_60m": _f("sum", {"TRANSFER", "LOGIN"}, "customer.id", 60, field=_AMOUNT,
                         meaning="Sum of amount over earlier transfers or logins of the same customer in the 60 minutes before this event."),
    "f.dev_big_60m": _f("count", {"TRANSFER", "MFS_CASHOUT"}, "device_id", 60, where=_big,
                        meaning="Number of earlier transfers or MFS cash-outs of the same device with amount at least 10000 in the 60 minutes before this event."),
    "f.dev_fail_30m": _f("count", {"LOGIN"}, "device_id", 30, where=_failed,
                         meaning="Number of earlier failed logins of the same device in the 30 minutes before this event."),
    "f.dev_people_60m": _f("distinct", {"LOGIN", "TRANSFER"}, "device_id", 60, field="customer.id",
                           meaning="Number of different customers among earlier logins or transfers of the same device in the 60 minutes before this event."),
    "f.devices_60m": _f("distinct", {"LOGIN"}, "customer.id", 60, field="device_id",
                        meaning="Number of different devices among earlier logins of the same customer in the 60 minutes before this event."),
    "f.failed_25m": _f("count", {"LOGIN"}, "customer.id", 25, where=_failed,
                       meaning="Number of earlier failed logins of the same customer in the 25 minutes before this event."),
    **{
        f"f.failed_logins_{n}m": _f("count", {"LOGIN"}, "customer.id", n, where=_failed,
                                    meaning=f"Number of earlier failed logins of the same customer in the {n} minutes before this event.")
        for n in (20, 30, 45, 60)
    },
    "f.last_memo": _f("latest", {"TRANSFER"}, "account_id", field="memo",
                      meaning="The memo of the latest earlier transfer of the same account. Missing if none or no memo."),
    "f.last_out_memo": _f("latest", {"TRANSFER", "MFS_CASHOUT"}, "account_id", field="memo",
                          meaning="The memo of the latest earlier transfer or MFS cash-out of the same account. Missing if none or no memo."),
    "f.last_reset_method": _f("latest", {"PASSWORD_RESET"}, "customer.id", field="method",
                              meaning="The method of the latest earlier password reset of the same customer. Missing if none."),
    "f.mins_since_device_change": _f("mins_since", {"DEVICE_CHANGE"}, "customer.id",
                                     meaning="Whole minutes since the latest earlier device change of the same customer. Missing if none."),
    "f.mins_since_fail": _f("mins_since", {"LOGIN"}, "customer.id", where=_failed,
                            meaning="Whole minutes since the latest earlier failed login of the same customer. Missing if none."),
    "f.mins_since_login": _f("mins_since", {"LOGIN"}, "customer.id", where=_succeeded,
                             meaning="Whole minutes since the latest earlier successful login of the same customer. Missing if none."),
    "f.mins_since_out": _f("mins_since", OUT, "account_id",
                           meaning="Whole minutes since the latest earlier outgoing payment of the same account. Missing if none."),
    "f.mins_since_reset": _f("mins_since", {"PASSWORD_RESET"}, "customer.id",
                             meaning="Whole minutes since the latest earlier password reset of the same customer. Missing if none."),
    "f.mins_since_sim_swap": _f("mins_since", {"SIM_SWAP"}, "customer.id",
                                meaning="Whole minutes since the latest earlier SIM swap of the same customer. Missing if none."),
    "f.new_device": _f("latest", {"DEVICE_CHANGE"}, "customer.id", field="new_device_id",
                       meaning="The new_device_id of the latest earlier device change of the same customer. Missing if none."),
    "f.out_cnt_60m": _f("count", OUT, "account_id", 60,
                        meaning="Number of earlier outgoing payments of the same account in the 60 minutes before this event."),
    **{
        f"f.out_count_{n}m": _f("count", OUT, "account_id", n,
                                meaning=f"Number of earlier outgoing payments of the same account in the {n} minutes before this event.")
        for n in (10, 15, 20, 25, 30)
    },
    "f.out_new_sum_90m": _f("sum", {"TRANSFER"}, "account_id", 90, where=_new_payee, field=_AMOUNT,
                            meaning="Sum of amount over earlier transfers of the same account to never-paid-before payees in the 90 minutes before this event."),
    "f.out_sum_30m_inc": _f("sum", OUT, "account_id", 30, True, field=_AMOUNT,
                            meaning="Sum of amount over outgoing payments of the same account in the 30 minutes before this event; current counts."),
    **{
        f"f.out_sum_{n}m": _f("sum", OUT, "account_id", n, field=_AMOUNT,
                              meaning=f"Sum of amount over earlier outgoing payments of the same account in the {n} minutes before this event.")
        for n in (15, 30, 60, 90)
    },
    "f.payers_60m": _f("distinct", {"TRANSFER"}, "counterparty.account_id", 60, field="account_id",
                       meaning="Number of different sender accounts among earlier transfers to the same payee account in the 60 minutes before this event."),
    "f.senders_15m": _f("distinct", {"TRANSFER"}, "counterparty.account_id", 15, True, field="account_id",
                        meaning="Number of different sender accounts among transfers to the same payee account in the 15 minutes before this event; current counts."),
    "f.senders_to_cp_60m": _f("distinct", {"TRANSFER"}, "counterparty.account_id", 60, True, field="account_id",
                              meaning="Number of different sender accounts among transfers to the same payee account in the 60 minutes before this event; current counts."),
    "f.small_card_10m": _f("count", {"CARD_TXN"}, "card_id", 10, where=_small,
                           meaning="Number of earlier card payments of the same card with amount at most 100 in the 10 minutes before this event."),
    "f.tr_max_60m": _f("max", {"TRANSFER"}, "account_id", 60, field=_AMOUNT,
                       meaning="Largest amount among earlier transfers of the same account in the 60 minutes before this event. Missing if none."),
}

# Facts echoed in a response's "facts" (event.* and undefined names are not).
REPORTED_FACTS = frozenset(BUILTINS) | frozenset(FEATURES)


def is_known_fact(name: str) -> bool:
    return name in REPORTED_FACTS or name.startswith("event.")
