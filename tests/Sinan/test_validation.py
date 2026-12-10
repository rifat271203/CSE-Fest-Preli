"""Validation (7 marks): Problem Statement §7 and §8.4.

Every invalid event has exactly one problem, gets 400/409 with {"error": CODE}, changes no
state and does not take its seq's turn.  422 is NEVER a validation answer (a FastAPI/pydantic
default that costs every one of these checks).
"""

from __future__ import annotations

import json

import pytest

from support.asserts import check, check_ack, check_error
from support.factory import ABSENT, Night, acct, leaf, mutate, rule


def samples(n: Night) -> dict[str, dict]:
    """One valid, untracked event per type, all with seq 2."""
    c = "C-113"
    return {
        "LOGIN": n.login(c, "23:00", seq=2),
        "SIM_SWAP": n.sim_swap(c, "23:00", seq=2),
        "DEVICE_CHANGE": n.device_change(c, "23:00", seq=2),
        "PASSWORD_RESET": n.password_reset(c, "23:00", seq=2),
        "BENEFICIARY_ADD": n.beneficiary_add(c, "23:00", seq=2),
        "TRANSFER": n.transfer(c, "23:00", 1000, memo="rent", seq=2),
        "INTERNAL": n.transfer(c, "23:00", 1000, to="C-200", rail="INTERNAL", seq=2),
        "CARD_TXN": n.card(c, "23:00", 500, seq=2),
        "BILL_PAY": n.bill(c, "23:00", 500, seq=2),
        "MFS_CASHOUT": n.cashout(c, "23:00", 500, memo="cash", seq=2),
        "SALARY_CREDIT": n.salary(c, "23:00", 500, seq=2),
        "REMITTANCE_IN": n.remit(c, "23:00", 500, seq=2),
        "ANALYST_VERDICT": n.verdict("23:00", 1, "FRAUD", seq=2),
        "RULES_UPDATE": n.rules_update("23:00", [], seq=2),
        "SESSION_END": n.end("23:00", seq=2),
    }


async def started(api) -> Night:
    n = Night({"C-113": 50000, "C-200": 1000})
    check_ack(await api.post(n.start()))
    return n


# --------------------------------------------------------------------------- MALFORMED_JSON
MALFORMED = [
    b"",
    b"{",
    b"[]",
    b"[{\"type\": \"LOGIN\"}]",
    b"null",
    b"42",
    b"\"LOGIN\"",
    b"true",
    b"{'session_id': 'x'}",
    b"{\"a\": 1} trailing",
    b"{\"a\": 1,}",
    b"\xff\xfe\x00{",
]


@pytest.mark.parametrize("raw", MALFORMED, ids=[repr(m)[:30] for m in MALFORMED])
async def test_malformed_json(api, raw):
    check_error(await api.post(raw=raw), 400, "MALFORMED_JSON")


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
async def test_nan_and_infinity_are_not_json(api, constant):
    """Python's json module accepts NaN/Infinity by default; the JSON standard does not."""
    n = await started(api)
    raw = json.dumps(samples(n)["TRANSFER"]).replace('"amount": 1000', f'"amount": {constant}')
    assert constant in raw
    check_error(await api.post(raw=raw.encode()), 400, "MALFORMED_JSON")


# --------------------------------------------------------------------------- MISSING_FIELD
CUSTOMER_PATHS = ["customer", "customer.id", "customer.segment", "customer.age_band", "customer.account_age_days",
                  "customer.last_active_days", "customer.avg_monthly_out", "customer.home_geo"]
