"""Deterministic compiler from spoken-English fraud rules to JSON rule trees.

Standard library only. Rules from the desk are well-formed; unknown facts become
``x.undefined`` and are logged, they are not invented.
"""

from __future__ import annotations

import hashlib
import re
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable

# ---------------------------------------------------------------------------
# Public hooks
# ---------------------------------------------------------------------------

LOG: list[Any] = []
FALLBACK: Callable[[str, list[str]], str | None] | None = None

UNDEFINED_FACT = "x.undefined"

_CACHE: dict[str, dict[str, Any]] = {}
_QUOTES: list[str] = []
_RULE_TEXT: str = ""


class CompilationError(Exception):
    """A rule text could not be structurally parsed."""


# ---------------------------------------------------------------------------
# Enumerations and operator phrases
# ---------------------------------------------------------------------------

RAILS: dict[str, str] = {
    "npsb": "NPSB",
    "beftn": "BEFTN",
    "rtgs": "RTGS",
    "internal": "INTERNAL",
}
SEGMENTS: dict[str, str] = {
    "student": "STUDENT",
    "salaried": "SALARIED",
    "business": "BUSINESS",
    "elderly": "ELDERLY",
    "expat family": "EXPAT_FAMILY",
    "general": "GENERAL",
}
AGE_BANDS: dict[str, str] = {
    "18-25": "18-25",
    "18 to 25": "18-25",
    "26-35": "26-35",
    "26 to 35": "26-35",
    "36-45": "36-45",
    "36 to 45": "36-45",
    "46-59": "46-59",
    "46 to 59": "46-59",
    "60+": "60+",
    "60 or more": "60+",
    "60 or older": "60+",
}
ENTRY_MODES: dict[str, str] = {
    "online": "ONLINE",
    "at a point of sale": "POS",
    "point of sale": "POS",
    "pos": "POS",
}
VERDICTS: dict[str, str] = {"fraud": "FRAUD", "legit": "LEGIT"}

EVENT_TYPES: dict[str, str] = {
    "login": "LOGIN",
    "logins": "LOGIN",
    "device change": "DEVICE_CHANGE",
    "device changes": "DEVICE_CHANGE",
    "sim swap": "SIM_SWAP",
    "sim swaps": "SIM_SWAP",
    "password reset": "PASSWORD_RESET",
    "password resets": "PASSWORD_RESET",
    "beneficiary add": "BENEFICIARY_ADD",
    "beneficiary adds": "BENEFICIARY_ADD",
    "transfer": "TRANSFER",
    "transfers": "TRANSFER",
    "mfs cash-out": "MFS_CASHOUT",
    "mfs cash-outs": "MFS_CASHOUT",
    "mfs cashout": "MFS_CASHOUT",
    "mfs cashouts": "MFS_CASHOUT",
    "card payment": "CARD_TXN",
    "card payments": "CARD_TXN",
    "bill payment": "BILL_PAY",
    "bill payments": "BILL_PAY",
    "salary credit": "SALARY_CREDIT",
    "salary credits": "SALARY_CREDIT",
    "incoming remittance": "REMITTANCE_IN",
    "incoming remittances": "REMITTANCE_IN",
    "remittance": "REMITTANCE_IN",
    "analyst verdict": "ANALYST_VERDICT",
    "analyst verdicts": "ANALYST_VERDICT",
}

# Longer phrases first. Values are (pattern, kind, payload).
OUTCOME_PATTERNS: list[tuple[str, str, Any]] = [
    (r"(?:\band\s+)?don'?t\s+check\s+any\s+further\s+rules", "stop", True),
    (r"(?:\band\s+)?do\s+not\s+check\s+any\s+further\s+rules", "stop", True),
    (r"(?:\band\s+)?keep\s+checking\s+the\s+rest", "stop", False),
    (r"(?:\band\s+)?freeze\s+the\s+account", "freeze", True),
    (r"hold\s+it\s+\(\s*for\s+the\s+analysts\s*\)", "decision", "HOLD"),
    (r"hold\s+it\s+for\s+the\s+analysts", "decision", "HOLD"),
    (r"hold\s+it\b", "decision", "HOLD"),
    (r"approve\s+it", "decision", "APPROVE"),
    (r"decline\s+it", "decision", "DECLINE"),
    (r"as\s+an?\s+account\s+takeover", "reason", "ACCOUNT_TAKEOVER"),
    (r"as\s+a\s+social\s+engineering\s+scam", "reason", "SOCIAL_ENGINEERING_SCAM"),
    (r"as\s+a\s+dormant\s+reactivation", "reason", "DORMANT_REACTIVATION"),
    (r"as\s+mule\s+activity", "reason", "MULE_ACTIVITY"),
    (r"as\s+card\s+testing", "reason", "CARD_TESTING"),
    (r"with\s+no\s+fraud\s+reason", "reason", "NONE"),
]

# Class 1 structural operators, then class 2 comparisons, then class 3 equality.
# Patterns are applied to a single clause; the value group is parsed afterwards.
OPERATOR_PHRASES: list[tuple[str, int, str]] = [
    ("is_missing", 1, r"\b(?:is|are)\s+missing\s+or\s+null\b"),
    ("contains_any", 1, r"\bcontains\s+any\s+of\s+(?P<val>an\s+empty\s+list\b.*)$"),
    ("contains_any", 1, r"\bcontains\s+any\s+of\s+these,?\s*ignoring\s+case\s*:?\s*(?P<val>.+)$"),
    ("not_in", 1, r"\bis\s+none\s+of(?:\s+these)?\s*:?\s*(?P<val>.+)$"),
    ("in", 1, r"\bis\s+one\s+of(?:\s+these)?\s*:?\s*(?P<val>.+)$"),
    ("neq", 1, r"\bis\s+not\s+equal\s+to\s+(?P<val>.+)$"),
    ("neq", 1, r"\bis\s+something\s+other\s+than\s+(?P<val>.+)$"),
    ("eq", 1, r"\bis\s+equal\s+to\s+(?P<val>.+)$"),
    ("eq", 1, r"\bequals\s+(?P<val>.+)$"),
    ("lte", 2, r"(?P<num>-?\d+)\s+(?:minutes?|days?)\s+ago\s+or\s+less\b"),
    ("gte", 2, r"(?P<num>-?\d+)\s*(?:taka|minutes?|days?|times|percent|%)?\s+or\s+more(?:\s+(?:taka|minutes?|days?|times|percent|%))?\b"),
    ("lte", 2, r"(?P<num>-?\d+)\s*(?:taka|minutes?|days?|times|percent|%)?\s+or\s+less(?:\s+(?:taka|minutes?|days?|times|percent|%))?\b"),
    ("gte", 2, r"\bat\s+least\s+(?P<num>-?\d+)\b"),
    ("lte", 2, r"\bno\s+more\s+than\s+(?P<num>-?\d+)\b"),
    ("gt", 2, r"\bmore\s+than\s+(?P<num>-?\d+)\b"),
    ("lt", 2, r"\bless\s+than\s+(?P<num>-?\d+)\b"),
    ("eq", 3, r"\b(?:was\s+)?(?:done\s+)?by\s+(?P<val>«Q\d+»)\s*$"),
    ("eq", 3, r"\bcame\s+from\s+(?P<val>«Q\d+»)\s*$"),
    (
        "eq",
        3,
        r"\b(?:is|was)\s+(?:exactly\s+)?(?P<val>the boolean\s+(?:true|false)|the number\s+-?\d+|the string\s+«Q\d+»|«Q\d+»|60\+|\d{2}-\d{2}|-?\d+(?:\s+taka)?|true|false|null|expat family|npsb|beftn|rtgs|internal|student|salaried|business|elderly|general|online|pos|fraud|legit)(?!\w)",
    ),
]

_OP_WORD_CHECKS: list[tuple[str, str]] = [
    (r"\bor\s+more\b|\bat\s+least\b", "gte"),
    (r"\bor\s+less\b|\bno\s+more\s+than\b", "lte"),
    (r"(?<!no\s)(?<!or\s)\bmore\s+than\b", "gt"),
    (r"(?<!or\s)\bless\s+than\b", "lt"),
    (r"\bis\s+one\s+of\b", "in"),
    (r"\bis\s+none\s+of\b", "not_in"),
    (r"\bcontains\s+any\s+of\b", "contains_any"),
    (r"\b(?:is|are)\s+missing\s+or\s+null\b", "is_missing"),
    (r"\bis\s+not\s+equal\s+to\b|\bis\s+something\s+other\s+than\b", "neq"),
    (r"\bis\s+equal\s+to\b|\bequals\b", "eq"),
]

_CLAUSE_START = re.compile(
    r"(?:the|this|that|it(?:'s)?|its|their|either|both|all|any|whether|there|aged|how|what|they)\b",
    re.IGNORECASE,
)
_NUM_WORD = r"(?:two|three|four|five|six|seven|eight|nine|ten|\d+)"

OUTGOING_EVENTS = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})

# ---------------------------------------------------------------------------
# Feature vocabulary
# keyword, aggregate, events, key, window, windows, current, extra, distinct
# current: True if the current event counts, False if it does not, None if N/A.
# extra: failed | success | big | small | new_payee
# A windows tuple means the keyword contains {N} and only those windows exist.
# ---------------------------------------------------------------------------

_FeatureRow = tuple[str, str, frozenset[str], str, int | None, tuple[int, ...] | None, bool | None, str | None, str | None]

FEATURE_ROWS: list[_FeatureRow] = [
    ("f.agents_90m", "different", frozenset({"MFS_CASHOUT"}), "account", 90, None, True, None, "agent"),
    ("f.bills_20m", "count", frozenset({"BILL_PAY"}), "account", 20, None, False, None, None),
    ("f.card_30m", "count", frozenset({"CARD_TXN"}), "card", 30, None, False, None, None),
    ("f.card_cnt_5m", "count", frozenset({"CARD_TXN"}), "card", 5, None, False, None, None),
    ("f.card_count_10m", "count", frozenset({"CARD_TXN"}), "card", 10, None, False, None, None),
    ("f.card_txn_15m", "count", frozenset({"CARD_TXN"}), "card", 15, None, False, None, None),
    ("f.card_max_120m", "largest", frozenset({"CARD_TXN"}), "card", 120, None, True, None, None),
    ("f.card_max_30m", "largest", frozenset({"CARD_TXN"}), "card", 30, None, False, None, None),
    ("f.cash_count_60m", "count", frozenset({"MFS_CASHOUT"}), "customer", 60, None, False, None, None),
    ("f.cash_max_45m", "largest", frozenset({"MFS_CASHOUT"}), "account", 45, None, False, None, None),
    ("f.cashouts_10m", "count", frozenset({"MFS_CASHOUT"}), "account", 10, None, False, None, None),
    ("f.cp_senders_30m", "different", frozenset({"TRANSFER"}), "payee", 30, None, True, None, "sender"),
    ("f.cust_amt_60m", "sum", frozenset({"TRANSFER", "LOGIN"}), "customer", 60, None, False, None, None),
    ("f.dev_big_60m", "count", frozenset({"TRANSFER", "MFS_CASHOUT"}), "device", 60, None, False, "big", None),
    ("f.dev_fail_30m", "count", frozenset({"LOGIN"}), "device", 30, None, False, "failed", None),
    ("f.dev_people_60m", "different", frozenset({"LOGIN", "TRANSFER"}), "device", 60, None, False, None, "customer"),
    ("f.devices_60m", "different", frozenset({"LOGIN"}), "customer", 60, None, False, None, "device"),
    ("f.failed_25m", "count", frozenset({"LOGIN"}), "customer", 25, None, False, "failed", None),
    ("f.failed_logins_{N}m", "count", frozenset({"LOGIN"}), "customer", None, (20, 30, 45, 60), False, "failed", None),
    ("f.last_memo", "latest", frozenset({"TRANSFER"}), "account", None, None, None, None, None),
    ("f.last_out_memo", "latest", frozenset({"TRANSFER", "MFS_CASHOUT"}), "account", None, None, None, None, None),
    ("f.last_reset_method", "latest", frozenset({"PASSWORD_RESET"}), "customer", None, None, None, None, None),
    ("f.mins_since_device_change", "minutes_since", frozenset({"DEVICE_CHANGE"}), "customer", None, None, None, None, None),
    ("f.mins_since_fail", "minutes_since", frozenset({"LOGIN"}), "customer", None, None, None, "failed", None),
    ("f.mins_since_login", "minutes_since", frozenset({"LOGIN"}), "customer", None, None, None, "success", None),
    ("f.mins_since_out", "minutes_since", OUTGOING_EVENTS, "account", None, None, None, None, None),
    ("f.mins_since_reset", "minutes_since", frozenset({"PASSWORD_RESET"}), "customer", None, None, None, None, None),
    ("f.mins_since_sim_swap", "minutes_since", frozenset({"SIM_SWAP"}), "customer", None, None, None, None, None),
    ("f.new_device", "latest", frozenset({"DEVICE_CHANGE"}), "customer", None, None, None, "new_device", None),
    ("f.out_cnt_60m", "count", OUTGOING_EVENTS, "account", 60, None, False, None, None),
    ("f.out_count_{N}m", "count", OUTGOING_EVENTS, "account", None, (10, 15, 20, 25, 30), False, None, None),
    ("f.out_new_sum_90m", "sum", frozenset({"TRANSFER"}), "account", 90, None, False, "new_payee", None),
    ("f.out_sum_30m_inc", "sum", OUTGOING_EVENTS, "account", 30, None, True, None, None),
    ("f.out_sum_{N}m", "sum", OUTGOING_EVENTS, "account", None, (15, 30, 60, 90), False, None, None),
    ("f.payers_60m", "different", frozenset({"TRANSFER"}), "payee", 60, None, False, None, "sender"),
    ("f.senders_15m", "different", frozenset({"TRANSFER"}), "payee", 15, None, True, None, "sender"),
    ("f.senders_to_cp_60m", "different", frozenset({"TRANSFER"}), "payee", 60, None, True, None, "sender"),
    ("f.small_card_10m", "count", frozenset({"CARD_TXN"}), "card", 10, None, False, "small", None),
    ("f.tr_max_60m", "largest", frozenset({"TRANSFER"}), "account", 60, None, False, None, None),
]

