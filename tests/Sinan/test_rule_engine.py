"""Rule engine (14 marks): operator semantics, strict types, missing facts, nesting, priority order,
stop, enabled, default (Rule Language §1.2-1.5).  Rules are injected already compiled."""

from __future__ import annotations

import pytest

from support.asserts import check, check_ack
from support.factory import ABSENT, ALWAYS, NEVER, Night, all_, any_, leaf, mutate, not_, probe, rule

pytestmark = pytest.mark.fake_rules

NUKTA_COMPOSED = "বিনিয়োগ".replace("য়", "য়")  # য় as one code point
NUKTA_DECOMPOSED = "বিনিয়োগ".replace("য়", "য়").replace("য়", "য়")

# (id, condition, changes to the base transfer, should it match?)
CASES = [
    ("eq-string-exact", leaf("event.rail", "eq", "NPSB"), {}, True),
    ("eq-string-case-sensitive", leaf("event.rail", "eq", "npsb"), {}, False),
    ("eq-string-no-trim", leaf("event.geo", "eq", "Dhaka"), {"geo": "Dhaka "}, False),
    ("eq-bool", leaf("counterparty.is_new", "eq", True), {}, True),
    ("eq-bool-vs-number-1", leaf("counterparty.is_new", "eq", 1), {}, False),
    ("eq-bool-vs-string", leaf("counterparty.is_new", "eq", "true"), {}, False),
    ("eq-number-vs-string", leaf("event.amount", "eq", "15000"), {}, False),
    ("eq-number", leaf("event.amount", "eq", 15000), {}, True),
    ("neq-true", leaf("event.rail", "neq", "RTGS"), {}, True),
    ("neq-on-missing-is-false", leaf("event.memo", "neq", "x"), {"memo": ABSENT}, False),
    ("neq-on-null-is-false", leaf("event.memo", "neq", "x"), {"memo": None}, False),
    ("neq-type-mismatch-is-false", leaf("event.amount", "neq", "15000"), {}, False),
    ("not-eq-on-missing-is-true", not_(leaf("event.memo", "eq", "x")), {"memo": ABSENT}, True),
    ("not-neq-on-missing-is-true", not_(leaf("event.memo", "neq", "x")), {"memo": None}, True),
    ("gt-boundary", leaf("event.amount", "gt", 15000), {}, False),
    ("gte-boundary", leaf("event.amount", "gte", 15000), {}, True),
    ("lt-boundary", leaf("event.amount", "lt", 15000), {}, False),
    ("lte-boundary", leaf("event.amount", "lte", 15000), {}, True),
    ("gt-on-string-fact", leaf("event.rail", "gt", 5), {}, False),
    ("gt-on-bool-fact", leaf("counterparty.is_new", "gt", 0), {}, False),
    ("gte-with-bool-value", leaf("event.amount", "gte", True), {}, False),
    ("gt-string-value", leaf("event.amount", "gt", "100"), {}, False),
    ("gt-negative-value", leaf("event.customer.avg_monthly_out", "gt", -5), {}, True),
    ("lt-zero-average", leaf("event.customer.avg_monthly_out", "lt", 1), {"customer.avg_monthly_out": 0}, True),
    ("in-hit", leaf("event.rail", "in", ["RTGS", "NPSB"]), {}, True),
    ("in-single", leaf("event.rail", "in", ["NPSB"]), {}, True),
    ("in-empty-is-false", leaf("event.rail", "in", []), {}, False),
    ("not_in-empty-is-true", leaf("event.rail", "not_in", []), {}, True),
    ("not_in-hit-is-false", leaf("event.rail", "not_in", ["NPSB"]), {}, False),
    ("in-type-mismatch", leaf("event.amount", "in", ["15000"]), {}, False),
    ("in-mixed-types", leaf("event.amount", "in", ["15000", 15000]), {}, True),
    ("in-bool-vs-1", leaf("counterparty.is_new", "in", [1]), {}, False),
    ("in-bool", leaf("counterparty.is_new", "in", [False, True]), {}, True),
    ("not_in-type-mismatch-is-true", leaf("event.amount", "not_in", ["15000"]), {}, True),
    ("not_in-on-missing-is-false", leaf("event.memo", "not_in", ["x"]), {"memo": ABSENT}, False),
    ("not-not_in-on-missing-is-true", not_(leaf("event.memo", "not_in", ["x"])), {"memo": ABSENT}, True),
    ("contains-ignores-case", leaf("event.memo", "contains_any", ["bonus"]), {}, True),
    ("contains-upper-element", leaf("event.memo", "contains_any", ["INVEST b"]), {}, True),
    ("contains-no-hit", leaf("event.memo", "contains_any", ["lottery", "prize"]), {}, False),
    ("contains-empty-list", leaf("event.memo", "contains_any", []), {}, False),
    ("contains-empty-string-element", leaf("event.memo", "contains_any", [""]), {}, True),
    ("contains-empty-element-empty-memo", leaf("event.memo", "contains_any", [""]), {"memo": ""}, True),
    ("contains-empty-element-null-memo", leaf("event.memo", "contains_any", [""]), {"memo": None}, False),
    ("contains-nfc", leaf("event.memo", "contains_any", ["café"]), {"memo": "CAFÉ bill"}, True),
    ("contains-bangla-nukta-nfc", leaf("event.memo", "contains_any", [NUKTA_COMPOSED]),
     {"memo": f"টাকা {NUKTA_DECOMPOSED} এ"}, True),
    ("contains-bangla-exact", leaf("event.memo", "contains_any", ["টাকা"]), {"memo": "এই টাকা"}, True),
    ("contains-on-number-is-false", leaf("event.amount", "contains_any", ["1"]), {}, False),
    ("contains-non-string-element", leaf("event.memo", "contains_any", [5]), {"memo": "5"}, False),
    ("contains-lower-not-casefold", leaf("event.memo", "contains_any", ["ß"]), {"memo": "STRASSE"}, False),
    ("is_missing-absent", leaf("event.memo", "is_missing"), {"memo": ABSENT}, True),
    ("is_missing-null", leaf("event.memo", "is_missing"), {"memo": None}, True),
    ("is_missing-empty-string-is-present", leaf("event.memo", "is_missing"), {"memo": ""}, False),
    ("is_missing-value-ignored", leaf("event.memo", "is_missing", "anything"), {"memo": None}, True),
    ("is_missing-present", leaf("event.memo", "is_missing"), {}, False),
    ("is_missing-undefined-keyword", leaf("f.risk_score", "is_missing"), {}, True),
    ("is_missing-not-applicable-field", leaf("event.merchant.category", "is_missing"), {}, True),
    ("is_missing-null-first-seen-days", leaf("counterparty.first_seen_days", "is_missing"), {}, True),
    ("undefined-window-is-false", leaf("f.failed_logins_50m", "gte", 0), {}, False),
    ("not-undefined-window-is-true", not_(leaf("f.failed_logins_50m", "gte", 0)), {}, True),
    ("out_count_60m-is-not-defined", leaf("f.out_count_60m", "gte", 0), {}, False),
    ("out_cnt_60m-is-defined", leaf("f.out_cnt_60m", "gte", 0), {}, True),
    ("out_sum_45m-is-not-defined", leaf("f.out_sum_45m", "gte", 0), {}, False),
    ("unknown-namespace", leaf("risk.score", "lt", 100), {}, False),
    ("empty-all-is-true", ALWAYS, {}, True),
    ("empty-any-is-false", NEVER, {}, False),
    ("not-empty-any-is-true", not_(NEVER), {}, True),
    ("not-empty-all-is-false", not_(ALWAYS), {}, False),
    ("nested-5-levels", all_(any_(not_(all_(leaf("event.rail", "eq", "RTGS"))), NEVER),
                             any_(all_(leaf("event.amount", "gte", 15000)), NEVER)), {}, True),
    ("event-type", leaf("event.type", "eq", "TRANSFER"), {}, True),
    ("age-band-60-plus", leaf("event.customer.age_band", "eq", "60+"), {"customer.age_band": "60+"}, True),
    ("txn-hour", leaf("txn.hour", "eq", 23), {}, True),
    ("big-int-gt", leaf("event.amount", "gt", 9007199254740992), {"amount": 9007199254740993}, True),
    ("big-int-eq", leaf("event.amount", "eq", 9007199254740992), {"amount": 9007199254740993}, False),
    ("first-seen-days", leaf("counterparty.first_seen_days", "eq", 9), {"counterparty.first_seen": "2026-12-01"}, True),
    ("object-is-not-comparable", leaf("event.customer", "eq", "C-113"), {}, False),
    ("whole-counterparty-is-present", leaf("event.counterparty", "is_missing"), {}, False),
]


