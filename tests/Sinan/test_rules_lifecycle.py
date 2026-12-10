"""Rulesets over a night: SESSION_START, RULES_UPDATE, 422 COMPILATION_FAILED (Rule Language §1.8),
and the 8-second budget that includes compiling (the LLM is slow: about 3 s per call)."""

from __future__ import annotations

import time

import anyio
import pytest

from support.asserts import check, check_ack, check_error
from support.client import task_group
from support.factory import ALWAYS, Night, leaf, probe, rule

pytestmark = pytest.mark.fake_rules
FAIL = {"id": "R-BAD", "priority": 1, "enabled": True, "text": "@fail: the compiler cannot read this"}


def slow(rid: str, secs: float, when=ALWAYS, decision="HOLD", reason="MULE_ACTIVITY", priority=10) -> dict:
    r = rule(rid, when, decision, reason, priority=priority)
    r["text"] = f"@sleep:{secs}:{r['text']}"
    return r


async def test_failed_session_start_night_exists_with_default_and_no_rules(api):
    n = Night({"C-1": 10_000}, rules=[FAIL, rule("R-OK", ALWAYS, "DECLINE", "MULE_ACTIVITY")],
              default=("HOLD", "NONE"))
    start = n.start()
    check_error(await api.post(start), 422, "COMPILATION_FAILED")
    check_error(await api.post(dict(start)), 422, "COMPILATION_FAILED")
    r = await api.post(n.transfer("C-1", "23:00", 100))
    check(r, "HOLD", ["NONE"], [], [], balance=9900, facts={})
    assert r.elapsed < 1.0, "the failed SESSION_START took its turn; seq 2 must not wait for a gap"