ENVELOPE_PATHS = ["session_id", "seq", "type", "ts", "received_at"]
REQUIRED = {
    "LOGIN": ENVELOPE_PATHS + CUSTOMER_PATHS + ["device_id", "geo", "success"],
    "TRANSFER": ENVELOPE_PATHS + CUSTOMER_PATHS + ["account_id", "amount", "rail", "device_id", "geo", "counterparty",
                                                   "counterparty.account_id", "counterparty.bank", "counterparty.name"],
    "CARD_TXN": ["customer", "account_id", "amount", "card_id", "merchant", "merchant.id", "merchant.category",
                 "merchant.country", "entry_mode"],
    "BILL_PAY": ["customer", "account_id", "amount", "biller_category"],
    "MFS_CASHOUT": ["customer", "account_id", "amount", "agent_id", "geo"],
    "SALARY_CREDIT": ["customer", "account_id", "amount", "source"],
    "REMITTANCE_IN": ["customer", "account_id", "amount", "source_country"],
    "SIM_SWAP": ["customer", "customer.id"],
    "DEVICE_CHANGE": ["customer", "old_device_id", "new_device_id"],
    "PASSWORD_RESET": ["customer", "device_id", "method"],
    "BENEFICIARY_ADD": ["customer", "beneficiary", "beneficiary.account_id", "beneficiary.bank", "beneficiary.name"],
    "ANALYST_VERDICT": ["ref_seq", "verdict"],
    "RULES_UPDATE": ["rules"],
    "SESSION_END": ["session_id", "seq", "ts", "received_at"],
}
MISSING_CASES = [(t, p, mode) for t, paths in REQUIRED.items() for p in paths for mode in ("absent", "null")]


@pytest.mark.parametrize("etype,path,mode", MISSING_CASES, ids=[f"{t}-{p}-{m}" for t, p, m in MISSING_CASES])
async def test_missing_field(api, etype, path, mode):
    n = await started(api)
    ev = mutate(samples(n)[etype], path, ABSENT if mode == "absent" else None)
    check_error(await api.post(ev), 400, "MISSING_FIELD")


async def test_first_seen_key_is_required_even_though_null_is_valid(api):
    n = await started(api)
    ev = mutate(samples(n)["TRANSFER"], "counterparty.first_seen", ABSENT)
    check_error(await api.post(ev), 400, "MISSING_FIELD")


CONFIG_PATHS = ["config", "config.night_start", "config.night_end", "config.hold_capacity_per_hour",
                "config.gap_timeout_ms", "config.accounts", "config.rules"]


@pytest.mark.parametrize("path", CONFIG_PATHS)
async def test_session_start_missing_config_field_creates_no_night(api, path):
    n = Night()
    check_error(await api.post(mutate(n.start(), path, ABSENT)), 400, "MISSING_FIELD")
    check_error(await api.post(n.login("C-113", "23:00", seq=2)), 400, "UNKNOWN_SESSION")
    n2 = Night(session_id=n.sid)  # the grader may later send a valid SESSION_START for it
    check_ack(await api.post(n2.start()))


