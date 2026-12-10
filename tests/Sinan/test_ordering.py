"""Out-of-order handling (12 marks): put each night back in seq order, hold back early events,
wait config.gap_timeout_ms for a missing one, then give it up; a late copy is STALE_SEQ (§6, §8.4)."""

from __future__ import annotations

import random
import time

import anyio
from support.asserts import check, check_ack, check_error
from support.client import task_group
from support.factory import ALWAYS, Night, leaf, mutate, rule
from support.runner import assert_responses, expected_for

GAP = 1.5  # seconds; every hidden night uses 1500 ms


async def test_pair_out_of_order_credit_then_debit(api):
    n = Night({"C-113": 0})
    check_ack(await api.post(n.start()))
    credit, debit = n.salary("C-113", "23:00", 1000), n.cashout("C-113", "23:01", 800)
    r_debit, r_credit = await api.burst([debit, credit], stagger_ms=50)
    check(r_credit, "APPROVE", ["NONE"], [], [], balance=1000)
    check(r_debit, "APPROVE", ["NONE"], [], [], balance=200)


async def test_reversed_wave_of_twenty(api):
    n = Night({"C-113": 0, "C-200": 500})
    check_ack(await api.post(n.start()))
    for i in range(20):
        t = f"23:{i:02d}"
        if i % 3 == 0:
            n.salary("C-113", t, 700)
        elif i % 3 == 1:
            n.cashout("C-113", t, 600)
        else:
            n.transfer("C-200", t, 300, to="C-113", rail="INTERNAL")
    rs = await api.burst(n.events[1:][::-1], stagger_ms=5)
    assert_responses(rs, expected_for(n))


async def test_rules_update_overtaken_by_the_event_after_it(api):
    n = Night({"C-113": 10000})
    check_ack(await api.post(n.start()))
    upd = n.rules_update("23:00", [rule("R-D", ALWAYS, "DECLINE", "MULE_ACTIVITY")])
    tx = n.transfer("C-113", "23:01", 1000)
    r_tx, r_upd = await api.burst([tx, upd], stagger_ms=40)
    check_ack(r_upd)
    check(r_tx, "DECLINE", ["MULE_ACTIVITY"], ["R-D"], [], balance=10000)


async def test_event_before_a_rules_update_keeps_the_old_rules(api):
    n = Night({"C-113": 10000}, rules=[rule("R-H", ALWAYS, "HOLD", "ACCOUNT_TAKEOVER")])
    check_ack(await api.post(n.start()))
    tx = n.transfer("C-113", "23:00", 1000)
    upd = n.rules_update("23:01", [])
    r_upd, r_tx = await api.burst([upd, tx], stagger_ms=40)
    check_ack(r_upd)
    check(r_tx, "HOLD", ["ACCOUNT_TAKEOVER"], ["R-H"], [], balance=9000)


async def test_patience_a_slot_is_not_given_up_early(api):
    """The missing event arrives 300 ms after the one behind it: still in time."""
    n = Night({"C-113": 0})
    check_ack(await api.post(n.start()))
    credit, debit = n.salary("C-113", "23:00", 1000), n.cashout("C-113", "23:01", 800)
    r_debit, r_credit = await api.burst([debit, credit], stagger_ms=300)
    check(r_credit, "APPROVE", balance=1000)
    check(r_debit, "APPROVE", ["NONE"], balance=200)


async def test_lost_event_given_up_after_gap_timeout_and_late_copy_is_stale(api):
    n = Night({"C-113": 1000}, rules=[rule("R-P", leaf("f.out_count_10m", "gte", 0), "APPROVE", "NONE")])
    check_ack(await api.post(n.start()))
    lost = n.cashout("C-113", "23:00", 300)
    t0 = time.perf_counter()
    r = await api.post(n.cashout("C-113", "23:01", 100))
    waited = time.perf_counter() - t0
    check(r, "APPROVE", ["NONE"], ["R-P"], [], balance=900, facts={"f.out_count_10m": 0})
    assert 1.0 < waited < GAP + 2.5, f"seq 3 answered after {waited:.2f}s; expected about the 1.5 s gap timeout"
    check_error(await api.post(lost), 409, "STALE_SEQ")
    check_error(await api.post(lost), 409, "STALE_SEQ")


async def test_five_consecutive_lost_events_still_answer_within_8s(api):
    n = Night({"C-113": 1000})
    check_ack(await api.post(n.start()))
    for i in range(5):
        n.login("C-113", f"23:0{i}")  # seq 2..6, never delivered
    t0 = time.perf_counter()
    check(await api.post(n.cashout("C-113", "23:10", 100)), "APPROVE", balance=900)
    waited = time.perf_counter() - t0
    assert waited < 7.0, f"answered after {waited:.2f}s: give up every missing slot at once, not one gap per slot"


async def test_gap_timeout_comes_from_config(api):
    n = Night({"C-113": 1000}, gap_ms=400)
    check_ack(await api.post(n.start()))
    n.login("C-113", "23:00")  # lost
    t0 = time.perf_counter()
    check(await api.post(n.cashout("C-113", "23:01", 100)), "APPROVE", balance=900)
    waited = time.perf_counter() - t0
    assert waited < 1.0, f"gap_timeout_ms is 400 but seq 3 waited {waited:.2f}s: read it from config"


async def test_a_longer_configured_gap_is_not_cut_short(api):
    n = Night({"C-113": 0}, gap_ms=3000)
    check_ack(await api.post(n.start()))
    credit, debit = n.salary("C-113", "23:00", 1000), n.cashout("C-113", "23:01", 800)
    r_debit, r_credit = await api.burst([debit, credit], stagger_ms=2000)
    check(r_credit, "APPROVE", balance=1000)
    check(r_debit, "APPROVE", ["NONE"], balance=200)


