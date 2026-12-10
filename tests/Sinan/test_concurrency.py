"""Concurrency (12 marks): rushes of up to ~30 requests, several nights at once, no lost updates,
no double spending, no deadlocks, every answer inside 8 s (§6)."""

from __future__ import annotations

import random

import anyio
import pytest

from support.asserts import check, check_ack
from support.client import task_group
from support.factory import Night, leaf, probe, rule
from support.runner import assert_responses, expected_for

pytestmark = pytest.mark.fake_rules


async def test_rush_of_30_in_seq_order_no_lost_updates(api):
    n = Night({"C-1": 30 * 100})
    check_ack(await api.post(n.start()))
    for i in range(30):
        n.cashout("C-1", f"23:{i:02d}", 100)
    rs = await api.burst(n.events[1:], stagger_ms=0)
    assert_responses(rs, expected_for(n))
    check(await api.post(n.cashout("C-1", "23:59", 1)), "DECLINE", ["INSUFFICIENT_FUNDS"], balance=0)


async def test_rush_that_overdraws_declines_exactly_the_right_ones(api):
    """31 debits of 100 on 3000: the last one, by seq, is declined - not a random one."""
    n = Night({"C-1": 3000})
    check_ack(await api.post(n.start()))
    for i in range(31):
        n.card("C-1", f"23:{i:02d}", 100)
    evs = n.events[1:]
    random.Random(1).shuffle(evs)
    rs = await api.burst(evs, stagger_ms=0)
    assert_responses(rs, expected_for(n))


async def test_internal_ping_pong(api):
    n = Night({"C-1": 1000, "C-2": 0})
    check_ack(await api.post(n.start()))
    for i in range(24):
        src, dst = ("C-1", "C-2") if i % 2 == 0 else ("C-2", "C-1")
        n.transfer(src, f"23:{i:02d}", 1000, to=dst, rail="INTERNAL")
    rs = await api.burst(n.events[1:][::-1], stagger_ms=2)
    assert_responses(rs, expected_for(n))


@pytest.mark.slow
async def test_eight_nights_in_parallel(api):
    nights = []
    for k in range(8):
        n = Night({"C-1": 5000, "C-2": 500},
                  rules=[rule("R-H", leaf("f.out_count_10m", "gte", 3), "HOLD", "MULE_ACTIVITY"),
                         probe("f.out_sum_15m")], capacity=2)
        n.start()
        for i in range(30):
            c = "C-1" if (i + k) % 3 else "C-2"
            if i % 7 == 0:
                n.salary(c, f"23:{i:02d}", 300)
            elif i % 5 == 0:
                n.transfer(c, f"23:{i:02d}", 250, to="C-2" if c == "C-1" else "C-1", rail="INTERNAL")
            else:
                n.card(c, f"23:{i:02d}", 90 + k)
        nights.append(n)
    results: dict[int, list] = {}

    async def run(k: int, n: Night) -> None:
        check_ack(await api.post(n.events[0]))
        rng = random.Random(k)
        rest = n.events[1:]
        got = []
        for i in range(0, len(rest), 10):
            wave = rest[i:i + 10]
            rng.shuffle(wave)
            got += await api.burst(wave, stagger_ms=5)
        results[k] = got

    async with task_group() as tg:
        for k, n in enumerate(nights):
            tg.start_soon(run, k, n)
    for k, n in enumerate(nights):
        assert_responses(results[k], expected_for(n), label=f"night {k}")


async def test_concurrent_identical_session_starts(api):
    n = Night({"C-1": 1000})
    start = n.start()
    for r in await api.burst([dict(start) for _ in range(10)], stagger_ms=0):
        check_ack(r)
    check(await api.post(n.card("C-1", "23:00", 1000)), "APPROVE", balance=0)


async def test_many_nights_start_at_once(api):
    nights = [Night({"C-1": 1000 + i}) for i in range(20)]
    for r in await api.burst([n.start() for n in nights], stagger_ms=0):
        check_ack(r)
    rs = await api.burst([n.card("C-1", "23:00", 1000) for n in nights], stagger_ms=0)
    for i, r in enumerate(rs):
        check(r, "APPROVE", balance=i)


@pytest.mark.slow
async def test_held_back_rush_releases_in_order(api):
    """Seq 2 arrives last, 400 ms after 29 later events: everything waits for it, nothing is given up."""
    n = Night({"C-1": 0})
    check_ack(await api.post(n.start()))
    first = n.salary("C-1", "23:00", 2900)
    for i in range(29):
        n.cashout("C-1", f"23:{i + 1:02d}", 100)
    rs: list = []

    async def later():
        rs.extend(await api.burst(n.events[2:], stagger_ms=0))

    async with task_group() as tg:
        tg.start_soon(later)
        await anyio.sleep(0.4)
        rs.append(await api.post(first))
    assert_responses(rs, expected_for(n))


async def test_duplicate_storm_across_nights(api):
    a, b = Night({"C-1": 500}), Night({"C-1": 500})
    check_ack(await api.post(a.start()))
    check_ack(await api.post(b.start()))
    ea, eb = a.card("C-1", "23:00", 300), b.card("C-1", "23:00", 400)
    rs = await api.burst([dict(ea) if i % 2 else dict(eb) for i in range(30)], stagger_ms=0)
    for i, r in enumerate(rs):
        check(r, "APPROVE", balance=200 if i % 2 else 100)


@pytest.mark.slow
async def test_every_answer_within_8_seconds_under_load(api):
    nights = [Night({"C-1": 10**6}, rules=[probe("f.out_count_30m", "f.out_sum_90m", "f.cust_amt_60m")])
              for _ in range(6)]
    for n in nights:
        check_ack(await api.post(n.start()))
        for i in range(30):
            n.transfer("C-1", f"23:{i:02d}", 10 + i)
    rs = await api.burst([e for n in nights for e in n.events[1:]], stagger_ms=0)
    slowest = max(r.elapsed for r in rs)
    assert slowest < 8.0, f"slowest answer took {slowest:.2f}s"
    for n in nights:
        assert_responses([r for r in rs if r.event["session_id"] == n.sid], expected_for(n))