# --------------------------------------------------------------------------- INVALID_FIELD
INVALID = [
    ("TRANSFER", "amount", 0), ("TRANSFER", "amount", -100), ("TRANSFER", "amount", 100.5),
    ("TRANSFER", "amount", "1000"), ("TRANSFER", "amount", True), ("TRANSFER", "amount", [1000]),
    ("CARD_TXN", "amount", -1), ("SALARY_CREDIT", "amount", 0), ("MFS_CASHOUT", "amount", "50"),
    ("LOGIN", "seq", 0), ("LOGIN", "seq", -1), ("LOGIN", "seq", "2"), ("LOGIN", "seq", 2.5), ("LOGIN", "seq", True),
    ("LOGIN", "session_id", 14),
    ("LOGIN", "ts", "2026-12-10 23:00:00+06:00"), ("LOGIN", "ts", "2026-12-10T23:00:00"),
    ("LOGIN", "ts", "2026-12-10T23:00+06:00"), ("LOGIN", "ts", "2026-12-10T23:00:00.500+06:00"),
    ("LOGIN", "ts", "2026-12-10T17:00:00Z"), ("LOGIN", "ts", "2026-12-10T17:00:00+00:00"),
    ("LOGIN", "ts", "2026-13-10T23:00:00+06:00"), ("LOGIN", "ts", "2026-02-30T23:00:00+06:00"),
    ("LOGIN", "ts", "2026-12-10T25:00:00+06:00"), ("LOGIN", "ts", 1765386000), ("LOGIN", "ts", "yesterday"),
    ("LOGIN", "received_at", "2026-12-10T23:00:00"), ("LOGIN", "received_at", 12),
    ("TRANSFER", "rail", "SWIFT"), ("TRANSFER", "rail", "npsb"), ("TRANSFER", "rail", ""), ("TRANSFER", "rail", 1),
    ("CARD_TXN", "entry_mode", "CHIP"), ("CARD_TXN", "entry_mode", "online"),
    ("LOGIN", "customer.segment", "VIP"), ("LOGIN", "customer.segment", "elderly"),
    ("LOGIN", "customer.age_band", "60-70"), ("LOGIN", "customer.age_band", 60),
    ("LOGIN", "customer.account_age_days", -1), ("LOGIN", "customer.account_age_days", "5"),
    ("LOGIN", "customer.last_active_days", 1.5), ("LOGIN", "customer.avg_monthly_out", -1),
    ("LOGIN", "customer.avg_monthly_out", "30000"), ("LOGIN", "customer.id", 113),
    ("LOGIN", "customer", "C-113"), ("LOGIN", "success", "false"), ("LOGIN", "success", 0),
    ("LOGIN", "device_id", 7), ("LOGIN", "geo", ["Dhaka"]),
    ("ANALYST_VERDICT", "verdict", "fraud"), ("ANALYST_VERDICT", "verdict", "MAYBE"),
    ("ANALYST_VERDICT", "ref_seq", "3"), ("ANALYST_VERDICT", "ref_seq", 0), ("ANALYST_VERDICT", "ref_seq", 1.5),
    ("TRANSFER", "counterparty.first_seen", "2026/12/01"), ("TRANSFER", "counterparty.first_seen", "01-12-2026"),
    ("TRANSFER", "counterparty.first_seen", "2026-12-32"), ("TRANSFER", "counterparty.first_seen", 20261201),
    ("TRANSFER", "counterparty.first_seen", ""), ("TRANSFER", "counterparty", "X-771"),
    ("TRANSFER", "memo", 5), ("TRANSFER", "memo", ["a"]), ("MFS_CASHOUT", "memo", {"a": 1}),
    ("CARD_TXN", "merchant", "M-1"), ("CARD_TXN", "card_id", 5), ("BILL_PAY", "biller_category", 1),
    ("MFS_CASHOUT", "agent_id", 5), ("PASSWORD_RESET", "method", 1), ("SALARY_CREDIT", "source", 1),
    ("REMITTANCE_IN", "source_country", 1),
    ("BENEFICIARY_ADD", "beneficiary", "X-1"),
]


@pytest.mark.parametrize("etype,path,value", INVALID, ids=[f"{t}-{p}-{v!r}"[:60] for t, p, v in INVALID])
async def test_invalid_field(api, etype, path, value):
    n = await started(api)
    check_error(await api.post(mutate(samples(n)[etype], path, value)), 400, "INVALID_FIELD")


@pytest.mark.parametrize("path,value", [("config.hold_capacity_per_hour", -1), ("config.hold_capacity_per_hour", "5"),
                                        ("config.gap_timeout_ms", "1500"), ("config.accounts", "A-113"),
                                        ("config.night_start", "tonight")])
async def test_session_start_invalid_config(api, path, value):
    # Rulesets themselves are never malformed ("You never need to validate a ruleset"), so none here.
    n = Night()
    check_error(await api.post(mutate(n.start(), path, value)), 400, "INVALID_FIELD")


# --------------------------------------------------------------------------- UNKNOWN_TYPE / SESSION / ACCOUNT
@pytest.mark.parametrize("value", ["TRANSFERS", "transfer", "", "SESSION-START", "Login", "CARD_PAYMENT"])
async def test_unknown_type(api, value):
    n = await started(api)
    check_error(await api.post(mutate(samples(n)["LOGIN"], "type", value)), 400, "UNKNOWN_TYPE")


@pytest.mark.parametrize("etype", ["LOGIN", "TRANSFER", "SALARY_CREDIT", "SESSION_END", "RULES_UPDATE"])
async def test_unknown_session(api, etype):
    n = Night()  # never started
    check_error(await api.post(samples(n)[etype]), 400, "UNKNOWN_SESSION")


@pytest.mark.parametrize("etype,path,value", [
    ("TRANSFER", "account_id", "A-999"), ("CARD_TXN", "account_id", "A-999"), ("BILL_PAY", "account_id", "A-999"),
    ("MFS_CASHOUT", "account_id", "A-999"), ("SALARY_CREDIT", "account_id", "A-999"),
    ("REMITTANCE_IN", "account_id", "A-999"), ("INTERNAL", "counterparty.account_id", "A-999"),
    ("INTERNAL", "counterparty.account_id", "X-771"),
])
async def test_unknown_account(api, etype, path, value):
    n = await started(api)
    check_error(await api.post(mutate(samples(n)[etype], path, value)), 400, "UNKNOWN_ACCOUNT")


