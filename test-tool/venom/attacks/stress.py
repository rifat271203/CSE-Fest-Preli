"""Pushing for the breaking point. No marks here, but one crash during evaluation costs all of them.

Load tests use rule-free nights on purpose, so they measure the server and do not burn LLM credit."""
import asyncio
import json
import time

from ..english import L, rule, ruleset
from ..gen import random_ruleset
from ..night import people
from ..report import STRESS, pct
from ..runner import attack


async def rush_night(run, name, size=30, drop_first=False, rules=None):
    a, b = people(2, balance=20000)
    n = run.night(name, [a, b], dim=STRESS, rules=rules)
    await n.start()
    if drop_first: n.ev("CARD_TXN", a)
    evs = [n.ev("CARD_TXN", (a, b)[i % 2], dt=1, amount=500 + 37 * i) for i in range(size)]
    run.rng.shuffle(evs)
    rs = await n.wave(evs)
    await n.finish()
    return rs


@attack(STRESS, "eight nights start at once, each with a big ruleset to compile, while health is watched", group="stress")
async def compile_storm(run):
    async def part():
        a, = people(1, balance=90000)
        n = run.night("compile_storm", [a], rules=random_ruleset(run.rng, size=8, depth=3), dim=STRESS)
        t = time.perf_counter(); await n.start()
        took = time.perf_counter() - t
        await n.send(n.ev("CARD_TXN", a, amount=10)); await n.finish()
        return took
    ts = [x for x in await asyncio.gather(*[part() for _ in range(8)], return_exceptions=True) if isinstance(x, float)]
    run.rep.note(f"compile_storm: {len(ts)}/8 nights started, slowest start {max(ts, default=0):.1f} s of the 8 s allowed")


@attack(STRESS, "ten nights at once, each with 30 requests held back by a lost event: 300 open connections waiting", group="stress")
async def hold_pileup(run):
    rs = await asyncio.gather(*[rush_night(run, "hold_pileup", drop_first=True) for _ in range(10)], return_exceptions=True)
    ms = [r.ms for x in rs if isinstance(x, list) for r in x]
    if ms: run.rep.note(f"hold_pileup: held requests answered in p50 {pct(ms, .5):.0f} ms, worst {max(ms):.0f} ms of 8000 allowed")


@attack(STRESS, "one 300-event night: does each event get slower as history grows?", group="stress")
async def long_night(run):
    who = people(3, balance=10_000_000)
    from .correctness import watch
    n = run.night("long_night", who, dim=STRESS, rules=watch(["f.out_count_30m", "f.out_sum_90m", "f.senders_to_cp_60m", "f.mins_since_out", "f.dev_people_60m", "f.tr_max_60m"]))
    await n.start()
    ms = []
    for w in range(10):
        rs = await n.wave([n.ev("TRANSFER", who[i % 3], dt=7, amount=10 + i) for i in range(30)])
        ms.append(pct([r.ms for r in rs], .5))
    await n.finish()
    run.rep.note(f"long_night: median wave latency {ms[0]:.0f} ms at the start, {ms[-1]:.0f} ms after 300 events")


@attack(STRESS, "hundreds of nights opened and left open, then the first one is asked to continue", group="stress")
async def session_flood(run):
    a, = people(1, balance=5000)
    first = run.night("session_flood", [a], dim=STRESS)
    await first.start(); await first.send(first.ev("CARD_TXN", a, amount=100))
    sem = asyncio.Semaphore(20)

    async def open_one():
        async with sem:
            n = run.night("session_flood", people(20, balance=5000), dim=STRESS)
            await n.start(); await n.send(n.ev("CARD_TXN", n.who[0], amount=1)); n._grade()
    await asyncio.gather(*[open_one() for _ in range(600 if run.brutal else 200)], return_exceptions=True)
    await first.send(first.ev("CARD_TXN", a, amount=100)); await first.finish()


@attack(STRESS, "huge memos, giant objects, deep nesting, wrong methods and paths", group="stress")
async def abuse(run):
    a, = people(1, balance=90000)
    n = run.night("abuse", [a], dim=STRESS)
    await n.start()
    await n.send(n.ev("TRANSFER", a, memo="টাকা " * 40000))
    await n.send(n.ev("CARD_TXN", a, junk={f"k{i}": i for i in range(20000)}))
    deep = b'{"session_id":"x","seq":1,"type":"LOGIN","z":' + b"[" * 3000 + b"]" * 3000 + b"}"
    probes = [("deep nesting", "POST", "/decide", deep), ("5 MB body", "POST", "/decide", b'{"a":"' + b"x" * 5_000_000 + b'"}'), ("GET /decide", "GET", "/decide", None),
              ("POST /health", "POST", "/health", b"{}"), ("unknown path", "GET", "/../etc", None), ("PUT", "PUT", "/decide", b"{}")]
    for note, m, path, body in probes:
        r = await run.client.request(m, path, body)
        run.rep.check(STRESS, "abuse", f"{note}: answered without a 5xx", r.status is not None and r.status < 500, {"want": "any answer below 500", "got": r.status or r.err})
    await n.send(n.ev("CARD_TXN", a)); await n.finish()


@attack(STRESS, "clients that hang up while their event is being held back", group="stress")
async def hang_ups(run):
    a, = people(1, balance=90000)
    n = run.night("hang_ups", [a], dim=STRESS)
    await n.start()
    n.ev("CARD_TXN", a)                                                # lost, so everything after it is held
    gone = [n.ev("CARD_TXN", a, dt=1, amount=10 + i) for i in range(20)]
    await asyncio.gather(*[run.client.decide(json.dumps(e).encode(), timeout=.4) for e in gone])
    await asyncio.sleep(3)
    other = run.night("hang_ups", [a], dim=STRESS)
    await other.start(); await other.send(other.ev("CARD_TXN", a)); await other.finish()
    r = await run.decide(json.dumps(n.ev("CARD_TXN", a, amount=1)).encode())
    run.rep.check(STRESS, "hang_ups", "the night goes on after clients hang up", r.status == 200, {"want": 200, "got": r.status or r.err})


@attack(STRESS, "ramp: 30, 60, 120, 240, 480 requests in the same instant until something breaks", group="stress")
async def ramp(run):
    for nights in ((1, 2, 4, 8, 16, 32) if run.brutal else (1, 2, 4, 8, 16)):
        out = await asyncio.gather(*[rush_night(run, "ramp") for _ in range(nights)], return_exceptions=True)
        rs = [r for x in out if isinstance(x, list) for r in x]
        dead = [r for r in rs if r.status != 200]
        lost = sum(not isinstance(x, list) for x in out)
        ms = [r.ms for r in rs] or [0]
        run.rep.note(f"ramp {nights * 30:4} at once: {len(dead)} failed, {lost} nights never started, p50 {pct(ms, .5):.0f} ms, p95 {pct(ms, .95):.0f} ms, max {max(ms):.0f} ms")
        if lost or len(dead) > len(rs) * .1:
            run.rep.note(f"ramp: BREAKING POINT at about {nights * 30} simultaneous requests" + (" (inside what the grader may send)" if nights <= 8 else ""))
            break
        await asyncio.sleep(1)