# Fixed tie-break: earlier rows win. Do not reorder casually.
FEATURES: list[dict[str, Any]] = []
for _i, _row in enumerate(FEATURE_ROWS):
    FEATURES.append(
        {
            "keyword": _row[0],
            "aggregate": _row[1],
            "events": _row[2],
            "key": _row[3],
            "window": _row[4],
            "windows": _row[5],
            "current": _row[6],
            "extra": _row[7],
            "distinct": _row[8],
            "priority": 1000 - _i,
        }
    )


# High-precision patterns for facts that are not windowed features.
# First match wins, so keep specific patterns above general ones.
# Add new paraphrases here; they are tried before the generic event-field list.
PRECISE_PATTERNS: list[tuple[str, list[str]]] = [
    (
        "txn.amount_pct_of_monthly_avg",
        [
            r"percentage of (?:the )?(?:customer'?s )?(?:average )?monthly",
            r"percent(?:age)? of the monthly average",
            r"\d+\s+percent\s+or\s+more\s+of\s+the\s+monthly",
            r"as a percentage of",
            r"share in percent",
            r"percent of (?:the )?customer'?s (?:average )?monthly",
        ],
    ),
    (
        "counterparty.mins_since_beneficiary_add",
        [
            r"minutes since (?:the customer |this customer )?(?:last )?added this payee as a beneficiary",
            r"(?:added|saved) (?:the |this )?payee as a beneficiary",
            r"(?:added|saved) as a beneficiary",
            r"minutes since this payee was (?:last )?added as a beneficiary",
        ],
    ),
    (
        "counterparty.first_seen_days",
        [
            r"days ago (?:the |this )?customer first paid",
            r"how many days ago .{0,80}first paid",
            r"days since (?:the |this )?customer first paid",
            r"first paid (?:the|this) payee",
        ],
    ),
    (
        "counterparty.confirmed_fraud",
        [
            r"confirmed (?:the |this )?payee as a fraudster",
            r"confirmed as a fraudster",
            r"payee (?:is|was|as) a fraudster",
            r"fraudster confirmed by",
        ],
    ),
    (
        "counterparty.is_new",
        [
            r"never (?:been )?paid before",
            r"(?:has|have) never paid",
            r"new payee",
            r"payee (?:they|this customer|the customer) (?:has|have) never",
            r"whether the payee is new",
            r"payee is new",
            r"payee being new",
        ],
    ),
    (
        "account.balance",
        [
            r"account balance",
            r"available balance",
            r"\bbalance\b",
            r"could still spend",
            r"still spend from the account",
        ],
    ),
    (
        "txn.hour",
        [
            r"dhaka clock",
            r"hour of the day",
            r"hour .{0,40}dhaka",
        ],
    ),
    (
        "txn.geo_is_home",
        [
            r"exactly the customer'?s (?:usual (?:place|city|district)|home city)",
            r"(?:place|where) it was made is (?:exactly )?the customer'?s (?:home|usual)",
            r"event'?s place is (?:exactly )?the customer'?s usual",
            r"place of (?:this |the )?event is (?:exactly )?the customer'?s usual",
        ],
    ),
    (
        "event.customer.avg_monthly_out",
        [
            r"average monthly outgoing",
            r"sends? out each month",
            r"average amount .{0,40}each month",
        ],
    ),
]

# Event-field synonyms. First match wins.
EVENT_SYNONYMS: list[tuple[str, list[str]]] = [
    ("event.customer.account_age_days", [r"account was opened", r"account age"]),
    ("event.customer.last_active_days", [r"last active", r"last activity"]),
    ("event.customer.home_geo", [r"usual place", r"usual city", r"usual district", r"home city"]),
    ("event.customer.age_band", [r"age band", r"\baged\b"]),
    ("event.customer.segment", [r"\bsegment\b", r"\b(?:student|salaried|business|elderly|expat family|general) customers?\b"]),
    ("event.customer.id", [r"customer'?s id\b", r"\bcustomer id\b", r"customer'?s identifier", r"^(?:the |this )?customer$"]),
    ("event.beneficiary.account_id", [r"beneficiary'?s account", r"account saved as a payee", r"saved payee'?s account"]),
    ("event.beneficiary.bank", [r"beneficiary'?s bank", r"saved payee'?s bank"]),
    ("event.beneficiary.name", [r"beneficiary'?s name", r"saved payee'?s name"]),
    ("event.counterparty.account_id", [r"payee'?s account", r"payee account", r"account receiving the money", r"account of the payee"]),
    ("event.counterparty.bank", [r"(?<!saved )payee'?s bank", r"(?<!saved )payee bank", r"bank of the payee"]),
    ("event.counterparty.name", [r"(?<!saved )payee'?s name", r"(?<!saved )payee name", r"name of the payee"]),
    ("event.counterparty.first_seen", [r"date this customer first paid", r"first paid this payee", r"when the customer first paid", r"first seen"]),
    ("event.merchant.category", [r"merchant'?s category", r"what the merchant sells"]),
    ("event.merchant.country", [r"merchant'?s country"]),
    ("event.merchant.id", [r"\bmerchant id\b", r"\bthe merchant\b"]),
    ("event.entry_mode", [r"entry mode", r"point of sale", r"\bonline\b"]),
    ("event.biller_category", [r"kind of bill", r"biller category", r"\bbiller\b"]),
    ("event.source_country", [r"remittance came from", r"source country"]),
    ("event.source", [r"who(?:ever)? paid the salary", r"salary source"]),
    ("event.old_device_id", [r"old device", r"device before the change"]),
    ("event.new_device_id", [r"device after the change", r"\bnew device\b"]),
    ("event.device_id", [r"device used", r"\bdevice id\b", r"device (?:it|this event) was made (?:on|from|with)"]),
    ("event.method", [r"how the password was reset", r"reset method", r"\bthe method\b", r"password was reset\b"]),
    ("event.success", [r"whether the login", r"the login (?:worked|failed|succeeded)", r"login was successful", r"login succeeded", r"login failed"]),
    ("event.ref_seq", [r"seq of the earlier event", r"\bref seq\b"]),
    ("event.verdict", [r"\bthe verdict\b", r"analysts'? verdict"]),
    ("event.agent_id", [r"mfs agent", r"\bthe agent\b"]),
    ("event.card_id", [r"card used", r"\bcard id\b", r"\bthe card\b"]),
    ("event.rail", [r"\brail\b", r"sent by", r"sent over"]),
    ("event.memo", [r"\bthe memo\b", r"\bmemo\b", r"\bnote on it\b", r"customer'?s note"]),
    ("event.geo", [r"where this event was made", r"place of this event", r"event was made", r"where it was made"]),
    ("event.account_id", [r"own account", r"\baccount id\b", r"money comes from"]),
    ("event.amount", [r"\bthe amount\b", r"\bamount\b", r"\b(?:is |are )?being (?:sent|moved|paid)\b"]),
    ("event.type", [r"\bevent type\b", r"current event is", r"the event is"]),
]


_OPS = "outgoing payments"
# Whole noun phrases for one fact, taken from the keyword table's meanings and common rewordings.
# A clause whose subject is exactly one of these maps to that fact before any scoring.
PHRASE_TABLE: list[tuple[str, list[str]]] = [
    ("event.type", ["the event type"]),
    ("event.amount", ["the amount", "the amount in taka", "this payment's amount", "they are moving", "the amount of money being moved"]),
    ("event.account_id", ["the customer's own account"]),
    ("event.customer.id", ["the customer's identifier", "the customer"]),
    ("event.customer.segment", ["the customer's segment", "the segment the customer belongs to"]),
    ("event.customer.age_band", ["the customer's age band"]),
    ("event.customer.account_age_days", ["the number of days since the customer's account was opened", "the customer's account age in days"]),
    ("event.customer.last_active_days", ["the number of days since the customer was last active before tonight"]),
    ("event.customer.avg_monthly_out", ["the customer's average monthly outgoing amount", "what the customer sends out in an average month in taka"]),
    ("event.customer.home_geo", ["the customer's usual city or district"]),
    ("event.geo", ["the place where this event was made", "the city or district this event was made from"]),
    ("event.device_id", ["the device used for this event"]),
    ("event.rail", ["the transfer rail", "the rail the transfer was sent over"]),
    ("event.memo", ["the memo the customer wrote on this payment", "the customer's free-text memo on this event"]),
    ("event.counterparty.account_id", ["the payee's account"]),
    ("event.counterparty.bank", ["the payee's bank"]),
    ("event.counterparty.name", ["the payee's name"]),
    ("event.counterparty.first_seen", ["the date this customer first paid this payee"]),
    ("event.agent_id", ["the mfs agent who paid the cash out"]),
    ("event.card_id", ["the card used"]),
    ("event.merchant.id", ["the merchant's identifier"]),
    ("event.merchant.category", ["what the merchant sells", "the merchant's category"]),
    ("event.merchant.country", ["the merchant's country", "the country the merchant is in"]),
    ("event.entry_mode", ["how the card was used", "the card's entry mode"]),
    ("event.biller_category", ["the kind of bill", "the bill's category"]),
    ("account.balance", ["what the customer could still spend from the account just before this event", "the available balance on the account just before this payment"]),
    ("txn.hour", ["the hour a clock in dhaka showed when this event happened", "the dhaka clock hour of this payment 0 to 23"]),
    ("txn.geo_is_home", ["whether this payment was made exactly in the customer's usual city or district", "whether geo is exactly customer home_geo"]),
    ("txn.amount_pct_of_monthly_avg", ["the amount as a whole percentage of the customer's average monthly outgoing amount", "this payment's size as a percentage of what the customer sends out in an average month"]),
    ("counterparty.is_new", ["whether this is a transfer to a payee the customer has never paid before", "whether this is a transfer to a payee this customer has never paid before"]),
    ("counterparty.first_seen_days", ["how many days ago on a dhaka calendar the customer first paid this payee", "the number of calendar days in dhaka since the customer first paid this payee"]),
    ("counterparty.confirmed_fraud", ["whether the bank's analysts have confirmed this payee as a fraudster", "whether the analysts have confirmed this payee as a fraudster"]),
    ("counterparty.mins_since_beneficiary_add", ["the number of minutes since this customer last added this payee as a beneficiary", "how many full minutes have passed since the customer last saved this payee as a beneficiary"]),
    ("f.agents_90m", ["the number of different mfs agents that paid cash out of the same account in the 90 minutes before this event counting this one too"]),
    ("f.bills_20m", ["the number of bill payments from the same account in the 20 minutes before this one", "how many bill payments this account made in the 20 minutes before this event"]),
    ("f.card_max_120m", ["the largest card payment on the same card in the 120 minutes before this event counting this one too"]),
    ("f.card_max_30m", ["the largest card payment on the same card in the 30 minutes before this event not counting this one"]),
    ("f.cash_count_60m", ["the number of mfs cash-outs by the same customer in the 60 minutes before this one", "how many mfs cash-outs this customer made in the 60 minutes before this event"]),
    ("f.cash_max_45m", ["the largest mfs cash-out from the same account in the 45 minutes before this event"]),
    ("f.cashouts_10m", ["the number of mfs cash-outs from the same account in the 10 minutes before this one"]),
    ("f.cp_senders_30m", ["the number of different accounts that sent transfers to the same payee account in the 30 minutes before this event counting this one too"]),
    ("f.cust_amt_60m", ["the total amount of the transfers or logins by the same customer in the 60 minutes before this event"]),
    ("f.dev_big_60m", ["the number of transfers or mfs cash-outs of at least 10000 taka made from the same device in the 60 minutes before this event"]),
    ("f.dev_fail_30m", ["the number of failed logins on the same device in the 30 minutes before this event", "how many times a login failed on this same device in the 30 minutes before this event"]),
    ("f.dev_people_60m", ["the number of different customers who logged in or made transfers on the same device in the 60 minutes before this event"]),
    ("f.devices_60m", ["the number of different devices the same customer logged in from in the 60 minutes before this event"]),
    ("f.last_memo", ["the memo on the latest earlier transfer from the same account"]),
    ("f.last_out_memo", ["the memo on the latest earlier transfer or mfs cash-out from the same account"]),
    ("f.last_reset_method", ["the method of the customer's latest password reset", "how the customer's password was last reset tonight"]),
    ("f.mins_since_device_change", ["the number of minutes since the customer's latest device change"]),
    ("f.mins_since_fail", ["the number of minutes since the customer's latest failed login"]),
    ("f.mins_since_login", ["the number of minutes since the customer's latest successful login"]),
    ("f.mins_since_out", ["the number of minutes since the latest outgoing payment from the same account", "the number of minutes since the latest outgoing payment transfer mfs cash-out card payment or bill payment from the same account"]),
    ("f.mins_since_reset", ["the number of minutes since the customer's latest password reset"]),
    ("f.mins_since_sim_swap", ["the number of minutes since the customer's latest sim swap", "how many minutes ago the customer's sim was last swapped"]),
    ("f.new_device", ["the new device from the customer's latest device change"]),
    ("f.out_new_sum_90m", ["the total amount of transfers from the same account to payees the customer had never paid before in the 90 minutes before this event not counting this one"]),
    ("f.out_sum_30m_inc", [f"the total amount of {_OPS} from the same account in the 30 minutes before this event counting this one too"]),
    ("f.payers_60m", ["the number of different accounts that sent transfers to the same payee account in the 60 minutes before this event not counting this one"]),
    ("f.senders_15m", ["the number of different accounts that sent transfers to the same payee account in the 15 minutes before this event counting this one too"]),
    ("f.senders_to_cp_60m", ["the number of different accounts that sent transfers to the same payee account in the 60 minutes before this event counting this one too"]),
    ("f.small_card_10m", ["the number of card payments of no more than 100 taka on the same card in the 10 minutes before this one"]),
    ("f.tr_max_60m", ["the largest transfer from the same account in the 60 minutes before this event"]),
]
for _key, _w in (("card_30m", 30), ("card_cnt_5m", 5), ("card_count_10m", 10), ("card_txn_15m", 15)):
    PHRASE_TABLE.append((f"f.{_key}", [f"the number of card payments on the same card in the {_w} minutes before this one",
                                       f"how many times this card was used to pay in the {_w} minutes before this event"]))