# --------------------------------------------------------------------------- valid edge cases
VALID_EDGES = [
    ("TRANSFER", "memo", ABSENT), ("TRANSFER", "memo", None), ("TRANSFER", "memo", ""),
    ("TRANSFER", "memo", "টাকা পাঠাও bhai, urgent!!"), ("TRANSFER", "counterparty.first_seen", None),
    ("TRANSFER", "counterparty.first_seen", "2020-02-29"), ("TRANSFER", "extra_field", {"x": [1, 2]}),
    ("TRANSFER", "customer.extra", "ignored"), ("TRANSFER", "counterparty.extra", 1), ("LOGIN", "geo", ""),
    ("LOGIN", "customer.avg_monthly_out", 0), ("LOGIN", "customer.account_age_days", 0),
    ("LOGIN", "received_at", "2026-12-11T03:59:59+06:00"), ("PASSWORD_RESET", "method", "SOMETHING_NEW"),
    ("BILL_PAY", "biller_category", "INTERNET"), ("MFS_CASHOUT", "memo", None),
    ("ANALYST_VERDICT", "ref_seq", 999), ("TRANSFER", "amount", 50000),
]


@pytest.mark.parametrize("etype,path,value", VALID_EDGES, ids=[f"{t}-{p}-{v!r}"[:60] for t, p, v in VALID_EDGES])
async def test_valid_edge_cases_are_accepted(api, etype, path, value):
    n = await started(api)
    r = await api.post(mutate(samples(n)[etype], path, value))
    assert r.status == 200, f"a valid event was rejected: {r}"


async def test_midnight_and_big_numbers_are_valid(api):
    n = Night({"C-113": 10**18})
    check_ack(await api.post(n.start()))
    r = await api.post(n.transfer("C-113", "00:00:00", 10**17))
    check(r, "APPROVE", ["NONE"], [], [], balance=10**18 - 10**17)


# --------------------------------------------------------------------------- invalid events change nothing
async def test_invalid_event_changes_no_state_and_is_not_history(api):
    probe_rule = rule("R-P", leaf("f.out_count_10m", "gte", 0), "APPROVE", "NONE")
    n = Night({"C-113": 1000}, rules=[probe_rule])
    check_ack(await api.post(n.start()))
    bad = n.transfer("C-113", "23:00", 1000, seq=2)
    check_error(await api.post(mutate(bad, "rail", "SWIFT")), 400, "INVALID_FIELD")
    check_error(await api.post(mutate(bad, "account_id", "A-999")), 400, "UNKNOWN_ACCOUNT")
    # the same seq then arrives valid: processed normally, nothing was debited or counted before it
    r = await api.post(n.transfer("C-113", "23:01", 1000))
    check(r, "APPROVE", ["NONE"], ["R-P"], [], balance=0, facts={"f.out_count_10m": 0})


async def test_invalid_session_start_then_valid_one(api):
    n = Night()
    check_error(await api.post(mutate(n.start(), "config.accounts", ABSENT)), 400, "MISSING_FIELD")
    check_ack(await api.post(Night(session_id=n.sid).start()))


async def test_errors_are_never_422(api):
    """A framework that validates with pydantic answers 422 by default: every such answer fails."""
    n = await started(api)
    for ev in (mutate(samples(n)["TRANSFER"], "amount", "x"), mutate(samples(n)["LOGIN"], "success", ABSENT)):
        r = await api.post(ev)
        assert r.status == 400, f"validation must answer 400, got {r}"


async def test_error_body_shape(api):
    r = await api.post(raw=b"nope")
    assert r.status == 400 and isinstance(r.body, dict) and set(r.body) >= {"error"}, r
    assert isinstance(r.body["error"], str) and r.body["error"].isupper()


async def test_account_belongs_to_the_night_not_to_a_global_registry(api):
    other = Night({"C-777": 1000})
    check_ack(await api.post(other.start()))
    n = await started(api)
    ev = mutate(samples(n)["TRANSFER"], "account_id", acct("C-777"))
    check_error(await api.post(ev), 400, "UNKNOWN_ACCOUNT")