async def test_duplicate_of_a_held_back_event_gets_the_same_answer(api):
    n = Night({"C-113": 0})
    check_ack(await api.post(n.start()))
    credit, debit = n.salary("C-113", "23:00", 1000), n.cashout("C-113", "23:01", 800)
    r1, r2, r_credit = await api.burst([debit, dict(debit), credit], stagger_ms=60)
    check(r_credit, "APPROVE", balance=1000)
    check(r1, "APPROVE", balance=200)
    check(r2, "APPROVE", balance=200)


async def test_late_copy_after_session_end_is_stale(api):
    n = Night({"C-113": 1000})
    check_ack(await api.post(n.start()))
    lost = n.login("C-113", "23:00")
    check_ack(await api.post(n.end("23:30")))
    check_error(await api.post(lost), 409, "STALE_SEQ")


async def test_rush_far_ahead_in_random_order(api):
    n = Night({"C-113": 5000, "C-200": 5000})
    check_ack(await api.post(n.start()))
    for i in range(30):
        c = "C-113" if i % 2 else "C-200"
        n.cashout(c, f"23:{i:02d}:{i:02d}", 700) if i % 5 else n.salary(c, f"23:{i:02d}:{i:02d}", 900)
    evs = n.events[1:]
    random.Random(7).shuffle(evs)
    rs = await api.burst(evs, stagger_ms=3)
    assert_responses(rs, expected_for(n))


async def test_a_gap_in_one_night_does_not_block_another(api):
    a, b = Night({"C-113": 1000}), Night({"C-113": 1000})
    check_ack(await api.post(a.start()))
    check_ack(await api.post(b.start()))
    a.login("C-113", "23:00")  # lost: night A waits 1.5 s on its seq 3
    waiting = a.cashout("C-113", "23:01", 10)
    slow: list = []

    async def night_a():
        slow.append(await api.post(waiting))

    async with task_group() as tg:
        tg.start_soon(night_a)
        await anyio.sleep(0.1)
        for i in range(5):
            r = await api.post(b.cashout("C-113", f"23:0{i}", 10))
            assert r.elapsed < 0.75, f"night B was slowed down by night A's gap: {r}"
    check(slow[0], "APPROVE", balance=990)


async def test_invalid_event_does_not_fill_its_slot(api):
    n = Night({"C-113": 1000})
    check_ack(await api.post(n.start()))
    good2 = n.cashout("C-113", "23:00", 300)
    check_error(await api.post(mutate(good2, "amount", -300)), 400, "INVALID_FIELD")
    r3 = await api.post(n.cashout("C-113", "23:01", 100))  # waits the gap: seq 2 never came valid
    check(r3, "APPROVE", balance=900)
    check_error(await api.post(good2), 409, "STALE_SEQ")


async def test_invalid_then_valid_copy_fills_the_slot(api):
    n = Night({"C-113": 1000})
    check_ack(await api.post(n.start()))
    good2, ev3 = n.cashout("C-113", "23:00", 300), n.cashout("C-113", "23:01", 100)
    check_error(await api.post(mutate(good2, "amount", "300")), 400, "INVALID_FIELD")
    r3, r2 = await api.burst([ev3, good2], stagger_ms=200)
    check(r2, "APPROVE", balance=700)
    check(r3, "APPROVE", balance=600)


async def test_compilation_failure_takes_its_turn(api):
    n = Night({"C-113": 1000}, rules=[rule("R-H", ALWAYS, "HOLD", "MULE_ACTIVITY")])
    check_ack(await api.post(n.start()))
    upd = n.rules_update("23:00", [{"id": "R-X", "priority": 1, "enabled": True, "text": "@fail"}])
    check_error(await api.post(upd), 422, "COMPILATION_FAILED")
    r = await api.post(n.transfer("C-113", "23:01", 100))
    check(r, "HOLD", ["MULE_ACTIVITY"], ["R-H"], [], balance=900)
    assert r.elapsed < 1.0, f"seq after a 422 waited {r.elapsed:.2f}s: the 422 event takes its seq's turn"


async def test_verdict_on_a_given_up_event_has_no_effect(api):
    n = Night({"C-113": 10000}, rules=[rule("R-H", leaf("event.amount", "eq", 4000), "HOLD", "MULE_ACTIVITY"),
                                       rule("R-P", leaf("counterparty.confirmed_fraud", "eq", True), "DECLINE",
                                            "MULE_ACTIVITY", priority=1)])
    check_ack(await api.post(n.start()))
    n.transfer("C-113", "23:00", 4000, to="X-666")  # lost
    check_ack(await api.post(n.verdict("23:01", ref_seq=2, verdict="FRAUD")))
    r = await api.post(n.transfer("C-113", "23:02", 100, to="X-666"))
    check(r, "APPROVE", ["NONE"], [], [], balance=9900, facts={"counterparty.confirmed_fraud": False})


async def test_mixed_wave_lost_duplicates_and_reordering(api):
    n = Night({"C-113": 2000, "C-200": 0})
    check_ack(await api.post(n.start()))
    e2 = n.salary("C-200", "23:00", 500)
    e3 = n.transfer("C-113", "23:01", 900, to="C-200", rail="INTERNAL")
    n.cashout("C-113", "23:02", 900)  # seq 4: lost
    e5 = n.cashout("C-200", "23:03", 1400)
    e6 = n.cashout("C-113", "23:04", 1000)
    check(await api.post(e2), "APPROVE", balance=500)
    rs = await api.burst([e5, e3, dict(e5), e6, dict(e3)], stagger_ms=20)
    assert_responses(rs, expected_for(n, lost={4}))