async def test_failed_rules_update_keeps_previous_ruleset(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-1", leaf("event.amount", "eq", 7), "DECLINE", "CARD_TESTING")])
    check_ack(await api.post(n.start()))
    check_error(await api.post(n.rules_update("23:00", [FAIL, rule("R-2", ALWAYS, "HOLD", "MULE_ACTIVITY")],
                                              default=("DECLINE", "MULE_ACTIVITY"))), 422, "COMPILATION_FAILED")
    check(await api.post(n.card("C-1", "23:01", 7)), "DECLINE", ["CARD_TESTING"], ["R-1"], [], balance=10_000)
    check(await api.post(n.card("C-1", "23:02", 8)), "APPROVE", ["NONE"], [], [], balance=9992)


async def test_rules_update_replaces_rules_and_default_entirely(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-1", ALWAYS, "HOLD", "MULE_ACTIVITY")], default=("DECLINE", "NONE"))
    check_ack(await api.post(n.start()))
    check(await api.post(n.card("C-1", "23:00", 10)), "HOLD", ["MULE_ACTIVITY"], ["R-1"], balance=9990)
    check_ack(await api.post(n.rules_update("23:01", [rule("R-2", leaf("event.amount", "eq", 5), "DECLINE",
                                                           "CARD_TESTING")], default=("APPROVE", "NONE"))))
    check(await api.post(n.card("C-1", "23:02", 10)), "APPROVE", ["NONE"], [], [], balance=9980)
    check(await api.post(n.card("C-1", "23:03", 5)), "DECLINE", ["CARD_TESTING"], ["R-2"], [], balance=9980)


async def test_two_updates_in_a_row_last_one_wins(api):
    n = Night({"C-1": 10_000})
    check_ack(await api.post(n.start()))
    check_ack(await api.post(n.rules_update("23:00", [rule("R-1", ALWAYS, "DECLINE", "MULE_ACTIVITY")])))
    check_ack(await api.post(n.rules_update("23:01", [rule("R-2", ALWAYS, "HOLD", "ACCOUNT_TAKEOVER")])))
    check(await api.post(n.card("C-1", "23:02", 10)), "HOLD", ["ACCOUNT_TAKEOVER"], ["R-2"], [], balance=9990)


async def test_rule_order_comes_from_priority_not_array_order(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-LATE", ALWAYS, "HOLD", "MULE_ACTIVITY", stop=True, priority=50),
                                      rule("R-EARLY", ALWAYS, "DECLINE", "CARD_TESTING", stop=True, priority=5)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.card("C-1", "23:00", 10)), "DECLINE", ["CARD_TESTING"], ["R-EARLY"], [])


@pytest.mark.slow
async def test_six_slow_rules_compile_in_parallel_within_8s(api):
    """6 rules x 2 s: sequential compiling takes 12 s and times out; in parallel about 2 s."""
    rules = [slow(f"R-{i}", 2.0, leaf("event.amount", "eq", 1000 + i)) for i in range(6)]
    n = Night({"C-1": 10_000}, rules=rules)
    t0 = time.perf_counter()
    check_ack(await api.post(n.start()))
    took = time.perf_counter() - t0
    assert took < 7.0, f"SESSION_START took {took:.1f}s: compile the rules concurrently"
    check(await api.post(n.card("C-1", "23:00", 1003)), "HOLD", matched=["R-3"])


@pytest.mark.slow
async def test_slow_rules_update_in_parallel_within_8s(api):
    n = Night({"C-1": 10_000})
    check_ack(await api.post(n.start()))
    t0 = time.perf_counter()
    check_ack(await api.post(n.rules_update("23:00", [slow(f"R-{i}", 2.0) for i in range(5)])))
    assert time.perf_counter() - t0 < 7.0


@pytest.mark.slow
async def test_compiling_one_night_does_not_block_another(api):
    """A synchronous LLM call inside an async handler freezes the whole server."""
    busy = Night({"C-1": 10_000}, rules=[slow("R-S", 3.0)])
    other = Night({"C-1": 10_000})
    check_ack(await api.post(other.start()))
    lat: list[float] = []

    async def compile_busy():
        check_ack(await api.post(busy.start()))

    async with task_group() as tg:
        tg.start_soon(compile_busy)
        await anyio.sleep(0.3)
        for i in range(5):
            r = await api.post(other.card("C-1", f"23:0{i}", 10))
            check(r, "APPROVE")
            lat.append(r.elapsed)
    assert max(lat) < 1.0, f"other night stalled while compiling: latencies {[round(x, 2) for x in lat]}"


@pytest.mark.slow
async def test_events_that_arrive_during_a_slow_rules_update_wait_for_it(api):
    n = Night({"C-1": 10_000})
    check_ack(await api.post(n.start()))
    upd = n.rules_update("23:00", [slow("R-D", 2.0, decision="DECLINE")])
    card = n.card("C-1", "23:01", 10)
    r_upd, r_card = await api.burst([upd, card], stagger_ms=100)
    check_ack(r_upd)
    check(r_card, "DECLINE", ["MULE_ACTIVITY"], ["R-D"], [], balance=10_000)


async def test_disabled_rules_are_not_needed_to_compile(api, compiler):
    n = Night({"C-1": 10_000}, rules=[rule("R-ON", ALWAYS, "HOLD", "MULE_ACTIVITY"),
                                      {"id": "R-OFF", "priority": 1, "enabled": False, "text": "@fail: disabled"}])
    r = await api.post(n.start())
    if r.status == 422:
        pytest.xfail("AMBIGUOUS: a disabled rule that fails to compile made the whole ruleset fail")
    check_ack(r)
    check(await api.post(n.card("C-1", "23:00", 10)), "HOLD", matched=["R-ON"])


async def test_empty_ruleset_compiles_without_calling_the_llm(api, compiler):
    n = Night({"C-1": 10_000}, rules=[], default=("DECLINE", "MULE_ACTIVITY"))
    check_ack(await api.post(n.start()))
    check(await api.post(n.card("C-1", "23:00", 10)), "DECLINE", ["MULE_ACTIVITY"], [], [], balance=10_000)
    assert compiler.calls == [], f"nothing to compile, yet the compiler was called: {compiler.calls}"


async def test_duplicate_session_start_does_not_recompile(api, compiler):
    """Recompiling on every duplicate costs about 3 s of LLM time per copy, inside the 8 s budget."""
    n = Night({"C-1": 10_000}, rules=[rule("R-1", ALWAYS), probe("f.out_count_10m")])
    start = n.start()
    check_ack(await api.post(start))
    for r in await api.burst([dict(start), dict(start), dict(start)], stagger_ms=0):
        check_ack(r)
    assert len(compiler.calls) == 2, f"2 rule texts, but the compiler was called {len(compiler.calls)} times"