for _key, _w in [("failed_25m", 25)] + [(f"failed_logins_{_n}m", _n) for _n in (20, 30, 45, 60)]:
    PHRASE_TABLE.append((f"f.{_key}", [f"the number of failed logins by the same customer in the {_w} minutes before this event",
                                       f"how many times the customer failed to log in during the {_w} minutes before this event"]))
for _key, _w in [("out_cnt_60m", 60)] + [(f"out_count_{_n}m", _n) for _n in (10, 15, 20, 25, 30)]:
    PHRASE_TABLE.append((f"f.{_key}", [f"the number of {_OPS} from the same account in the {_w} minutes before this one",
                                       f"how many {_OPS} this account made in the {_w} minutes before this event"]))
for _w in (15, 30, 60, 90):
    PHRASE_TABLE.append((f"f.out_sum_{_w}m", [f"the total amount of {_OPS} from the same account in the {_w} minutes before this event not counting this one",
                                              f"the taka total of earlier {_OPS} from this account in the {_w} minutes before this one"]))


def _compile_table(table: list[tuple[str, list[str]]]) -> list[tuple[str, list[re.Pattern[str]]]]:
    return [(kw, [re.compile(p, re.IGNORECASE) for p in pats]) for kw, pats in table]


_PRECISE_RES = _compile_table(PRECISE_PATTERNS)
_PHRASES: dict[str, str] = {}  # filled after the normalising regexes exist (see _normalize_phrase)
_EVENT_RES = _compile_table(EVENT_SYNONYMS)
_OUTCOME_RES = [(re.compile(p, re.IGNORECASE), k, v) for p, k, v in OUTCOME_PATTERNS]
_OP_RES = [(op, cls, re.compile(p, re.IGNORECASE)) for op, cls, p in OPERATOR_PHRASES]


# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------

_QUOTE_RE = re.compile(r"[“\"]([^“”\"]*)[”\"]")
_OUTGOING_PAREN_RE = re.compile(r"(outgoing\s+payments?)\s*\([^)]*\)", re.IGNORECASE)
_PAREN_RE = re.compile(r"\((?!\d+\))([^()]*)\)")  # "(1)" list numbers stay for the list splitter
_ONLY_ONE_RE = re.compile(r"\s*\(there is only one\)", re.IGNORECASE)
# ", this one included," belongs to the clause around it, not a new clause.
_INCLUSION_RE = re.compile(
    r",?\s*\b((?:not\s+)?(?:including|counting)\s+this\s+[\w-]+(?:\s+too)?|this\s+[\w-]+\s+included|excluding\s+this\s+[\w-]+)\s*(?:,|(?=$))",
    re.IGNORECASE,
)
# Amount filters inside a feature ("card payments of 100 Taka or less") are not the comparison.
_NOUN = r"(?:card\s+)?payments?|(?:mfs\s+)?cash-?outs?|transfers?"
_SMALL = r"(?:at\s+most\s+100|no\s+more\s+than\s+100|100(?:\s+taka)?\s+or\s+less)(?:\s+taka)?"
_BIG = r"(?:at\s+least\s+10000|10000(?:\s+taka)?\s+or\s+more)(?:\s+taka)?"
# Either "card payments of 100 Taka or less" or "of at most 100 Taka card payments".
_SMALL_RE = re.compile(rf"\b(?:({_NOUN})\s+of\s+{_SMALL}\b|of\s+{_SMALL}\s+(?=(?:{_NOUN})\b))", re.IGNORECASE)
_BIG_RE = re.compile(rf"\b(?:({_NOUN})\s+of\s+{_BIG}\b|of\s+{_BIG}\s+(?=(?:{_NOUN})\b))", re.IGNORECASE)
_ON_TOP_RE = re.compile(
    r"\bon top of (?:both of (?:those|them)|all of (?:those|them)|those|that)\b",
    re.IGNORECASE,
)


def _mask_quotes(text: str) -> tuple[str, list[str]]:
    """NFC the text, lift quoted spans out, then fold apostrophes outside them."""
    text = unicodedata.normalize("NFC", text)
    quotes: list[str] = []

    def repl(match: re.Match[str]) -> str:
        quotes.append(match.group(1))
        return f"«Q{len(quotes) - 1}»"

    masked = _QUOTE_RE.sub(repl, text)
    masked = masked.replace("’", "'").replace("‘", "'")
    masked = re.sub(r"[ \t]+", " ", masked)
    return masked.strip(), quotes


def _quote_token(token: str) -> str | None:
    match = re.fullmatch(r"«Q(\d+)»", token.strip())
    if not match:
        return None
    return _QUOTES[int(match.group(1))]


def _tidy(text: str) -> str:
    text = text.replace(".", " ")
    text = _ON_TOP_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" ,;:")


def _strip_fillers(text: str) -> str:
    text = re.sub(r"\bonce that matches\b|\bin that case\b|\bwhen you find it\b|^\s*look for this\s*:", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"^\s*(?:if|whenever)\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(
        rf"\bwhen\s+(?=(?:{_NUM_WORD})\s+things\b)",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"^\s*when\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bthen\b", " ", text, flags=re.IGNORECASE)
    text = _tidy(text)
    # Outcome phrases sit next to "and"; drop a conjunction left at either end.
    text = re.sub(r"(?:\s*,?\s*)\b(?:and|or)\b\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^(?:and|or)\b\s*", "", text, flags=re.IGNORECASE)
    return _tidy(text)


# ---------------------------------------------------------------------------
# Outcome
# ---------------------------------------------------------------------------

def _extract_outcome(text: str) -> tuple[str, dict[str, Any]]:
    """Remove the one outcome from ``text``. Raise if no decision is present."""
    found: list[tuple[int, int, str, Any]] = []
    for regex, kind, payload in _OUTCOME_RES:
        for match in regex.finditer(text):
            found.append((match.start(), match.end(), kind, payload))
    found.sort(key=lambda item: (item[0] - item[1], item[0]))
    chosen: list[tuple[int, int, str, Any]] = []
    seen: set[str] = set()
    for start, end, kind, payload in found:
        if kind in seen:
            continue
        if any(not (end <= s2 or start >= e2) for s2, e2, _, _ in chosen):
            continue
        chosen.append((start, end, kind, payload))
        seen.add(kind)
    outcome: dict[str, Any] = {"decision": None, "reason": None, "freeze": False, "stop": None}
    for _, _, kind, payload in chosen:
        if kind == "freeze":
            outcome["freeze"] = True
        else:
            outcome[kind] = payload
    if outcome["decision"] is None or outcome["reason"] is None or outcome["stop"] is None:
        raise CompilationError("no outcome found")
    for start, end, _, _ in sorted(chosen, key=lambda item: item[0], reverse=True):
        text = text[:start] + " " + text[end:]
    return text, outcome


# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------

def _parse_simple(token: str) -> Any:
    """Parse one value, or return the ``_MISSING`` sentinel."""
    raw = token.strip().rstrip(" .,;")
    raw = re.sub(r"\s+\b(?:and|or)\b\s*$", "", raw, flags=re.IGNORECASE).strip()
    raw = re.sub(r"^(?:a|an)\s+", "", raw, flags=re.IGNORECASE)
    raw = re.sub(
        r"\s+(?:taka|minutes?|days?|times|percent|%)\s*$",
        "",
        raw,
        flags=re.IGNORECASE,
    ).strip()
    low = raw.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low == "null":
        return None
    match = re.fullmatch(r"the boolean\s+(true|false)", raw, flags=re.IGNORECASE)
    if match:
        return match.group(1).lower() == "true"
    match = re.fullmatch(r"the number\s+(-?\d+)", raw, flags=re.IGNORECASE)
    if match:
        return int(match.group(1))
    match = re.fullmatch(r"the string\s+(«Q\d+»)", raw, flags=re.IGNORECASE)
    if match:
        quoted = _quote_token(match.group(1))
        if quoted is None:
            return _MISSING
        return quoted
    quoted = _quote_token(raw)
    if quoted is not None:
        return quoted
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if low in RAILS:
        return RAILS[low]
    if low in SEGMENTS:
        return SEGMENTS[low]
    if low in AGE_BANDS:
        return AGE_BANDS[low]
    if low in ENTRY_MODES:
        return ENTRY_MODES[low]
    if low in VERDICTS:
        return VERDICTS[low]
    if re.fullmatch(r"\d{2}-\d{2}|60\+", raw):
        return raw
    if low in EVENT_TYPES:
        return EVENT_TYPES[low]
    return _MISSING


class _MissingType:
    pass


_MISSING = _MissingType()


