"""Differential fuzzing: random nights (random rules, random events, every event type, verdicts,
rule updates, internal transfers, holds, freezes) delivered the way the grader does it, compared
answer by answer with the reference model.  `--fuzz-seeds N --fuzz-events M` scale it up.

A failure prints the seed: rerun with  -k "fuzz_seed-7"  style selection, e.g.
    uv run pytest tests/Sinan/test_fuzz_differential.py -k "in_order and 7"
"""

from __future__ import annotations

import copy
import random

import pytest

from support.asserts import check_ack
from support.client import task_group
from support.fuzz import random_night, waves
from support.runner import assert_responses, expected_for

pytestmark = [pytest.mark.fuzz, pytest.mark.fake_rules]


async def test_in_order(api, fuzz_seed, fuzz_events):
    n = random_night(1000 + fuzz_seed, fuzz_events)
    rs = await api.play(n.events)
    assert_responses(rs, expected_for(n), label=f"seed {1000 + fuzz_seed}")


async def test_waves_with_duplicates(api, fuzz_seed, fuzz_events):
    seed = 2000 + fuzz_seed
    n, rng = random_night(seed, fuzz_events), random.Random(seed)
    rs = [await api.post(n.events[0])]
    for wave in waves(rng, n.events[1:]):
        rs += await api.burst(wave, stagger_ms=rng.choice([0, 3, 10, 25]))
    assert_responses(rs, expected_for(n), label=f"seed {seed}")


@pytest.mark.slow
async def test_lost_events(api, fuzz_seed, fuzz_events):
    seed = 3000 + fuzz_seed
    n, rng = random_night(seed, fuzz_events, gap_ms=300), random.Random(seed)
    lost = set(rng.sample(range(2, len(n.events) + 1), k=rng.randint(1, 3)))
    rs = [await api.post(n.events[0])]
    delivered = [e for e in n.events[1:] if e["seq"] not in lost]
    for wave in waves(rng, delivered, dup_rate=0.1):
        rs += await api.burst(wave, stagger_ms=3)
    assert_responses(rs, expected_for(n, lost), label=f"seed {seed}, lost {sorted(lost)}")
    for s in sorted(lost):  # late copies are stale now
        late = await api.post(copy.deepcopy(n.events[s - 1]))
        assert late.status == 409 and late.body.get("error") == "STALE_SEQ", f"seed {seed}: late seq {s}: {late}"


@pytest.mark.slow
async def test_parallel_nights(api, fuzz_seed, fuzz_events):
    seeds = [4000 + 10 * fuzz_seed + k for k in range(4)]
    nights = [random_night(s, fuzz_events) for s in seeds]
    out: dict[int, list] = {}

    async def run(k: int) -> None:
        rng = random.Random(seeds[k])
        check_ack(await api.post(nights[k].events[0]))
        got = []
        for wave in waves(rng, nights[k].events[1:]):
            got += await api.burst(wave, stagger_ms=5)
        out[k] = got

    async with task_group() as tg:
        for k in range(len(nights)):
            tg.start_soon(run, k)
    for k, n in enumerate(nights):
        assert_responses(out[k], expected_for(n), label=f"seed {seeds[k]}")


@pytest.mark.ambiguous
async def test_in_order_with_overlapping_non_stop_rules(api, fuzz_seed, fuzz_events):
    """Same, but rules may match together (decision/reason combination is our interpretation)."""
    n = random_night(5000 + fuzz_seed, fuzz_events, all_stop=False)
    rs = await api.play(n.events)
    assert_responses(rs, expected_for(n), label=f"seed {5000 + fuzz_seed}")
