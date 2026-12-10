"""End-to-end nights through the REAL rule compiler (OpenRouter), timed against the grader's 8 s limit.

Costs a little OpenRouter credit, so it only runs with --llm:

    uv run pytest tests/Sinan/test_e2e_live_llm.py --llm -v
    uv run pytest tests/Sinan/test_e2e_live_llm.py --llm --target live --live-url https://...

Nothing here is faked: SESSION_START / RULES_UPDATE carry English rule texts, the service compiles
them (hand-written parser first, LLM fallback), and every answer is checked against the reference
model.  Two compile modes on the in-process app:
  deployed   the app exactly as it ships (parser first, LLM only for texts the parser declines)
  llm_only   the parser is switched off, so EVERY rule text goes to the LLM: the worst case
With --target live only `deployed` runs (we cannot switch a deployed parser off).

Every request is timed; the table printed at the end of the run shows p50 / p95 / max per group.
"""

from __future__ import annotations

import copy
import time

import anyio
import pytest

from support import catalog, latency
from support.client import GRADER_TIMEOUT, Api, Resp, task_group
from support.factory import Night, text_rule
from support.runner import assert_responses, expected_for

from .test_night0 import assert_all_match, deliver, load_night0

pytestmark = [pytest.mark.llm, pytest.mark.slow]

TEXT = {name: text for name, text, _, _ in catalog.ENTRIES}
# Texts whose meaning is unambiguous (no deliberate traps): used to build whole nights.
NIGHT_RULES = ["night0-R1-ATO-02", "night0-R2-ATO-03", "card-burst", "memo-missing", "bangla-memo",
               "gambling-pos", "nested-either"]
UPDATE_RULES = ["dormant", "agents", "small-cards", "confirmed-fraud"]
# Rule sets handed to parallel nights; each night gets a different mix.
MIXES = [
    ["night0-R1-ATO-02", "card-burst", "memo-missing"],
    ["night0-R2-ATO-03", "bangla-memo", "gambling-pos"],
    ["nested-either", "agents", "small-cards"],
    ["dormant", "confirmed-fraud", "aged-new-payee"],
    ["device-people", "reset-method-login", "beneficiary-reset"],
    ["night-hours", "away-from-home", "new-device"],
    ["last-memo-missing", "negative-number", "card-online-abroad"],
    ["elderly-scam-memo", "mule-incl-current", "night0-R2-ATO-02"],
]


# --------------------------------------------------------------------------- fixtures
@pytest.fixture(params=["deployed", "llm_only"])
def mode(request, monkeypatch, target):
    if request.param == "llm_only":
        if target == "live":
            pytest.skip("cannot switch the parser off in a deployed service")
        import app.compiler as comp

        monkeypatch.setattr(comp, "_try_parser", lambda text: None)
    return request.param


@pytest.fixture(autouse=True)
def _needs_key(target):
    import os

    if target != "live" and not (os.environ.get("OPENROUTER_API_KEY") and os.environ.get("OPENROUTER_MODEL")):
        pytest.skip("OPENROUTER_API_KEY / OPENROUTER_MODEL not set (put them in .env)")


# --------------------------------------------------------------------------- helpers
def timed(rs: list[Resp], group: str, limit: float = GRADER_TIMEOUT) -> None:
    """Record every latency and fail if any answer took `limit` seconds or more."""
    slow = []
    for r in rs:
        latency.record(group, f"seq {r.seq} {(r.event or {}).get('type')}", r.elapsed)
        if r.elapsed >= limit:
            slow.append(str(r))
    assert not slow, f"{len(slow)} answer(s) took {limit:.1f} s or more:\n" + "\n".join(slow)


def no_422(rs: list[Resp]) -> None:
    bad = [str(r) for r in rs if r.status == 422]
    assert not bad, "the compiler rejected a well-formed ruleset (COMPILATION_FAILED is never expected):\n" + "\n".join(bad)