def base_transfer(n: Night) -> dict:
    return n.transfer("C-113", "23:20", 15000, memo="Invest BONUS now")


@pytest.mark.parametrize("cond,changes,matches", [c[1:] for c in CASES], ids=[c[0] for c in CASES])
async def test_operator_semantics(api, cond, changes, matches):
    n = Night({"C-113": 10**20}, rules=[rule("R-X", cond, "DECLINE", "MULE_ACTIVITY")])
    check_ack(await api.post(n.start()))
    ev = base_transfer(n)
    for path, value in changes.items():
        ev = mutate(ev, path, value)
    r = await api.post(ev)
    if matches:
        check(r, "DECLINE", ["MULE_ACTIVITY"], ["R-X"], [])
    else:
        check(r, "APPROVE", ["NONE"], [], [])


async def test_priority_then_id_in_code_point_order(api):
    rules = [rule("R-b", ALWAYS, "HOLD", "MULE_ACTIVITY", priority=20),
             rule("R-9", ALWAYS, "HOLD", "MULE_ACTIVITY", priority=10),
             rule("R-10", ALWAYS, "HOLD", "MULE_ACTIVITY", priority=10),
             rule("R-B", ALWAYS, "HOLD", "MULE_ACTIVITY", priority=20),
             rule("R-0", ALWAYS, "HOLD", "MULE_ACTIVITY", priority=-5),
             rule("R-100", ALWAYS, "HOLD", "MULE_ACTIVITY", priority=100)]
    n = Night({"C-113": 10000}, rules=rules)
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 100)), "HOLD",
          matched=["R-0", "R-10", "R-9", "R-B", "R-b", "R-100"])


