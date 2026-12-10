"""Request validation (Problem Statement §7, §8.4). Session- and seq-level checks live in the sequencer."""

import json
import re
from datetime import date, datetime
from typing import Any, Callable

from app.errors import ApiError, invalid, missing
from app.features import ts_seconds
from app.keywords import EVENT_TYPES

Check = Callable[[Any], None]
REQUIRED, OPTIONAL, NULLABLE = "required", "optional", "nullable"  # NULLABLE: key required, null allowed

_TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+06:00")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _fail_unless(ok: bool) -> None:
    if not ok:
        raise invalid()


def string(v: Any) -> None:
    _fail_unless(type(v) is str)


def boolean(v: Any) -> None:
    _fail_unless(type(v) is bool)


def integer(minimum: int | None = None) -> Check:
    return lambda v: _fail_unless(type(v) is int and (minimum is None or v >= minimum))


def enum(*values: str) -> Check:
    return lambda v: _fail_unless(type(v) is str and v in values)


def timestamp(v: Any) -> None:
    _fail_unless(type(v) is str and _TS.fullmatch(v) is not None)
    try:
        datetime.fromisoformat(v)
    except ValueError:
        raise invalid() from None


def day(v: Any) -> None:
    _fail_unless(type(v) is str and _DATE.fullmatch(v) is not None)
    try:
        date.fromisoformat(v)
    except ValueError:
        raise invalid() from None


def block(spec: dict) -> Check:
    def check(v: Any) -> None:
        _fail_unless(isinstance(v, dict))
        check_fields(v, spec)

    return check


def list_of(item: Check) -> Check:
    def check(v: Any) -> None:
        _fail_unless(isinstance(v, list))
        for x in v:
            item(x)

    return check


def check_fields(obj: dict, spec: dict) -> None:
    for name, (check, mode) in spec.items():
        value = obj.get(name)
        if value is None:
            if mode == OPTIONAL or (mode == NULLABLE and name in obj):
                continue
            raise missing()
        check(value)


def req(check: Check) -> tuple:
    return check, REQUIRED


NATURAL = integer(0)
AMOUNT = integer(1)

CUSTOMER = req(block({
    "id": req(string),
    "segment": req(enum("STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL")),
    "age_band": req(enum("18-25", "26-35", "36-45", "46-59", "60+")),
    "account_age_days": req(NATURAL),
    "last_active_days": req(NATURAL),
    "avg_monthly_out": req(NATURAL),
    "home_geo": req(string),
}))
MONEY = {"customer": CUSTOMER, "account_id": req(string), "amount": req(AMOUNT)}

RULE = block({"id": req(string), "priority": req(integer()), "enabled": req(boolean), "text": req(string)})
RULESET = req(block({
    "version": (string, OPTIONAL),
    "default": req(block({
        "decision": req(enum("APPROVE", "HOLD", "DECLINE")),
        "reason": req(enum("ACCOUNT_TAKEOVER", "MULE_ACTIVITY", "SOCIAL_ENGINEERING_SCAM", "CARD_TESTING",
                           "DORMANT_REACTIVATION", "NONE")),
    })),
    "rules": req(list_of(RULE)),
}))

TYPE_FIELDS: dict[str, dict] = {
    "ANALYST_VERDICT": {"ref_seq": req(integer(1)), "verdict": req(enum("FRAUD", "LEGIT"))},
    "BENEFICIARY_ADD": {"customer": CUSTOMER, "beneficiary": req(block({
        "account_id": req(string), "bank": req(string), "name": req(string)}))},
    "BILL_PAY": {**MONEY, "biller_category": req(string)},
    "CARD_TXN": {**MONEY, "card_id": req(string), "merchant": req(block({
        "id": req(string), "category": req(string), "country": req(string)})),
        "entry_mode": req(enum("ONLINE", "POS"))},
    "DEVICE_CHANGE": {"customer": CUSTOMER, "old_device_id": req(string), "new_device_id": req(string)},
    "LOGIN": {"customer": CUSTOMER, "device_id": req(string), "geo": req(string), "success": req(boolean)},
    "MFS_CASHOUT": {**MONEY, "agent_id": req(string), "geo": req(string), "memo": (string, OPTIONAL)},
    "PASSWORD_RESET": {"customer": CUSTOMER, "device_id": req(string), "method": req(string)},
    "REMITTANCE_IN": {**MONEY, "source_country": req(string)},
    "RULES_UPDATE": {"rules": RULESET},
    "SALARY_CREDIT": {**MONEY, "source": req(string)},
    "SESSION_END": {},
    "SESSION_START": {"config": req(block({
        "night_start": req(timestamp),
        "night_end": req(timestamp),
        "hold_capacity_per_hour": req(NATURAL),
        "gap_timeout_ms": req(NATURAL),
        "accounts": req(list_of(block({
            "account_id": req(string), "customer_id": req(string), "balance": req(NATURAL)}))),
        "rules": RULESET,
    }))},
    "SIM_SWAP": {"customer": CUSTOMER},
    "TRANSFER": {
        **MONEY,
        "rail": req(enum("NPSB", "BEFTN", "RTGS", "INTERNAL")),
        "device_id": req(string),
        "geo": req(string),
        "counterparty": req(block({
            "account_id": req(string), "bank": req(string), "name": req(string),
            "first_seen": (day, NULLABLE),
        })),
        "memo": (string, OPTIONAL),
    },
}

ENVELOPE = {
    "session_id": req(string),
    "seq": req(integer(1)),
    "type": req(string),
    "ts": req(timestamp),
    "received_at": req(timestamp),
}


def _reject_constant(name: str):
    raise ValueError(f"{name} is not valid JSON")


def parse_event(raw: bytes) -> dict:
    """Body bytes to a validated event dict, or ApiError(400)."""
    try:
        event = json.loads(raw, parse_constant=_reject_constant)  # NaN / Infinity are not JSON
    except (ValueError, RecursionError):  # RecursionError: absurdly deep nesting
        raise ApiError(400, "MALFORMED_JSON") from None
    if not isinstance(event, dict):
        raise ApiError(400, "MALFORMED_JSON")
    validate(event)
    return event


def validate(event: dict) -> None:
    for name, (check, _) in ENVELOPE.items():
        if event.get(name) is None:
            raise missing()
        check(event[name])
        if name == "type" and event["type"] not in EVENT_TYPES:
            raise ApiError(400, "UNKNOWN_TYPE")
    if ts_seconds(event["received_at"]) < ts_seconds(event["ts"]):
        raise invalid()
    check_fields(event, TYPE_FIELDS[event["type"]])