def scenario_night(rule_names=NIGHT_RULES, update_names=UPDATE_RULES) -> Night:
    """One night that makes most of the rules fire, with a RULES_UPDATE in the middle."""
    n = Night({"C-113": 400000, "C-205": 500000, "C-310": 90000},
              rules=[text_rule(f"R-{i + 1}", TEXT[k], priority=10 * (i + 1)) for i, k in enumerate(rule_names)],
              profiles={"C-205": {"segment": "ELDERLY", "age_band": "60+"},
                        "C-310": {"last_active_days": 400, "avg_monthly_out": 20000}})
    n.start()
    n.login("C-113", "22:31"); n.login("C-113", "22:32"); n.sim_swap("C-113", "22:33")
    n.transfer("C-113", "22:34", 10000, memo="bonus offer")  # failed logins + SIM swap, "bonus" memo
    for i, m in enumerate(["22:40", "22:41", "22:42", "22:43"]):
        n.card("C-113", m, 6000 + i, card="K-9")  # 4th: card used 3+ times in 10 min, > 5000
    n.card("C-205", "22:45", 3000, category="GAMBLING", entry_mode="POS")
    n.card("C-205", "22:46", 2500, country="US", entry_mode="ONLINE")
    n.transfer("C-205", "22:50", 40000, to="X-900", name="Prize Desk")  # no memo, elderly, > 30000
    n.transfer("C-205", "22:52", 5000, to="X-901", rail="RTGS", memo="বিনিয়োগ লাভ")
    n.transfer("C-113", "22:55", 60000, to="X-777")  # SIM swap + new payee + >= 50000: decline + freeze
    n.bill("C-113", "22:56", 500)  # frozen
    n.salary("C-113", "22:57", 20000)  # money in still credits a frozen account
    n.rules_update("23:30", [text_rule(f"U-{i + 1}", TEXT[k], priority=10 * (i + 1))
                             for i, k in enumerate(update_names)])
    n.cashout("C-310", "23:31", 19000, agent="AG-1")  # dormant 400 days, >= 90% of monthly avg
    for i, m in enumerate(["23:40", "23:42", "23:44"]):
        n.cashout("C-205", m, 1000, agent=f"AG-{i + 1}")  # 3rd: three different agents in 90 min
    for m in ["23:50", "23:51", "23:52"]:
        n.card("C-205", m, 50, card="K-2")  # 3rd: two small card payments before it
    n.end("03:59")
    return n


def night_from(names: list[str]) -> Night:
    n = Night({"C-113": 300000, "C-205": 300000},
              rules=[text_rule(f"R-{i + 1}", TEXT[k], priority=10 * (i + 1)) for i, k in enumerate(names)],
              profiles={"C-205": {"segment": "ELDERLY", "age_band": "60+"}})
    n.start()
    n.login("C-113", "22:31", success=True)
    n.transfer("C-113", "22:33", 25000)
    n.card("C-205", "22:35", 80, card="K-3"); n.card("C-205", "22:36", 90, card="K-3")
    n.card("C-205", "22:37", 95, card="K-3")
    n.transfer("C-205", "22:40", 35000, memo="you won a PRIZE")
    n.cashout("C-113", "01:10", 12000)
    n.end("03:59")
    return n


# --------------------------------------------------------------------------- single nights
async def test_health_answers_fast(api):
    r = await api.health()
    latency.record("health", "GET /health", r.elapsed)
    assert r.status == 200 and r.body == {"status": "ok"}


async def test_night0_replay_with_real_compiler(api, mode):
    """The public night, delivered the way the grader delivers it, with the real compiler."""
    pairs = await deliver(api, load_night0()["deliveries"])
    timed([r for _, r in pairs], f"night0 replay [{mode}]")
    no_422([r for _, r in pairs])
    assert_all_match(pairs)


async def test_scenario_night_in_order(api, mode):
    """7 English rules at SESSION_START, 4 more in a RULES_UPDATE, events that make them fire."""
    n = scenario_night()
    rs = await api.play(n.events)
    timed(rs, f"scenario night [{mode}]")
    no_422(rs)
    assert_responses(rs, expected_for(n), f"scenario night [{mode}]")


async def test_session_start_with_every_catalog_rule(api, mode):
    """The biggest ruleset we have (every catalog text) must still compile inside the 8 s window."""
    names = [name for name, _, _, _ in catalog.ENTRIES]
    n = Night({"C-113": 100000},
              rules=[text_rule(f"R-{i + 1:02d}", TEXT[k], priority=i + 1) for i, k in enumerate(names)])
    n.start()
    n.transfer("C-113", "22:40", 1000)
    n.end("03:59")
    rs = await api.play(n.events)
    timed(rs, f"start with {len(names)} rules [{mode}]")
    no_422(rs)
    assert rs[0].status == 200


async def test_scenario_night_out_of_order_with_duplicates(api, mode):
    """After the ACK: everything else in one shuffled burst with duplicates, while the rules compile."""
    import random

    n = scenario_night()
    first, rest = n.events[0], n.events[1:]
    rng = random.Random(7)
    noisy = rest + [copy.deepcopy(e) for e in rest if rng.random() < 0.4]
    rng.shuffle(noisy)
    rs = [await api.post(first)]
    rs += await api.burst(noisy, stagger_ms=20)
    timed(rs, f"scenario burst [{mode}]")
    no_422(rs)
    assert_responses(rs, expected_for(n), f"scenario burst [{mode}]")


# --------------------------------------------------------------------------- concurrency
async def test_parallel_nights_start_at_once(api, mode):
    """8 nights send SESSION_START at the same moment, each with a different English ruleset,
    then play their events in parallel.  Every answer < 8 s and correct, nights fully isolated."""
    nights = [night_from(m) for m in MIXES]
    results: list[list[Resp]] = [[] for _ in nights]

    async def run(i: int) -> None:
        results[i] = await api.play(nights[i].events)

    t0 = time.perf_counter()
    async with task_group() as tg:
        for i in range(len(nights)):
            tg.start_soon(run, i)
    latency.record(f"8 parallel nights, wall clock [{mode}]", "all nights", time.perf_counter() - t0)
    for i, (n, rs) in enumerate(zip(nights, results)):
        timed(rs, f"8 parallel nights [{mode}]")
        no_422(rs)
        assert_responses(rs, expected_for(n), f"night {i} ({', '.join(MIXES[i])})")


