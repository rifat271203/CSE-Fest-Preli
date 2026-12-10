"""The `facts` field (Problem Statement §8.2): the value of every feature and built-in fact that
an enabled rule of the live ruleset reads, null when missing; never event.*, never disabled
rules' facts, never features no rule reads.  Each value is one graded check."""

from __future__ import annotations

import pytest

from support.asserts import check, check_ack
from support.factory import ALWAYS, NEVER, Night, all_, any_, leaf, not_, probe, rule

pytestmark = pytest.mark.fake_rules


async def test_only_facts_read_by_rules_are_echoed(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-1", leaf("f.out_count_10m", "gte", 5), "HOLD", "MULE_ACTIVITY")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 10)), "APPROVE", facts={"f.out_count_10m": 0})


async def test_facts_of_rules_after_a_matched_stop_rule_are_still_echoed(api):
    n = Night({"C-1": 10_000}, rules=[
        rule("R-1", ALWAYS, "DECLINE", "ACCOUNT_TAKEOVER", stop=True, priority=1),
        rule("R-2", leaf("f.mins_since_sim_swap", "lte", 60), "HOLD", "ACCOUNT_TAKEOVER", priority=2),
        rule("R-3", leaf("txn.hour", "eq", 3), "HOLD", "ACCOUNT_TAKEOVER", priority=3)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 10)), "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-1"], [],
          facts={"f.mins_since_sim_swap": None, "txn.hour": 23})


async def test_short_circuit_must_not_skip_facts(api):
    """all(false, X) and any(true, Y): X and Y are never needed to decide, but are read by the rule."""
    n = Night({"C-1": 10_000}, rules=[
        rule("R-1", all_(leaf("event.amount", "gt", 10**9), leaf("f.out_sum_60m", "gt", 0)), "HOLD", "MULE_ACTIVITY"),
        rule("R-2", any_(leaf("event.amount", "gt", 0), leaf("f.tr_max_60m", "gt", 0)), "APPROVE", "NONE"),
        rule("R-3", not_(any_(ALWAYS, leaf("counterparty.first_seen_days", "lt", 3))), "HOLD", "MULE_ACTIVITY")])
    check_ack(await api.post(n.start()))
    await api.post(n.transfer("C-1", "22:59", 50))
    check(await api.post(n.transfer("C-1", "23:00", 10, first_seen="2026-12-01")), "APPROVE", ["NONE"], ["R-2"],
          facts={"f.out_sum_60m": 50, "f.tr_max_60m": 50, "counterparty.first_seen_days": 9})


async def test_disabled_rules_facts_are_not_echoed(api):
    n = Night({"C-1": 10_000}, rules=[
        rule("R-OFF", leaf("f.failed_logins_45m", "gte", 1), "DECLINE", "ACCOUNT_TAKEOVER", enabled=False),
        rule("R-ON", leaf("f.bills_20m", "gte", 1), "HOLD", "MULE_ACTIVITY")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 10)), "APPROVE", facts={"f.bills_20m": 0})


async def test_event_fields_are_never_echoed(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-1", all_(leaf("event.amount", "gt", 5), leaf("event.rail", "eq", "NPSB"),
                                                       leaf("event.memo", "is_missing")), "HOLD", "MULE_ACTIVITY")])
    check_ack(await api.post(n.start()))
    r = await api.post(n.transfer("C-1", "23:00", 10))
    check(r, "HOLD", ["MULE_ACTIVITY"], ["R-1"], [], facts={})  # graded_facts also fails on any event.* key


async def test_undefined_keywords_are_not_graded_but_defined_ones_are(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-1", any_(leaf("f.risk_score", "gt", 50), leaf("f.out_count_45m", "gte", 1),
                                                       leaf("f.out_count_15m", "gte", 1)), "HOLD", "MULE_ACTIVITY")])
    check_ack(await api.post(n.start()))
    r = await api.post(n.transfer("C-1", "23:00", 10))
    check(r, "APPROVE", ["NONE"], [], [], facts={"f.out_count_15m": 0})
    extra = {k: v for k, v in (r.body.get("facts") or {}).items() if k in ("f.risk_score", "f.out_count_45m")}
    assert all(v is None for v in extra.values()), f"undefined keywords must be null (or absent), got {extra}"


@pytest.mark.parametrize("make", ["frozen", "insufficient", "salary", "remittance"])
async def test_no_facts_when_the_rules_were_never_reached(api, make):
    n = Night({"C-1": 100, "C-2": 1000}, rules=[
        rule("R-F", leaf("event.amount", "eq", 13), "DECLINE", "ACCOUNT_TAKEOVER", freeze=True),
        probe("f.out_count_10m", "account.balance")])
    check_ack(await api.post(n.start()))
    if make == "frozen":
        await api.post(n.transfer("C-1", "23:00", 13))
        r = await api.post(n.transfer("C-1", "23:01", 10))
    elif make == "insufficient":
        r = await api.post(n.transfer("C-1", "23:00", 101))
    elif make == "salary":
        r = await api.post(n.salary("C-1", "23:00", 10))
    else:
        r = await api.post(n.remit("C-1", "23:00", 10))
    assert r.status == 200 and r.body.get("matched_rules") == [] and r.body.get("facts") in (None, {}), (
        f"a response that never reached the rules must omit facts or send {{}}: {r}")


async def test_capacity_exceeded_response_still_carries_facts(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-H", leaf("f.out_count_10m", "gte", 0), "HOLD", "MULE_ACTIVITY")],
              capacity=0)
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 10)), "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-H"], [],
          facts={"f.out_count_10m": 0})


async def test_facts_follow_the_live_ruleset(api):
    n = Night({"C-1": 10_000}, rules=[probe("f.out_count_10m")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 10)), "APPROVE", facts={"f.out_count_10m": 0})
    check_ack(await api.post(n.rules_update("23:01", [probe("f.mins_since_out", "txn.hour")])))
    check(await api.post(n.transfer("C-1", "23:02", 10)), "APPROVE", facts={"f.mins_since_out": 2, "txn.hour": 23})
    check_ack(await api.post(n.rules_update("23:03", [])))
    r = await api.post(n.transfer("C-1", "23:04", 10))
    check(r, "APPROVE", ["NONE"], [], [], facts={})


async def test_no_rules_means_empty_facts(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-N", NEVER, "DECLINE", "ACCOUNT_TAKEOVER")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.card("C-1", "23:00", 10)), "APPROVE", ["NONE"], [], [], facts={})


async def test_fact_types_are_strict_json(api):
    """Counts are integers (not 3.0), booleans are booleans (not 0/1), missing is null (not 0)."""
    n = Night({"C-1": 10_000}, rules=[probe("f.out_count_10m", "f.out_sum_15m", "counterparty.is_new",
                                            "txn.geo_is_home", "f.card_max_30m", "f.mins_since_out")])
    check_ack(await api.post(n.start()))
    await api.post(n.transfer("C-1", "23:00", 10))
    r = await api.post(n.transfer("C-1", "23:01", 10))
    check(r, "APPROVE", facts={"f.out_count_10m": 1, "f.out_sum_15m": 10, "counterparty.is_new": True,
                               "txn.geo_is_home": False, "f.card_max_30m": None, "f.mins_since_out": 1})
