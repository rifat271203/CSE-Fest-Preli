"""Places where the spec is silent.  Each test pins the interpretation written in TEST_PLAN.md
("Ambiguity decisions").  If the team decides otherwise, change the test and the plan together;
a failure here is a disagreement to discuss, not necessarily a bug."""

from __future__ import annotations

import pytest

from support.asserts import check, check_ack, check_error
from support.factory import ALWAYS, Night, leaf, mutate, rule

pytestmark = [pytest.mark.ambiguous, pytest.mark.fake_rules]


async def test_strictest_decision_wins_among_non_stop_matches(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-1", ALWAYS, "APPROVE", "NONE", priority=1),
                                      rule("R-2", ALWAYS, "HOLD", "MULE_ACTIVITY", priority=2),
                                      rule("R-3", leaf("event.amount", "eq", 7), "DECLINE", "CARD_TESTING", priority=3)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.card("C-1", "23:00", 10)), "HOLD", ["MULE_ACTIVITY"], ["R-1", "R-2"], [], balance=9990)
    check(await api.post(n.card("C-1", "23:01", 7)), "DECLINE", ["MULE_ACTIVITY", "CARD_TESTING"],
          ["R-1", "R-2", "R-3"], [], balance=9990)


async def test_reasons_in_evaluation_order_without_repeats(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-1", ALWAYS, "HOLD", "ACCOUNT_TAKEOVER", priority=1),
                                      rule("R-2", ALWAYS, "HOLD", "MULE_ACTIVITY", priority=2),
                                      rule("R-3", ALWAYS, "HOLD", "ACCOUNT_TAKEOVER", priority=3)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.card("C-1", "23:00", 10)), "HOLD", ["ACCOUNT_TAKEOVER", "MULE_ACTIVITY"],
          ["R-1", "R-2", "R-3"])


async def test_only_approve_none_rules_matched(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-1", ALWAYS, "APPROVE", "NONE"), rule("R-2", ALWAYS, "APPROVE", "NONE")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.card("C-1", "23:00", 10)), "APPROVE", ["NONE"], ["R-1", "R-2"], [])


async def test_received_at_is_not_part_of_the_payload(api):
    n = Night({"C-1": 10_000})
    check_ack(await api.post(n.start()))
    ev = n.card("C-1", "23:00", 10)
    first = await api.post(ev)
    again = await api.post(mutate(ev, "received_at", "2026-12-10T23:00:04+06:00"))
    assert again.status == 200 and again.body.get("balance_after") == first.body.get("balance_after"), again


async def test_mismatch_while_the_original_is_still_held_back(api):
    n = Night({"C-1": 10_000})
    check_ack(await api.post(n.start()))
    e2, e3 = n.card("C-1", "23:00", 10), n.card("C-1", "23:01", 20)
    rs = await api.burst([e3, mutate(e3, "amount", 21), e2], stagger_ms=80)
    check(rs[0], "APPROVE", balance=9970)
    check_error(rs[1], 409, "PAYLOAD_MISMATCH")


@pytest.mark.parametrize("value", [5, None, True, ["LOGIN"], {"t": "LOGIN"}])
async def test_non_string_type(api, value):
    n = Night()
    check_ack(await api.post(n.start()))
    r = await api.post(mutate(n.login("C-113", "23:00", seq=2), "type", value))
    expected = "MISSING_FIELD" if value is None else "UNKNOWN_TYPE"
    assert r.status == 400 and r.body.get("error") in (expected, "INVALID_FIELD"), r


async def test_verdict_naming_a_seq_that_comes_later(api):
    """ref_seq in the future: no effect now, and none later either."""
    n = Night({"C-1": 10_000}, rules=[rule("R-H", ALWAYS, "HOLD", "MULE_ACTIVITY")])
    check_ack(await api.post(n.start()))
    check_ack(await api.post(n.verdict("23:00", 3, "LEGIT")))
    check(await api.post(n.card("C-1", "23:01", 4000)), "HOLD", balance=6000)
    check(await api.post(n.card("C-1", "23:02", 6000)), "HOLD", balance=0)


async def test_events_after_session_end_are_still_processed(api):
    """Not said: we keep answering (the night's state is kept for 48 h)."""
    n = Night({"C-1": 10_000})
    check_ack(await api.post(n.start()))
    check_ack(await api.post(n.end("03:59")))
    r = await api.post(n.card("C-1", "03:59:30", 10))
    assert r.status in (200, 409), r