async def test_stop_rule_that_matches_ends_evaluation(api):
    n = Night({"C-113": 10000}, rules=[rule("R-1", ALWAYS, "DECLINE", "ACCOUNT_TAKEOVER", stop=True, priority=1),
                                       rule("R-2", ALWAYS, "HOLD", "MULE_ACTIVITY", priority=2)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 100)), "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-1"], [],
          balance=10000)


async def test_stop_rule_that_does_not_match_has_no_effect(api):
    n = Night({"C-113": 10000}, rules=[rule("R-1", NEVER, "DECLINE", "ACCOUNT_TAKEOVER", stop=True, priority=1),
                                       rule("R-2", ALWAYS, "HOLD", "MULE_ACTIVITY", priority=2)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 100)), "HOLD", ["MULE_ACTIVITY"], ["R-2"], [], balance=9900)


async def test_stop_in_the_middle(api):
    n = Night({"C-113": 10000}, rules=[rule("R-1", ALWAYS, "HOLD", "MULE_ACTIVITY", priority=1),
                                       rule("R-2", ALWAYS, "HOLD", "MULE_ACTIVITY", stop=True, priority=2),
                                       rule("R-3", ALWAYS, "DECLINE", "CARD_TESTING", priority=3)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 100)), "HOLD", matched=["R-1", "R-2"], actions=[], balance=9900)


async def test_whitelist_approve_with_stop(api):
    n = Night({"C-113": 10000}, rules=[rule("R-OK", leaf("event.customer.segment", "eq", "SALARIED"), "APPROVE",
                                            "NONE", stop=True, priority=1),
                                       rule("R-D", ALWAYS, "DECLINE", "ACCOUNT_TAKEOVER", freeze=True, priority=2)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 100)), "APPROVE", ["NONE"], ["R-OK"], [], balance=9900)


async def test_disabled_rule_is_skipped_completely(api):
    n = Night({"C-113": 10000}, rules=[rule("R-OFF", leaf("f.out_count_10m", "gte", 0), "DECLINE", "ACCOUNT_TAKEOVER",
                                            freeze=True, priority=1, enabled=False),
                                       rule("R-ON", leaf("f.bills_20m", "gte", 5), "HOLD", "MULE_ACTIVITY")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 100)), "APPROVE", ["NONE"], [], [], balance=9900,
          facts={"f.bills_20m": 0})


async def test_default_used_when_nothing_matches(api):
    n = Night({"C-113": 10000}, rules=[rule("R-N", NEVER, "DECLINE", "ACCOUNT_TAKEOVER")],
              default=("HOLD", "SOCIAL_ENGINEERING_SCAM"))
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 100)), "HOLD", ["SOCIAL_ENGINEERING_SCAM"], [], [], balance=9900)


async def test_single_approve_rule_with_a_fraud_reason(api):
    n = Night({"C-113": 10000}, rules=[rule("R-A", ALWAYS, "APPROVE", "CARD_TESTING")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.card("C-113", "23:00", 100)), "APPROVE", ["CARD_TESTING"], ["R-A"], [], balance=9900)


async def test_rules_run_on_every_money_out_type(api):
    n = Night({"C-113": 10000}, rules=[rule("R-X", leaf("event.amount", "eq", 7), "DECLINE", "CARD_TESTING")])
    check_ack(await api.post(n.start()))
    for ev in (n.transfer("C-113", "23:00", 7), n.card("C-113", "23:01", 7), n.bill("C-113", "23:02", 7),
               n.cashout("C-113", "23:03", 7)):
        check(await api.post(ev), "DECLINE", ["CARD_TESTING"], ["R-X"], [], balance=10000)


async def test_rules_never_run_on_non_money_events(api):
    n = Night({"C-113": 10000}, rules=[rule("R-X", ALWAYS, "DECLINE", "ACCOUNT_TAKEOVER", freeze=True)])
    check_ack(await api.post(n.start()))
    for ev in (n.login("C-113", "23:00"), n.sim_swap("C-113", "23:01"), n.beneficiary_add("C-113", "23:02"),
               n.device_change("C-113", "23:03"), n.password_reset("C-113", "23:04")):
        check_ack(await api.post(ev))


async def test_probe_rule_never_changes_the_answer(api):
    """Sanity check for the helper used across the feature tests."""
    n = Night({"C-113": 10000}, rules=[probe("f.out_count_10m", "txn.hour")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 100)), "APPROVE", ["NONE"], [], [], balance=9900,
          facts={"f.out_count_10m": 0, "txn.hour": 23})