async def test_same_ruleset_started_by_many_nights_at_once(api, mode):
    """12 nights start with the SAME texts at the same moment (cold cache, thundering herd)."""
    nights = [scenario_night() for _ in range(12)]
    starts = await api.burst([n.events[0] for n in nights])
    timed(starts, f"12 identical starts at once [{mode}]")
    no_422(starts)
    results: list[list[Resp]] = [[] for _ in nights]

    async def run(i: int) -> None:
        results[i] = await api.play(nights[i].events[1:])

    async with task_group() as tg:
        for i in range(len(nights)):
            tg.start_soon(run, i)
    for i, (n, rs) in enumerate(zip(nights, results)):
        timed(rs, f"12 identical nights, events [{mode}]")
        assert_responses([starts[i], *rs], expected_for(n), f"night {i}")


async def test_other_nights_stay_fast_while_rules_compile(api, mode):
    """While one night's SESSION_START is compiling a large ruleset, other nights' events and /health
    must keep answering quickly: compiling must not block the server."""
    busy = Night({"C-113": 100000}, rules=[text_rule(f"R-{i + 1:02d}", t, priority=i + 1)
                                          for i, (_, t, _, _) in enumerate(catalog.ENTRIES)])
    busy_start = busy.start()
    calm = Night({"C-113": 500000})  # no rules: nothing to compile
    calm.start()
    for k in range(20):
        calm.transfer("C-113", f"22:{31 + k}", 100 + k)
    calm.end("03:59")
    assert (await api.post(calm.events[0])).status == 200

    fast: list[Resp] = []
    health: list[float] = []
    busy_resp: list[Resp] = []

    async def compile_big() -> None:
        busy_resp.append(await api.post(busy_start))

    async def meanwhile() -> None:
        await anyio.sleep(0.05)
        for ev in calm.events[1:]:
            fast.append(await api.post(ev))
            h = await api.health()
            health.append(h.elapsed)

    async with task_group() as tg:
        tg.start_soon(compile_big)
        tg.start_soon(meanwhile)
    timed(busy_resp, f"big start under load [{mode}]")
    no_422(busy_resp)
    timed(fast, f"other night while compiling [{mode}]", limit=1.0)
    for s in health:
        latency.record(f"health while compiling [{mode}]", "GET /health", s)
    assert max(health) < 1.0, f"/health took {max(health):.2f} s while another night compiled"
    assert_responses(fast, expected_for(calm), "calm night")


async def test_parallel_rules_updates(api, mode):
    """6 nights already running all send a RULES_UPDATE with new English texts at the same moment."""
    nights = []
    for _ in range(6):
        n = Night({"C-205": 300000}, profiles={"C-205": {"segment": "ELDERLY", "age_band": "60+"}})
        n.start()
        n.rules_update("22:40", [text_rule(f"U-{i + 1}", TEXT[k], priority=10 * (i + 1))
                                 for i, k in enumerate(UPDATE_RULES + ["nested-either"])])
        for i, m in enumerate(["22:50", "22:52", "22:54"]):
            n.cashout("C-205", m, 1000, agent=f"AG-{i + 1}")
        n.transfer("C-205", "22:58", 40000)
        n.end("03:59")
        nights.append(n)
    for n in nights:
        assert (await api.post(n.events[0])).status == 200
    updates = await api.burst([n.events[1] for n in nights])
    timed(updates, f"6 RULES_UPDATE at once [{mode}]")
    no_422(updates)
    for i, n in enumerate(nights):
        rs = await api.play(n.events[2:])
        timed(rs, f"after RULES_UPDATE [{mode}]")
        assert_responses([updates[i], *rs], expected_for(n), f"night {i}")


async def test_mixed_rush_across_nights(api, mode):
    """4 nights at once, each delivering its events in a shuffled burst right after its ACK."""
    import random

    nights = [night_from(m) for m in MIXES[:4]]
    results: list[list[Resp]] = [[] for _ in nights]

    async def run(i: int) -> None:
        n = nights[i]
        rest = n.events[1:]
        random.Random(i).shuffle(rest)
        results[i] = [await api.post(n.events[0])] + await api.burst(rest, stagger_ms=10)

    async with task_group() as tg:
        for i in range(len(nights)):
            tg.start_soon(run, i)
    for i, (n, rs) in enumerate(zip(nights, results)):
        timed(rs, f"4-night rush [{mode}]")
        no_422(rs)
        assert_responses(rs, expected_for(n), f"night {i}")