def _parse_list(token: str) -> list[Any] | _MissingType:
    body = token.strip().rstrip(".")
    body = re.sub(r"\s+\b(?:and|or)\b\s*$", "", body, flags=re.IGNORECASE).strip(" ,")
    if re.search(r"empty list", body, flags=re.IGNORECASE):
        return []
    body = re.sub(r"^(?:these)\s*:\s*", "", body, flags=re.IGNORECASE)
    parts = re.split(r"\s*,\s*|\s+\band\b\s+|\s+\bor\b\s+", body, flags=re.IGNORECASE)
    values: list[Any] = []
    for part in parts:
        part = part.strip(" ,")
        if not part or part.lower() in ("and", "or"):
            continue
        parsed = _parse_simple(part)
        if parsed is _MISSING:
            return _MISSING
        values.append(parsed)
    return values


def _value_for(op: str, match: re.Match[str]) -> Any:
    if op == "is_missing":
        return None
    if op in ("in", "not_in", "contains_any"):
        return _parse_list(match.group("val"))
    if "num" in match.groupdict() and match.group("num"):
        return int(match.group("num"))
    if "val" in match.groupdict() and match.group("val") is not None:
        return _parse_simple(match.group("val"))
    return _MISSING


# ---------------------------------------------------------------------------
# Group splitter
# ---------------------------------------------------------------------------

def _split_clauses(text: str, mode: str) -> list[str]:
    """Split a group on its own conjunction.

    ``and`` / ``list`` split on and (and commas for lists). ``or`` / ``anylist``
    split on or. An or/and is a boundary only when the next word starts a
    clause, so "or more", "or logins" and quoted lists stay intact.
    """
    if mode in ("and", "list"):
        alts = [r",\s*and\s+", r"\s+and\s+"]
    else:
        alts = [r",\s*or\s+", r"\s+or\s+"]
    if mode in ("list", "anylist"):
        alts.extend([r";\s+", r",\s+"])
    sep_re = re.compile("|".join(alts), re.IGNORECASE)
    parts: list[str] = []
    start = 0
    i = 0
    n = len(text)
    # A nested "both ... and ..." / "either ... or ..." owns the next and / or after it.
    open_groups = {"and": 0, "or": 0}
    brackets = 0
    while i < n:
        if text[i] == "[":
            brackets += 1
        elif text[i] == "]":
            brackets -= 1
        if brackets > 0 or text[i] == "]":
            i += 1
            continue
        if i == 0 or text[i - 1] in " ,:;":
            opener = re.match(r"(both|either)\s", text[i:], flags=re.IGNORECASE)
            if opener:
                open_groups["and" if opener.group(1).lower() == "both" else "or"] += 1
        match = sep_re.match(text, i)
        if not match:
            i += 1
            continue
        sep = match.group()
        after = text[match.end() :]
        if re.match(r"\s*or\b", sep, flags=re.IGNORECASE) or sep.strip().lower().startswith("or"):
            if re.match(r"(?:more|less|older|fewer)\b", after, flags=re.IGNORECASE):
                i += 1
                continue
        if not _CLAUSE_START.match(after):
            i += 1
            continue
        word = re.search(r"\b(and|or)\b", sep, flags=re.IGNORECASE)
        if word and open_groups[word.group(1).lower()] > 0:
            open_groups[word.group(1).lower()] -= 1
            i = match.end()
            continue
        parts.append(text[start:i])
        i = match.end()
        start = i
    parts.append(text[start:])
    cleaned: list[str] = []
    for part in parts:
        part = re.sub(r"^(?:and|or)\b\s*", "", part.strip(" ,;"), flags=re.IGNORECASE)
        part = part.strip(" ,;")
        if part:
            cleaned.append(part)
    return cleaned


def _balanced(text: str) -> bool:
    depth = 0
    for ch in text:
        depth += {"[": 1, "]": -1}.get(ch, 0)
        if depth < 0:
            return False
    return depth == 0


def _split_numbered(text: str) -> list[str]:
    """Split "(1) A; (2) B" at the top bracket level and drop the numbers."""
    parts, depth, start = [], 0, 0
    for match in re.finditer(r"[\[\]]|;\s*\(\d+\)\s*", text):
        token = match.group()
        if token == "[":
            depth += 1
        elif token == "]":
            depth -= 1
        elif depth == 0:
            parts.append(text[start : match.start()])
            start = match.end()
    parts.append(text[start:])
    return [re.sub(r"^\s*\(\d+\)\s*", "", part).strip() for part in parts if part.strip()]


def _expand_same(parts: list[str]) -> list[str]:
    """Rewrite "the same in the 5 minutes before is less than 0" from the clause before it."""
    out: list[str] = []
    for part in parts:
        same = re.match(r"^the same in the (\d+) minutes? before(?: this (?:one|event))?\s*(.*)$", part, flags=re.IGNORECASE)
        prev = re.search(r"^(.*?in the )\d+( minutes? before(?: this (?:one|event))?)", out[-1], flags=re.IGNORECASE) if out else None
        if same and prev:
            part = f"{prev.group(1)}{same.group(1)}{prev.group(2)} {same.group(2)}"
        out.append(part)
    return out


def _group(kind: str, parts: list[str], depth: int) -> dict[str, Any]:
    return {kind: [_parse_condition(p, depth + 1) for p in _expand_same(parts)]}


def _parse_condition(text: str, depth: int = 0) -> dict[str, Any]:
    if depth > 12:
        raise CompilationError("unbalanced groups")
    text = _tidy(text)
    text = re.sub(r"^(?:and|or)\b\s*", "", text, flags=re.IGNORECASE).strip()
    if not text:
        raise CompilationError("unbalanced groups")
    if re.fullmatch(
        r"all of an empty list of conditions (?:is|are) met, which is always true",
        text,
        flags=re.IGNORECASE,
    ):
        return {"all": []}
    if re.fullmatch(
        r"any(?: one)? of an empty list of conditions (?:is|are) met, which is never true",
        text,
        flags=re.IGNORECASE,
    ):
        return {"any": []}
    match = re.match(r"^it is not the case that\s+(.+)$", text, flags=re.IGNORECASE | re.DOTALL)
    if match:
        return {"not": _parse_condition(match.group(1), depth + 1)}
    match = re.match(
        r"^(all of these(?:\s+(?:is|are)\s+true)?|any(?: one)? of these(?:\s+(?:is|are)\s+true)?)\s*:\s*\[(.*)\]$",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if match and _balanced(match.group(2)):
        return _group("all" if match.group(1).lower().startswith("all") else "any", _split_numbered(match.group(2)), depth)
    match = re.match(r"^both\s+(.+)$", text, flags=re.IGNORECASE | re.DOTALL)
    if match:
        parts = _split_clauses(match.group(1), "and")
        if len(parts) < 2:
            raise CompilationError("unbalanced groups")
        return _group("all", parts, depth)
    match = re.match(r"^either\s+(.+)$", text, flags=re.IGNORECASE | re.DOTALL)
    if match:
        parts = _split_clauses(match.group(1), "or")
        if len(parts) < 2:
            raise CompilationError("unbalanced groups")
        return _group("any", parts, depth)
    match = re.match(r"^all of these(?:\s+(?:is|are)\s+true)?\s*:\s*(.*)$", text, flags=re.IGNORECASE | re.DOTALL)
    if match:
        parts = _split_clauses(match.group(1), "list")
        return _group("all", parts, depth)
    match = re.match(r"^any(?: one)? of these(?:\s+(?:is|are)\s+true)?\s*:\s*(.*)$", text, flags=re.IGNORECASE | re.DOTALL)
    if match:
        parts = _split_clauses(match.group(1), "anylist")
        return _group("any", parts, depth)
    match = re.match(
        rf"^(?:when\s+)?(?:{_NUM_WORD})\s+things\b[^:]*:\s*(.*)$",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if match:
        parts = _split_clauses(match.group(1), "list")
        if len(parts) < 1:
            raise CompilationError("unbalanced groups")
        return _group("all", parts, depth)
    parts = _split_clauses(text, "list")
    if len(parts) > 1:
        return _group("all", parts, depth)
    # A bare "A, or B" (grouping word left out) still means any.
    alternatives = _split_clauses(text, "or")
    if len(alternatives) > 1:
        return _group("any", alternatives, depth)
    return _parse_leaf(parts[0] if parts else text)


# ---------------------------------------------------------------------------
# Fact signals
# ---------------------------------------------------------------------------

@dataclass
class Signals:
    """Signals pulled out of one clause. Used to score feature keywords."""

    aggregate: str | None = None
    events: frozenset[str] = frozenset()
    key: str | None = None
    window: int | None = None
    current: bool | None = None
    extra: str | None = None
    distinct: str | None = None


def _extract_signals(phrase: str) -> Signals:
    p = phrase.lower()
    sig = Signals()
    window = re.search(r"in the (\d+) minutes? before", p)
    if window:
        sig.window = int(window.group(1))
    if re.search(
        r"(?<!not )(?:including|counting) this [\w-]+|this [\w-]+ included|current event also counts|also counts",
        p,
    ):
        sig.current = True
    elif re.search(
        r"\bearlier\b|\balready\b|does not count|not including|not counting|excluding this",
        p,
    ):
        sig.current = False
    if re.search(r"minutes since|minutes ago|minute ago", p):
        sig.aggregate = "minutes_since"
    elif re.search(r"number of different|how many different|different (?:mfs )?agents|different senders|different (?:sending |sender )?accounts|different customers|different devices", p):
        sig.aggregate = "different"
    elif re.search(r"\bsum of\b|\btotal\b|\bcombined amount\b|\badds? up to\b", p):
        sig.aggregate = "sum"
    elif re.search(r"\blargest\b|\bbiggest\b|\bmaximum\b|\bhighest\b", p):
        sig.aggregate = "largest"
    elif re.search(r"\blatest\b|\bmost recent\b|\blast (?:earlier )?(?:transfer|mfs|outgoing|password|device|card|bill|login|sim)|\bthat (?:device )?change\b", p):
        sig.aggregate = "latest"
    elif re.search(r"\bnumber of\b|\bcount of\b|\bhow many\b|\btimes\b", p):
        sig.aggregate = "count"
    elif sig.window is not None:
        sig.aggregate = "count"
    if re.search(r"different (?:mfs )?agents", p):
        sig.distinct = "agent"
    elif re.search(r"different senders|different (?:sending |sender )?accounts", p):
        sig.distinct = "sender"
    elif re.search(r"different customers", p):
        sig.distinct = "customer"
    elif re.search(r"different devices", p):
        sig.distinct = "device"
    if re.search(r"outgoing payments?", p):
        sig.events = OUTGOING_EVENTS
    else:
        ev: set[str] = set()
        if re.search(r"failed (?:to )?log|unsuccessful logins?|failed logins?", p):
            ev.add("LOGIN")
            sig.extra = "failed"
        elif re.search(r"successful logins?|login that succeeded|logged in successfully", p):
            ev.add("LOGIN")
            sig.extra = "success"
        elif re.search(r"\blogins?\b|\blog in\b|\blogged in\b", p):
            ev.add("LOGIN")
        if re.search(r"sim (?:was |has been )?swapped|sim swaps?", p):
            ev.add("SIM_SWAP")
        if re.search(r"password (?:was |has been )?resets?|password resets?|\bresets?\b", p):
            ev.add("PASSWORD_RESET")
        if re.search(r"device changes?|device (?:was |has been )?changed|changed device", p):
            ev.add("DEVICE_CHANGE")
        if re.search(r"\btransfers?\b", p):
            ev.add("TRANSFER")
        if re.search(r"mfs\s+cash-?outs?|cash-?outs?", p):
            ev.add("MFS_CASHOUT")
        elif re.search(r"\bmfs\b", p):
            ev.add("MFS_CASHOUT")
        if re.search(r"card payments?", p):
            ev.add("CARD_TXN")
        if re.search(r"bill payments?", p):
            ev.add("BILL_PAY")
        if ev == set(OUTGOING_EVENTS):
            sig.events = OUTGOING_EVENTS
        else:
            sig.events = frozenset(ev)
    if sig.extra is None:
        if re.search(r"failed (?:to )?log|unsuccessful logins?|failed logins?", p):
            sig.extra = "failed"
        elif re.search(r"successful logins?", p):
            sig.extra = "success"
    if "of big amount" in p:
        sig.extra = "big"
    if "of small amount" in p:
        sig.extra = "small"
    if sig.distinct == "sender" and not sig.events:
        sig.events = frozenset({"TRANSFER"})
    if re.search(r"never paid|new payees?", p) and sig.aggregate == "sum":
        sig.extra = "new_payee"
    if re.search(r"new device|moved to|switched to|device after", p) and sig.aggregate == "latest":
        sig.extra = "new_device"
        sig.events = sig.events or frozenset({"DEVICE_CHANGE"})
    if re.search(r"(?:same|this) payee", p):
        sig.key = "payee"
    elif re.search(r"(?:same|this) card", p):
        sig.key = "card"
    elif re.search(r"(?:same|this) device", p):
        sig.key = "device"
    elif re.search(r"same account", p):
        sig.key = "account"
    elif re.search(r"same customer", p):
        sig.key = "customer"
    elif re.search(r"\b(?:the|this) customer\b|\btheir\b", p):
        sig.key = "customer"
    elif re.search(r"\b(?:the|this) account\b", p):
        sig.key = "account"
    return sig


def _looks_like_feature(sig: Signals) -> bool:
    if sig.aggregate in ("minutes_since", "latest"):
        return True
    if sig.window is not None and (sig.events or sig.aggregate):
        return True
    if sig.aggregate in ("sum", "largest", "different", "count") and sig.events and (sig.window is not None or sig.key):
        return True
    return False


def _instantiate(feat: dict[str, Any], window: int | None) -> str:
    keyword = str(feat["keyword"])
    if feat["windows"] is not None and window is not None:
        return keyword.replace("{N}", str(window))
    return keyword


def _score(sig: Signals, feat: dict[str, Any]) -> int | str | None:
    """Return a score, ``WIN_MISS`` if only the window is undefined, or None."""
    if sig.aggregate != feat["aggregate"]:
        return None
    if not sig.events or sig.events != feat["events"]:
        return None
    if (sig.distinct or feat["distinct"]) and sig.distinct != feat["distinct"]:
        return None
    if (sig.extra or feat["extra"]) and sig.extra != feat["extra"]:
        return None
    if sig.key and sig.key != feat["key"]:
        return None
    if sig.current is not None and feat["current"] is not None and sig.current != feat["current"]:
        return None
    if feat["windows"] is not None:
        if sig.window is None:
            return None
        if sig.window not in feat["windows"]:
            if sig.key == feat["key"]:
                return "WIN_MISS"
            return None
    elif feat["window"] is not None:
        if sig.window != feat["window"]:
            return None
    elif sig.window is not None:
        return None
    score = 30
    score += 15 if sig.key else 0
    score += 10 if sig.current is not None and feat["current"] == sig.current else 0
    score += 25 if (feat["window"] is not None or feat["windows"] is not None) else 0
    score += 8 if sig.distinct else 0
    score += 8 if sig.extra else 0
    return score


def _low_confidence(fragment: str, keywords: list[str]) -> str:
    LOG.append(("LOW_CONFIDENCE", _RULE_TEXT, fragment.strip(), list(keywords)))
    if FALLBACK is not None:
        alt = FALLBACK(fragment.strip(), list(keywords))
        if isinstance(alt, str) and alt:
            return alt
    return keywords[0]


def _select_feature(sig: Signals, fragment: str) -> str | None:
    scored: list[tuple[int, int, dict[str, Any]]] = []
    window_miss = False
    for feat in FEATURES:
        result = _score(sig, feat)
        if result == "WIN_MISS":
            window_miss = True
            continue
        if isinstance(result, int):
            scored.append((result, int(feat["priority"]), feat))
    if not scored:
        if window_miss:
            LOG.append(("UNDEFINED", _RULE_TEXT, fragment.strip()))
            return UNDEFINED_FACT
        return None
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    best = scored[0][0]
    top = [item for item in scored if item[0] == best]
    # Tie on an unsaid current-event flag: "in the N minutes before this one" alone reads as earlier events only.
    top.sort(key=lambda item: item[2]["current"] is not False)
    keywords = [_instantiate(item[2], sig.window) for item in top]
    if len(keywords) > 1:
        return _low_confidence(fragment, keywords)
    second = scored[1][0] if len(scored) > 1 else None
    if second is not None and best - second < 8 and best < 70:
        return _low_confidence(fragment, keywords + [_instantiate(scored[1][2], sig.window)])
    return keywords[0]


def _first_pattern(table: list[tuple[str, list[re.Pattern[str]]]], text: str) -> str | None:
    for keyword, patterns in table:
        for pattern in patterns:
            if pattern.search(text):
                return keyword
    return None


def _normalize_phrase(text: str) -> str:
    text = text.lower().replace("’", "'")
    for regex, repl in ((_OUTGOING_PAREN_RE, r"\1"), (_PAREN_RE, r" \1 "), (_INCLUSION_RE, r" \1 ")):
        text = regex.sub(repl, text)
    text = _SMALL_RE.sub(lambda m: f"{m.group(1)} of small amount" if m.group(1) else "of small amount ", text)
    text = _BIG_RE.sub(lambda m: f"{m.group(1)} of big amount" if m.group(1) else "of big amount ", text)
    text = re.sub(r"[,.:;]", " ", text)
    text = re.sub(r"\s+(?:is|are|was|were)$", "", re.sub(r"\s+", " ", text).strip())
    return text


def _phrase_fact(fact_phrase: str) -> str | None:
    if not _PHRASES:
        for fact, phrases in PHRASE_TABLE:
            for phrase in phrases:
                _PHRASES.setdefault(_normalize_phrase(phrase), fact)
    return _PHRASES.get(_normalize_phrase(fact_phrase))


def _match_fact(fact_phrase: str, signal_text: str) -> str:
    """Link a clause to one keyword, or ``x.undefined``."""
    known = _phrase_fact(fact_phrase)
    if known:
        return known
    precise = _first_pattern(_PRECISE_RES, signal_text)
    # Days-ago phrasing is the built-in; a bare "first paid" without "days" is the event field.
    if precise == "counterparty.first_seen_days" and not re.search(r"days ago|how many days|days since|number of days", signal_text, re.IGNORECASE):
        precise = None
    # "never paid" inside a sum-over-window is the new-payee feature, not is_new.
    if precise == "counterparty.is_new" and re.search(
        r"\b(?:sum|total amount)\b|\bin the \d+ minutes\b",
        signal_text,
        re.IGNORECASE,
    ):
        precise = None
    if precise and not _looks_like_feature(_extract_signals(signal_text)):
        return precise
    if precise in (
        "counterparty.mins_since_beneficiary_add",
        "counterparty.confirmed_fraud",
        "account.balance",
        "txn.hour",
        "txn.geo_is_home",
        "txn.amount_pct_of_monthly_avg",
        "event.customer.avg_monthly_out",
    ):
        return precise
    sig = _extract_signals(signal_text)
    if _looks_like_feature(sig):
        chosen = _select_feature(sig, fact_phrase or signal_text)
        if chosen:
            return chosen
        LOG.append(("UNDEFINED", _RULE_TEXT, (fact_phrase or signal_text).strip()))
        return UNDEFINED_FACT
    if precise:
        return precise
    synonym = _first_pattern(_EVENT_RES, fact_phrase or signal_text)
    if synonym:
        return synonym
    synonym = _first_pattern(_EVENT_RES, signal_text)
    if synonym:
        return synonym
    LOG.append(("UNDEFINED", _RULE_TEXT, (fact_phrase or signal_text).strip()))
    return UNDEFINED_FACT


# ---------------------------------------------------------------------------
# Full-clause shortcuts (value is part of the wording)
# ---------------------------------------------------------------------------

def _leaf(fact: str, op: str, value: Any) -> dict[str, Any]:
    return {"fact": fact, "op": op, "value": value}


def _map_event_type(text: str) -> dict[str, Any] | None:
    if re.search(r"payee|never paid|amount|minutes|beneficiary|balance", text, re.IGNORECASE):
        return None
    match = re.search(
        r"(?:(?:the|this)\s+)?(?:current\s+)?event\s+is\s+(?:a|an)\s+(.+)$",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        match = re.search(r"^it(?:'s| is)\s+(?:a|an)\s+(.+)$", text, flags=re.IGNORECASE)
    if not match:
        return None
    name = match.group(1).strip().rstrip(" .")
    if name.lower() in EVENT_TYPES and re.fullmatch(r"[a-z][a-z -]*", name, flags=re.IGNORECASE):
        return _leaf("event.type", "eq", EVENT_TYPES[name.lower()])
    return None


def _map_full_clause(text: str) -> dict[str, Any] | None:
    typed = _map_event_type(text)
    if typed:
        return typed
    # An explicit comparison ("... is false", "equals the number 1", "is missing or null") goes through the operator path.
    if re.search(
        r"\b(?:is|are|equals|equal to|exactly)\s+(?:true|false|null|the number|the string|the boolean)\b"
        r"|\b(?:is|are)\s+missing\s+or\s+null\b|\bis\s+(?:one|none)\s+of\b|\bis\s+not\s+equal\s+to\b|\bsomething\s+other\s+than\b",
        text,
        flags=re.IGNORECASE,
    ):
        return None
    seg = r"(student|salaried|business|elderly|expat family|general)"
    match = re.fullmatch(rf"(?:the|this) customer is (?:from )?(?:an? )?{seg}(?: customer)?", text, flags=re.IGNORECASE) or re.search(
        rf"\b(?:from|by|for) an? {seg} customer$", text, flags=re.IGNORECASE
    )
    if match:
        return _leaf("event.customer.segment", "eq", SEGMENTS[match.group(1).lower()])
    if re.search(r"\b(?:used|made|paid)\s+online\b", text, flags=re.IGNORECASE) and not re.search(
        r"\bis\s+(?:one|none)\s+of\b", text, flags=re.IGNORECASE
    ):
        return _leaf("event.entry_mode", "eq", "ONLINE")
    match = re.search(
        r"(?:place|where) (?:it|this event) was made is (not )?(?:exactly )?(?:the )?customer'?s (?:home city|usual (?:city|district|place))$",
        text,
        flags=re.IGNORECASE,
    )
    if match:
        return _leaf("txn.geo_is_home", "eq", match.group(1) is None)
    if re.fullmatch(r"(?:the |this )?payee is new|it'?s a transfer to a payee who is new to (?:this|the) customer", text, flags=re.IGNORECASE):
        return _leaf("counterparty.is_new", "eq", True)
    match = re.search(
        r"\bmade (?:exactly )?(in|at|from|outside(?: of)?) (?:the )?customer'?s (?:home city|usual (?:city|district|place)(?: or district)?)",
        text,
        flags=re.IGNORECASE,
    )
    if match:
        return _leaf("txn.geo_is_home", "eq", not match.group(1).lower().startswith("outside"))
    match = re.search(r"sent (?:by|over|via)\s+(npsb|beftn|rtgs|internal)\b", text, flags=re.IGNORECASE)
    if match and not re.search(r"\bis one of\b|\bis none of\b", text, flags=re.IGNORECASE):
        return _leaf("event.rail", "eq", match.group(1).upper())
    for phrase, band in (
        (r"aged\s+60\s+or\s+(?:more|older)", "60+"),
        (r"aged\s+18\s*(?:-|to)\s*25", "18-25"),
        (r"aged\s+26\s*(?:-|to)\s*35", "26-35"),
        (r"aged\s+36\s*(?:-|to)\s*45", "36-45"),
        (r"aged\s+46\s*(?:-|to)\s*59", "46-59"),
        (r"age band(?:\s+is)?\s+18\s*(?:-|to)\s*25", "18-25"),
        (r"age band(?:\s+is)?\s+26\s*(?:-|to)\s*35", "26-35"),
        (r"age band(?:\s+is)?\s+36\s*(?:-|to)\s*45", "36-45"),
        (r"age band(?:\s+is)?\s+46\s*(?:-|to)\s*59", "46-59"),
        (r"age band(?:\s+is)?\s+60\s*\+", "60+"),
    ):
        if re.search(phrase, text, flags=re.IGNORECASE):
            return _leaf("event.customer.age_band", "eq", band)
    if re.search(r"at a point of sale|point of sale", text, flags=re.IGNORECASE) and not re.search(
        r"\bis one of\b", text, flags=re.IGNORECASE
    ):
        if re.search(r"entry mode|card was used|used at", text, flags=re.IGNORECASE) or re.fullmatch(
            r".*(?:at a point of sale|point of sale).*", text, flags=re.IGNORECASE
        ):
            if not re.search(r"\bis\s+(?:one|none|not|equal|missing)\b", text, flags=re.IGNORECASE):
                if re.search(r"point of sale", text, flags=re.IGNORECASE) and not re.search(
                    r"«Q\d+»", text
                ):
                    return _leaf("event.entry_mode", "eq", "POS")
    if re.fullmatch(r"(?:for )?(student|salaried|business|elderly|expat family|general) customers", text, flags=re.IGNORECASE):
        word = re.fullmatch(
            r"(?:for )?(student|salaried|business|elderly|expat family|general) customers",
            text,
            flags=re.IGNORECASE,
        )
        assert word is not None
        return _leaf("event.customer.segment", "eq", SEGMENTS[word.group(1).lower()])
    if re.search(r"exactly the customer'?s usual|event'?s place is", text, flags=re.IGNORECASE):
        value = False if re.search(r"\bnot\b", text, flags=re.IGNORECASE) else True
        return _leaf("txn.geo_is_home", "eq", value)
    if re.search(
        r"confirmed (?:the |this )?payee as a fraudster|payee is a confirmed fraudster|fraudster confirmed by|confirmed as a fraudster",
        text,
        flags=re.IGNORECASE,
    ):
        if not re.search(r"\bequals\b|\bthe number\b", text, flags=re.IGNORECASE):
            value = False if re.search(r"\bnot\b", text, flags=re.IGNORECASE) else True
            return _leaf("counterparty.confirmed_fraud", "eq", value)
    if re.search(r"never (?:been )?paid before|(?:has|have) never paid|payee they have never paid", text, flags=re.IGNORECASE):
        if not re.search(r"\b(?:sum|total amount)\b|\bin the \d+ minutes\b|\bequals\b|\bthe number\b", text, flags=re.IGNORECASE):
            return _leaf("counterparty.is_new", "eq", True)
    if re.fullmatch(r"the login failed", text, flags=re.IGNORECASE):
        return _leaf("event.success", "eq", False)
    if re.fullmatch(r"the login (?:worked|succeeded)", text, flags=re.IGNORECASE):
        return _leaf("event.success", "eq", True)
    return None


def _find_operator(text: str) -> tuple[str, Any, int, int] | None:
    """Pick the comparison in a clause. Higher operator class wins; else the rightmost."""
    found: list[tuple[int, int, int, str, Any]] = []
    for op, cls, regex in _OP_RES:
        for match in regex.finditer(text):
            if op == "gt" and text[max(0, match.start() - 3) : match.start()].lower().endswith("no "):
                continue
            if op == "eq" and cls == 3:
                value = _parse_simple(match.group("val"))
                if value is _MISSING:
                    continue
                # "is 50000 Taka or more" is a boundary, not equality.
                tail = text[match.end() :]
                if re.match(r"\s*(?:taka|minutes?|days?|times|percent|%)?\s+or\s+(?:more|less)\b", tail, flags=re.IGNORECASE):
                    continue
                if re.match(r"\s+or\s+(?:more|less)\b", text[match.start() :], flags=re.IGNORECASE):
                    continue
            else:
                value = _value_for(op, match)
                if value is _MISSING:
                    continue
            found.append((cls, match.start(), match.end() - match.start(), op, value, match.start(), match.end()))  # type: ignore[arg-type]
    if not found:
        return None
    class1 = [item for item in found if item[0] == 1]
    pool = class1 or [item for item in found if item[0] == 2] or found
    # Rightmost start, then longest span.
    pool.sort(key=lambda item: (item[1], item[2]), reverse=True)
    best = pool[0]
    return best[3], best[4], best[5], best[6]


def _parse_leaf(text: str) -> dict[str, Any]:
    text = _tidy(text)
    mapped = _map_full_clause(text)
    if mapped:
        return mapped
    found = _find_operator(text)
    if not found:
        LOG.append(("UNDEFINED", _RULE_TEXT, text))
        return _leaf(UNDEFINED_FACT, "eq", True)
    op, value, start, end = found
    fact_phrase = _tidy(text[:start] + " " + text[end:])
    fact = _match_fact(fact_phrase, text)
    return _leaf(fact, op, value)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def _walk(cond: dict[str, Any]) -> list[dict[str, Any]]:
    if "fact" in cond:
        return [cond]
    if "all" in cond:
        out: list[dict[str, Any]] = []
        for child in cond["all"]:
            out.extend(_walk(child))
        return out
    if "any" in cond:
        out = []
        for child in cond["any"]:
            out.extend(_walk(child))
        return out
    if "not" in cond:
        return _walk(cond["not"])
    return []


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _tree_ints(cond: dict[str, Any]) -> list[int]:
    nums: list[int] = []
    for leaf in _walk(cond):
        value = leaf["value"]
        if _is_int(value):
            nums.append(value)
        elif isinstance(value, list):
            nums.extend(item for item in value if _is_int(item))
    return nums


def _tree_strings(cond: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for leaf in _walk(cond):
        value = leaf["value"]
        if isinstance(value, str):
            found.append(value)
        elif isinstance(value, list):
            found.extend(item for item in value if isinstance(item, str))
    return found


def _validate(masked: str, cond: dict[str, Any], outcome: dict[str, Any]) -> None:
    """Log structural disagreements. Never raises."""
    notes: list[str] = []
    if outcome["decision"] is None or outcome["reason"] is None or outcome["stop"] is None:
        notes.append("outcome incomplete")
    decisions = len(re.findall(r"\b(?:approve|hold|decline)\s+it\b", masked, flags=re.IGNORECASE))
    if decisions != 1:
        notes.append("expected exactly one decision")
    reasons = 0
    for phrase in (
        r"account takeover",
        r"mule activity",
        r"social engineering scam",
        r"card testing",
        r"dormant reactivation",
        r"no fraud reason",
    ):
        reasons += len(re.findall(phrase, masked, flags=re.IGNORECASE))
    if reasons != 1:
        notes.append("expected exactly one reason")
    if outcome["stop"] not in (True, False):
        notes.append("stop is not set")
    bare = re.sub(r"«Q\d+»", " ", masked)
    occupied: list[tuple[int, int]] = []
    windows: list[int] = []
    for match in re.finditer(r"in the (\d+) minutes? before", bare, flags=re.IGNORECASE):
        windows.append(int(match.group(1)))
        occupied.append(match.span(1))
    for match in re.finditer(r"(\d+)\s+things\b", bare, flags=re.IGNORECASE):
        occupied.append(match.span(1))
    for match in re.finditer(r"aged?\s+(\d+)\s*(?:-|to)\s*(\d+)", bare, flags=re.IGNORECASE):
        occupied.append(match.span(1))
        occupied.append(match.span(2))
    for match in re.finditer(r"(\d{2})\s*-\s*(\d{2})", bare):
        occupied.append(match.span(1))
        occupied.append(match.span(2))
    for match in re.finditer(r"aged?\s+(60)\s+or\s+(?:more|older)", bare, flags=re.IGNORECASE):
        occupied.append(match.span(1))
    for match in re.finditer(r"(60)\s*\+", bare):
        occupied.append(match.span(1))
    tree_ints = _tree_ints(cond)
    tree_counts = Counter(tree_ints)
    for match in re.finditer(r"at least\s+(10000)\b|at most\s+(100)\b", bare, flags=re.IGNORECASE):
        number = int(next(g for g in match.groups() if g))
        if number not in tree_counts:
            occupied.append(match.span(1) if match.group(1) else match.span(2))
    values: list[int] = []
    for match in re.finditer(r"-?\d+", bare):
        if any(start <= match.start() < end or start < match.end() <= end for start, end in occupied):
            continue
        # Skip a digit run that is only the tail of a longer token we already classified.
        if any(match.start() == start and match.end() == end for start, end in occupied):
            continue
        values.append(int(match.group()))
    value_counts = Counter(values)
    for number, count in value_counts.items():
        if tree_counts[number] < count:
            # The same integer may be a window and a value; windows were removed.
            notes.append(f"value {number} missing from tree")
    for number in tree_ints:
        if number not in value_counts:
            notes.append(f"tree value {number} is not a comparison in the text")
    for window in windows:
        if window in tree_ints and window not in value_counts:
            notes.append(f"window {window} was emitted as a value")
    for quote in _QUOTES:
        if quote not in _tree_strings(cond):
            notes.append(f"quoted string missing from tree: {quote}")
    # Operator words, ignoring age-band "or more" and feature-filter "at least 10000".
    check_text = bare
    check_text = re.sub(r"aged?\s+60\s+or\s+(?:more|older)", " ", check_text, flags=re.IGNORECASE)
    check_text = re.sub(r"at least\s+10000", " ", check_text, flags=re.IGNORECASE)
    check_text = re.sub(r"at most\s+100\b", " ", check_text, flags=re.IGNORECASE)
    ops = {leaf["op"] for leaf in _walk(cond)}
    for pattern, op in _OP_WORD_CHECKS:
        if re.search(pattern, check_text, flags=re.IGNORECASE) and op not in ops:
            notes.append(f"operator word for {op} not reflected in the tree")
    for note in notes:
        LOG.append(("VALIDATION", _RULE_TEXT, note))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _compile_text(text: str) -> dict[str, Any]:
    global _QUOTES, _RULE_TEXT
    masked, quotes = _mask_quotes(text)
    _QUOTES = quotes
    _RULE_TEXT = masked
    body, outcome = _extract_outcome(masked)
    body = _ONLY_ONE_RE.sub("", body)
    body = re.sub(r",\s*(on a dhaka calendar)\s*,", r" \1 ", body, flags=re.IGNORECASE)
    body = _OUTGOING_PAREN_RE.sub(r"\1", body)
    body = _PAREN_RE.sub(r" \1 ", body)
    body = _INCLUSION_RE.sub(r" \1 ", body)
    body = _SMALL_RE.sub(lambda m: f"{m.group(1)} of small amount" if m.group(1) else "of small amount ", body)
    body = _BIG_RE.sub(lambda m: f"{m.group(1)} of big amount" if m.group(1) else "of big amount ", body)
    body = _strip_fillers(body)
    if not body.strip():
        raise CompilationError("no outcome found")
    if body.count("(") != body.count(")"):
        raise CompilationError("unbalanced groups")
    condition = _parse_condition(body)
    _validate(masked, condition, outcome)
    return {
        "when": condition,
        "then": {
            "decision": outcome["decision"],
            "reason": outcome["reason"],
            "freeze": bool(outcome["freeze"]),
        },
        "stop": outcome["stop"],
    }


def compile_rule(rule: dict[str, Any]) -> dict[str, Any]:
    """Compile one rule object. Copies ``id``, and ``priority`` / ``enabled`` when present."""
    text = str(rule.get("text", ""))
    digest = hashlib.sha256(unicodedata.normalize("NFC", text).encode("utf-8")).hexdigest()
    if FALLBACK is None and digest in _CACHE:
        body = _copy_body(_CACHE[digest])
    else:
        body = _compile_text(text)
        if FALLBACK is None:
            _CACHE[digest] = _copy_body(body)
    compiled: dict[str, Any] = {"id": rule["id"]}
    if "priority" in rule:
        compiled["priority"] = rule["priority"]
    if "enabled" in rule:
        compiled["enabled"] = rule["enabled"]
    compiled["when"] = body["when"]
    compiled["then"] = body["then"]
    compiled["stop"] = body["stop"]
    return compiled


def parse(text: str) -> dict[str, Any]:
    """App entry point: ``{"when", "then", "stop"}`` for one rule text.

    Raises CompilationError when the sentence has no outcome or broken grouping (the caller then asks the LLM).
    Facts the keyword table does not define come back as ``x.undefined`` and always read as missing.
    """
    compiled = compile_rule({"id": "", "text": text})
    return {"when": compiled["when"], "then": compiled["then"], "stop": compiled["stop"]}


def _copy_body(body: dict[str, Any]) -> dict[str, Any]:
    import copy

    return copy.deepcopy(body)


def compile_ruleset(ruleset: dict[str, Any]) -> dict[str, Any]:
    """Compile every rule. Unknown phrases do not raise; a broken shape does."""
    return {
        "version": ruleset["version"],
        "default": dict(ruleset["default"]),
        "rules": [compile_rule(rule) for rule in ruleset.get("rules", [])],
    }


def facts_read(compiled_ruleset: dict[str, Any]) -> set[str]:
    """Fact keywords read by enabled rules, excluding ``event.*`` and ``x.undefined``."""
    found: set[str] = set()
    for rule in compiled_ruleset["rules"]:
        if rule.get("enabled", True) is False:
            continue
        for leaf in _walk(rule["when"]):
            fact = str(leaf["fact"])
            if fact == UNDEFINED_FACT or fact.startswith("event."):
                continue
            found.add(fact)
    return found


# ---------------------------------------------------------------------------
# Self-tests
# ---------------------------------------------------------------------------

_T1 = (
    "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee "
    "they have never paid before, and on top of both of those either the amount is 50000 Taka or more "
    "or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments "
    "or bill payments) in the 10 minutes before this one, then decline it as an account takeover, "
    "freeze the account, and don't check any further rules."
)
_T2 = (
    "Decline it as an account takeover and freeze the account when three things come together: "
    "the customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer "
    "has never paid before, and either the amount is at least 50000 Taka or this account already made "
    "at least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill payment) in the 10 minutes "
    "before this one. Once that matches, don't check any further rules."
)
_T3 = (
    "If the customer has failed to log in 2 or more times in the 45 minutes before this event, "
    "and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, "
    "and keep checking the rest."
)

_ATO = {
    "all": [
        {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
        {"fact": "counterparty.is_new", "op": "eq", "value": True},
        {
            "any": [
                {"fact": "event.amount", "op": "gte", "value": 50000},
                {"fact": "f.out_count_10m", "op": "gte", "value": 1},
            ]
        },
    ]
}


def _wrap(clause: str, *, decision: str = "decline it as card testing", stop: str = "and keep checking the rest") -> str:
    return f"If {clause}, then {decision}, {stop}."


def _fact_of(clause: str) -> str:
    compiled = compile_rule({"id": "P", "priority": 1, "enabled": True, "text": _wrap(clause)})
    when = compiled["when"]
    if "fact" not in when:
        return f"<not a leaf: {when}>"
    return str(when["fact"])


def _rule(text: str, rule_id: str = "R", priority: int = 1, enabled: bool = True) -> dict[str, Any]:
    return compile_rule({"id": rule_id, "priority": priority, "enabled": enabled, "text": text})


def _run_tests() -> int:
    passed = 0
    failed = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal passed, failed
        if ok:
            print(f"PASS {name}")
            passed += 1
        else:
            print(f"FAIL {name} {detail}")
            failed += 1

    r1 = _rule(_T1, "R-ATO-02", 10, True)
    check("test1 id/priority/enabled", r1["id"] == "R-ATO-02" and r1["priority"] == 10 and r1["enabled"] is True)
    check("test1 when", r1["when"] == _ATO, str(r1["when"]))
    check(
        "test1 then/stop",
        r1["then"] == {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True} and r1["stop"] is True,
        str(r1["then"]),
    )
    r2 = _rule(_T2, "R-ATO-02", 10, True)
    check("test2 when", r2["when"] == _ATO, str(r2["when"]))
    check(
        "test2 then/stop",
        r2["then"] == {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True} and r2["stop"] is True,
    )
    r3 = _rule(_T3, "R-ATO-03", 20, True)
    check(
        "test3 when",
        r3["when"]
        == {
            "all": [
                {"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
                {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
            ]
        },
        str(r3["when"]),
    )
    check(
        "test3 then/stop",
        r3["then"] == {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False} and r3["stop"] is False,
    )

    # Curly apostrophes must compile to the same tree.
    curly = _T1.replace("'", "’")
    check("curly apostrophes", _rule(curly, "R-ATO-02")["when"] == _ATO)

    samples: list[tuple[str, str, dict[str, Any]]] = [
        ("gt", _wrap('the amount is more than 10'), {"fact": "event.amount", "op": "gt", "value": 10}),
        ("lt", _wrap("the amount is less than 10"), {"fact": "event.amount", "op": "lt", "value": 10}),
        ("neq", _wrap('the rail is not equal to "NPSB"'), {"fact": "event.rail", "op": "neq", "value": "NPSB"}),
        (
            "neq other",
            _wrap('the rail is something other than "RTGS"'),
            {"fact": "event.rail", "op": "neq", "value": "RTGS"},
        ),
        (
            "in",
            _wrap('the rail is one of "NPSB", "BEFTN"'),
            {"fact": "event.rail", "op": "in", "value": ["NPSB", "BEFTN"]},
        ),
        (
            "not_in one",
            _wrap('the merchant\'s country is none of these: "BD"'),
            {"fact": "event.merchant.country", "op": "not_in", "value": ["BD"]},
        ),
        (
            "contains_any",
            _wrap('the memo contains any of these, ignoring case: "cash", "bonus"'),
            {"fact": "event.memo", "op": "contains_any", "value": ["cash", "bonus"]},
        ),
        (
            "is_missing",
            _wrap("the memo is missing or null"),
            {"fact": "event.memo", "op": "is_missing", "value": None},
        ),
        (
            "empty in",
            _wrap("the rail is one of an empty list of values, which is never true"),
            {"fact": "event.rail", "op": "in", "value": []},
        ),
        (
            "bangla",
            _wrap('the memo is "নগদ টাকা"'),
            {"fact": "event.memo", "op": "eq", "value": "নগদ টাকা"},
        ),
        (
            "the number 1",
            _wrap("whether the payee is new equals the number 1"),
            {"fact": "counterparty.is_new", "op": "eq", "value": 1},
        ),
        (
            "is_new true",
            _wrap("the payee has never been paid before"),
            {"fact": "counterparty.is_new", "op": "eq", "value": True},
        ),
        (
            "the string 7000",
            _wrap('the amount is the string "7000"'),
            {"fact": "event.amount", "op": "eq", "value": "7000"},
        ),
        (
            "curly quotes",
            "If the memo is “Cash”, then approve it with no fraud reason, and keep checking the rest.",
            {"fact": "event.memo", "op": "eq", "value": "Cash"},
        ),
    ]
    for name, text, leaf in samples:
        got = _rule(text)["when"]
        check(name, got == leaf, str(got))

    empty_all = _rule(
        "If all of an empty list of conditions are met, which is always true, "
        "then approve it with no fraud reason, and keep checking the rest."
    )
    check("empty all", empty_all["when"] == {"all": []}, str(empty_all["when"]))
    empty_any = _rule(
        "If any one of an empty list of conditions are met, which is never true, "
        "then decline it as mule activity, and keep checking the rest."
    )
    check("empty any", empty_any["when"] == {"any": []}, str(empty_any["when"]))

    nested = _rule(
        _wrap(
            'it is not the case that both the amount is more than 5 and either the rail is one of "NPSB", "BEFTN" '
            'or the memo is "Cash"'
        )
    )
    check(
        "not + both + either",
        nested["when"]
        == {
            "not": {
                "all": [
                    {"fact": "event.amount", "op": "gt", "value": 5},
                    {
                        "any": [
                            {"fact": "event.rail", "op": "in", "value": ["NPSB", "BEFTN"]},
                            {"fact": "event.memo", "op": "eq", "value": "Cash"},
                        ]
                    },
                ]
            }
        },
        str(nested["when"]),
    )
    listed = _rule(
        _wrap(
            'all of these: the amount is at least 3, the hour on a Dhaka clock is 2 or less, '
            'and any one of these: the rail is "INTERNAL", or the memo is missing or null'
        )
    )
    check(
        "all of these / any one of these",
        listed["when"]
        == {
            "all": [
                {"fact": "event.amount", "op": "gte", "value": 3},
                {"fact": "txn.hour", "op": "lte", "value": 2},
                {
                    "any": [
                        {"fact": "event.rail", "op": "eq", "value": "INTERNAL"},
                        {"fact": "event.memo", "op": "is_missing", "value": None},
                    ]
                },
            ]
        },
        str(listed["when"]),
    )

    reasons = [
        ("approve it with no fraud reason", "APPROVE", "NONE", False),
        ("decline it as an account takeover", "DECLINE", "ACCOUNT_TAKEOVER", False),
        ("decline it as mule activity", "DECLINE", "MULE_ACTIVITY", False),
        ("hold it for the analysts as a social engineering scam", "HOLD", "SOCIAL_ENGINEERING_SCAM", False),
        ("decline it as card testing", "DECLINE", "CARD_TESTING", False),
        ("decline it as a dormant reactivation", "DECLINE", "DORMANT_REACTIVATION", False),
    ]
    for spoken, decision, reason, freeze in reasons:
        text = f"If the amount is 1 or more, then {spoken}, and keep checking the rest."
        then = _rule(text)["then"]
        check(
            f"reason {reason}",
            then == {"decision": decision, "reason": reason, "freeze": freeze} and _rule(text)["stop"] is False,
            str(then),
        )
    frozen = _rule(
        "If the amount is more than 1, decline it as mule activity, freeze the account, and don't check any further rules."
    )
    check("decline freeze stop", frozen["then"]["freeze"] is True and frozen["stop"] is True)
    no_freeze = _rule("Decline it as mule activity, and keep checking the rest, when the amount is less than 5.")
    check(
        "outcome first, decline without freeze",
        no_freeze["then"] == {"decision": "DECLINE", "reason": "MULE_ACTIVITY", "freeze": False}
        and no_freeze["when"] == {"fact": "event.amount", "op": "lt", "value": 5},
        str(no_freeze),
    )
    check("outcome last still parses", _rule(_wrap("the amount is 4 or more"))["when"]["value"] == 4)

    undefined = _rule(
        "If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
        "from the same account in the 12 minutes before this one is 1 or more, "
        "decline it as card testing, and keep checking the rest."
    )
    check(
        "undefined window",
        undefined["when"] == {"fact": UNDEFINED_FACT, "op": "gte", "value": 1},
        str(undefined["when"]),
    )
    check(
        "undefined logged",
        any(entry[0] == "UNDEFINED" and "12 minutes" in entry[2] for entry in LOG),
    )
    risk = _rule(_wrap("the risk score is 10 or more"))
    check("undefined concept", risk["when"]["fact"] == UNDEFINED_FACT and risk["when"]["op"] == "gte")

    disabled = compile_ruleset(
        {
            "version": "R-9",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "OFF",
                    "priority": 1,
                    "enabled": False,
                    "text": "If the account balance is 5 or more, decline it as card testing, and keep checking the rest.",
                },
                {
                    "id": "ON",
                    "priority": 2,
                    "enabled": True,
                    "text": "If the amount is 5 or more, and the customer's SIM was swapped 9 minutes ago or less, "
                    "hold it (for the analysts) as card testing, and keep checking the rest.",
                },
            ],
        }
    )
    check("disabled copied", disabled["rules"][0]["enabled"] is False and disabled["rules"][0]["priority"] == 1)
    check("facts_read skips disabled and event.*", facts_read(disabled) == {"f.mins_since_sim_swap"})
    check("ruleset version/default", disabled["version"] == "R-9" and disabled["default"]["decision"] == "APPROVE")

    # Tie: 60-minute distinct senders, current-event flag not said.
    global FALLBACK
    _CACHE.clear()
    before = len(LOG)
    ambiguous = "the number of different senders among transfers to the same payee in the 60 minutes before this one is 3 or more"
    tied = _rule(_wrap(ambiguous))
    fresh = LOG[before:]
    low = [entry for entry in fresh if entry[0] == "LOW_CONFIDENCE"]
    check("low confidence tie logged", len(low) == 1 and set(low[0][3]) >= {"f.payers_60m", "f.senders_to_cp_60m"}, str(low))
    _CACHE.clear()
    FALLBACK = lambda _fragment, candidates: "f.payers_60m" if "f.payers_60m" in candidates else None
    forced = _fact_of(ambiguous)
    check("fallback chooses", forced == "f.payers_60m", forced)
    FALLBACK = None
    _CACHE.clear()
    explicit_yes = _fact_of(
        "the number of different senders among transfers to the same payee in the 60 minutes before this one, including this one, is 3 or more"
    )
    explicit_no = _fact_of(
        "the number of different senders among earlier transfers to the same payee in the 60 minutes before this one is 3 or more"
    )
    check("current counts disambiguates", explicit_yes == "f.senders_to_cp_60m" and explicit_no == "f.payers_60m", f"{explicit_yes} {explicit_no}")

    check("aged 60 or more", _fact_of("the customer is aged 60 or more") == "event.customer.age_band")
    check("sent by RTGS", _rule(_wrap("it was sent by RTGS"))["when"] == {"fact": "event.rail", "op": "eq", "value": "RTGS"})
    try:
        compile_rule({"id": "BAD", "text": "the amount is 1 or more and nothing else"})
        check("raises without outcome", False)
    except CompilationError:
        check("raises without outcome", True)
    try:
        compile_rule({"id": "BAD2", "text": "If both the amount is more than 1, decline it as card testing, and keep checking the rest."})
        check("raises on unbalanced both", False)
    except CompilationError:
        check("raises on unbalanced both", True)

    # Two paraphrases for every concrete keyword.
    for keyword, phrases in _paraphrases():
        got = [_fact_of(p) for p in phrases]
        check(f"paraphrase {keyword}", got == [keyword, keyword], str(list(zip(phrases, got))))

    # Speed: 10 distinct rules, cold cache.
    _CACHE.clear()
    ruleset = {
        "version": "R-speed",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {
                "id": f"S{i}",
                "priority": i,
                "enabled": True,
                "text": _wrap(
                    f"the number of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) "
                    f"of the same account in the {n} minutes before this one is {i + 1} or more"
                ),
            }
            for i, n in enumerate((10, 15, 20, 25, 30, 10, 15, 20, 25, 30))
        ],
    }
    started = time.perf_counter()
    compiled = compile_ruleset(ruleset)
    elapsed_ms = (time.perf_counter() - started) * 1000
    check("ten rules under 50ms", elapsed_ms < 50 and len(compiled["rules"]) == 10, f"{elapsed_ms:.1f} ms")
    # Cached second pass should be faster still and identical.
    again = compile_ruleset(ruleset)
    check("cache stable", again["rules"][0]["when"] == compiled["rules"][0]["when"])

    print(f"\n{passed} passed, {failed} failed")
    return failed


def _paraphrases() -> list[tuple[str, list[str]]]:
    """Two spoken clauses per keyword. Neither clause contains the keyword."""
    cases: list[tuple[str, list[str]]] = []
    event_order = ["LOGIN", "DEVICE_CHANGE", "SIM_SWAP", "PASSWORD_RESET", "TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"]
    event_words = {
        "LOGIN": "logins",
        "DEVICE_CHANGE": "device changes",
        "SIM_SWAP": "SIM swaps",
        "PASSWORD_RESET": "password resets",
        "TRANSFER": "transfers",
        "MFS_CASHOUT": "MFS cash-outs",
        "CARD_TXN": "card payments",
        "BILL_PAY": "bill payments",
    }

    def events_phrase(events: frozenset[str]) -> str:
        if events == OUTGOING_EVENTS:
            return "outgoing payments (transfers, MFS cash-outs, card payments or bill payments)"
        ordered = [event_words[name] for name in event_order if name in events]
        if len(ordered) == 1:
            return ordered[0]
        return " or ".join(ordered)

    def extra_phrase(extra: str | None, events: frozenset[str], aggregate: str) -> str:
        if extra == "failed":
            return "failed "
        if extra == "success":
            return "successful "
        if extra == "big":
            return "of at least 10000 Taka "
        if extra == "small":
            return "of at most 100 Taka "
        if extra == "new_payee":
            return "to payees never paid before "
        return ""

    for feat in FEATURES:
        windows = list(feat["windows"]) if feat["windows"] else [feat["window"]]
        for window in windows:
            keyword = _instantiate(feat, window)
            ev = events_phrase(feat["events"])
            extra = extra_phrase(feat["extra"], feat["events"], feat["aggregate"])
            key = feat["key"]
            if feat["aggregate"] == "minutes_since":
                subject = ev[:-1] if ev.endswith("s") else ev
                if feat["extra"] == "failed":
                    subject = "failed login"
                elif feat["extra"] == "success":
                    subject = "successful login"
                first = f"the minutes since the latest {subject} of the same {key} is 9 or less"
                second = f"the latest {subject} of the same {key} was 9 minutes ago or less"
            elif feat["aggregate"] == "latest":
                if keyword == "f.last_memo":
                    first = 'the memo of the latest earlier transfer of the same account is "rent"'
                    second = 'the latest earlier transfer memo of the same account is "fees"'
                elif keyword == "f.last_out_memo":
                    first = 'the memo of the latest earlier transfer or MFS cash-out of the same account is "rent"'
                    second = 'the latest earlier transfer or MFS cash-out memo of the same account is "fees"'
                elif keyword == "f.last_reset_method":
                    first = 'the method of the latest earlier password reset of the same customer is "SMS_OTP"'
                    second = 'the latest earlier password reset method of the same customer is "CALL_CENTER"'
                else:
                    first = 'the new device id of the latest earlier device change of the same customer is "D-1"'
                    second = 'the latest earlier device change new device id of the same customer is "D-2"'
            elif feat["aggregate"] == "different":
                noun = {"agent": "MFS agents", "sender": "senders", "customer": "customers", "device": "devices"}[feat["distinct"]]
                include = ", including this one" if feat["current"] else ""
                earlier = "" if feat["current"] else "earlier "
                include2 = " counting this event" if feat["current"] else ""
                earlier2 = "" if feat["current"] else "already "
                first = (
                    f"the number of different {noun} among {earlier}{ev} of the same {key} "
                    f"in the {window} minutes before this one{include} is 2 or more"
                )
                second = (
                    f"how many different {noun} among {earlier2}{ev} of the same {key} "
                    f"in the {window} minutes before this event{include2} is at least 2"
                )
            elif feat["aggregate"] == "sum":
                include = ", including this one" if feat["current"] else ""
                earlier = "" if feat["current"] else "earlier "
                include2 = " counting this event" if feat["current"] else ""
                earlier2 = "" if feat["current"] else "already "
                first = (
                    f"the sum of amounts of {earlier}{extra}{ev} of the same {key} "
                    f"in the {window} minutes before this one{include} is 500 or more"
                )
                second = (
                    f"the total amount of {earlier2}{extra}{ev} of the same {key} "
                    f"in the {window} minutes before this event{include2} is at least 500"
                )
            elif feat["aggregate"] == "largest":
                include = ", including this one" if feat["current"] else ""
                earlier = "" if feat["current"] else "earlier "
                include2 = " counting this event" if feat["current"] else ""
                earlier2 = "" if feat["current"] else "already "
                first = (
                    f"the largest amount among {earlier}{ev} of the same {key} "
                    f"in the {window} minutes before this one{include} is 500 or more"
                )
                second = (
                    f"the biggest amount among {earlier2}{ev} of the same {key} "
                    f"in the {window} minutes before this event{include2} is at least 500"
                )
            else:
                include = ", including this one" if feat["current"] else ""
                earlier = "" if feat["current"] else "earlier "
                include2 = " counting this event" if feat["current"] else ""
                earlier2 = "" if feat["current"] else "already "
                first = (
                    f"the number of {earlier}{extra}{ev} of the same {key} "
                    f"in the {window} minutes before this one{include} is 2 or more"
                )
                second = (
                    f"the count of {earlier2}{extra}{ev} of the same {key} "
                    f"in the {window} minutes before this event{include2} is at least 2"
                )
            cases.append((keyword, [first, second]))

    # Built-ins and event fields: two clauses each, same fact.
    fixed = {
        "account.balance": [
            "the account balance is 100 or more",
            "what the customer could still spend from the account just before this event is at least 100",
        ],
        "txn.hour": [
            "the hour on a Dhaka clock is 8 or less",
            "the hour of the day (Dhaka) is no more than 8",
        ],
        "txn.geo_is_home": [
            "the event's place is exactly the customer's usual place",
            "the place of this event is exactly the customer's usual place",
        ],
        "txn.amount_pct_of_monthly_avg": [
            "the amount as a percentage of the customer's average monthly outgoing amount is 40 or more",
            "the amount is 40 percent or more of the monthly average",
        ],
        "counterparty.is_new": [
            "it's a transfer to a payee they have never paid before",
            "a payee this customer has never paid before",
        ],
        "counterparty.first_seen_days": [
            "how many days ago the customer first paid this payee is 4 or less",
            "the days ago this customer first paid this payee is no more than 4",
        ],
        "counterparty.confirmed_fraud": [
            "analysts confirmed this payee as a fraudster",
            "this payee is a fraudster confirmed by the analysts",
        ],
        "counterparty.mins_since_beneficiary_add": [
            "the minutes since the customer last added this payee as a beneficiary is 12 or less",
            "minutes since the customer added this payee as a beneficiary are no more than 12",
        ],
        "event.type": [
            "the current event is a transfer",
            "the event is a login",
        ],
        "event.amount": [
            "the amount is 10 or more",
            "the amount is at least 10",
        ],
        "event.account_id": [
            'the customer\'s own account is "A-1"',
            'the account id is "A-2"',
        ],
        "event.customer.id": [
            'the customer\'s id is "C-1"',
            'the customer id is "C-2"',
        ],
        "event.customer.segment": [
            "the customer's segment is elderly",
            "the customer segment is salaried",
        ],
        "event.customer.age_band": [
            "the customer's age band is 26-35",
            "the customer is aged 18 to 25",
        ],
        "event.customer.account_age_days": [
            "the days since the customer's account was opened is 30 or more",
            "the account age in days is at least 30",
        ],
        "event.customer.last_active_days": [
            "the days since the customer was last active is 3 or more",
            "days since last active is at least 3",
        ],
        "event.customer.avg_monthly_out": [
            "the customer's average monthly outgoing amount is 1000 or more",
            "the average monthly outgoing amount is at least 1000",
        ],
        "event.customer.home_geo": [
            'the customer\'s usual place is "Dhaka"',
            'the customer\'s usual city is "Rajshahi"',
        ],
        "event.geo": [
            'where this event was made is "Dhaka"',
            'the place of this event is "Khulna"',
        ],
        "event.device_id": [
            'the device used is "D-1"',
            'the device id is "D-2"',
        ],
        "event.rail": [
            'the rail is "RTGS"',
            "sent by NPSB",
        ],
        "event.memo": [
            'the memo is "Cash"',
            'the memo is "GROCERY"',
        ],
        "event.counterparty.account_id": [
            'the payee\'s account is "X-1"',
            'the payee account is "X-2"',
        ],
        "event.counterparty.bank": [
            'the payee\'s bank is "Eastern Bank"',
            'the payee bank is "Pubali"',
        ],
        "event.counterparty.name": [
            'the payee\'s name is "Rakib"',
            'the payee name is "Karim"',
        ],
        "event.counterparty.first_seen": [
            "the date this customer first paid this payee is missing or null",
            "when the customer first paid this payee is missing or null",
        ],
        "event.agent_id": [
            'the MFS agent is "AG-1"',
            'the agent is "AG-2"',
        ],
        "event.card_id": [
            'the card used is "CARD-1"',
            'the card id is "CARD-2"',
        ],
        "event.merchant.id": [
            'the merchant is "M-1"',
            'the merchant id is "M-2"',
        ],
        "event.merchant.category": [
            'the merchant\'s category is "GROCERY"',
            'what the merchant sells is "FUEL"',
        ],
        "event.merchant.country": [
            'the merchant\'s country is "BD"',
            'the merchant\'s country is "AE"',
        ],
        "event.entry_mode": [
            "the entry mode is online",
            "the card was used at a point of sale",
        ],
        "event.biller_category": [
            'the kind of bill is "ELECTRICITY"',
            'the biller category is "GAS"',
        ],
        "event.source": [
            'who paid the salary is "ACME"',
            'the salary source is "ACME"',
        ],
        "event.source_country": [
            'where the remittance came from is "AE"',
            'the source country is "MY"',
        ],
        "event.success": [
            "whether the login worked is true",
            "the login failed",
        ],
        "event.old_device_id": [
            'the old device is "D-0"',
            'the device before the change is "D-9"',
        ],
        "event.new_device_id": [
            'the new device id is "D-3"',
            'the device after the change is "D-4"',
        ],
        "event.method": [
            'how the password was reset is "SMS_OTP"',
            'the reset method is "CALL_CENTER"',
        ],
        "event.beneficiary.account_id": [
            'the account saved as a payee is "B-1"',
            'the beneficiary\'s account is "B-2"',
        ],
        "event.beneficiary.bank": [
            'the saved payee\'s bank is "Pubali"',
            'the beneficiary\'s bank is "Eastern Bank"',
        ],
        "event.beneficiary.name": [
            'the saved payee\'s name is "Nadia"',
            'the beneficiary\'s name is "Omar"',
        ],
        "event.ref_seq": [
            "the seq of the earlier event the verdict is about is 6",
            "the ref seq is 7",
        ],
        "event.verdict": [
            'the verdict is "FRAUD"',
            "the analysts' verdict is LEGIT",
        ],
    }
    for keyword, phrases in fixed.items():
        cases.append((keyword, phrases))
    return cases


if __name__ == "__main__":
    import sys

    sys.exit(0 if _run_tests() == 0 else 1)
