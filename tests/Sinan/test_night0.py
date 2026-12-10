"""The public practice night (P-03), replayed the way the grader plays it, plus harder deliveries.

Uses the real English rule texts: with --target live they go through the real compiler.
"""

from __future__ import annotations

import copy
import json
import random
import uuid
from pathlib import Path

import pytest

from support.asserts import diff_against_expected
from support.client import Api, Resp, task_group

NIGHT0 = Path(__file__).resolve().parents[2] / "problem_set" / "Night_Watch_Night_0.json"


def load_night0(session_id: str | None = None) -> dict:
    night = json.loads(NIGHT0.read_text(encoding="utf-8"))
    sid = session_id or f"N0-{uuid.uuid4().hex[:10]}"
    for d in night["deliveries"]:
        d["event"]["session_id"] = sid
    return night


async def deliver(api: Api, deliveries: list[dict]) -> list[tuple[dict, Resp]]:
    """'seq' deliveries one by one; consecutive 'ooo' deliveries of one block concurrently (≤100 ms stagger)."""
    out, i = [], 0
    while i < len(deliveries):
        d = deliveries[i]
        if d["wave"] == "ooo":
            j = i
            while j < len(deliveries) and deliveries[j]["wave"] == "ooo" and deliveries[j].get("block") == d.get("block"):
                j += 1
            block = deliveries[i:j]
            out += list(zip(block, await api.burst([b["event"] for b in block], stagger_ms=50)))
            i = j
        else:
            out.append((d, await api.post(d["event"])))
            i += 1
    return out


def assert_all_match(pairs: list[tuple[dict, Resp]]) -> None:
    problems = []
    for d, r in pairs:
        for p in diff_against_expected(r, d["status"], d["body"]):
            problems.append(f"seq {d['event']['seq']} ({d['event']['type']}): {p}")
    assert not problems, "\n".join(problems)


async def test_health(api):
    r = await api.health()
    assert r.status == 200 and r.body == {"status": "ok"}, r


async def test_night0_exact_grader_replay(api):
    night = load_night0()
    assert_all_match(await deliver(api, night["deliveries"]))


async def test_night0_in_seq_order(api):
    night = load_night0()
    ds = sorted(night["deliveries"], key=lambda d: d["event"]["seq"])
    assert_all_match([(d, await api.post(d["event"])) for d in ds])


async def test_night0_every_event_delivered_twice(api):
    """Duplicates must repeat the first answer exactly and must not move money twice."""
    night = load_night0()
    pairs = []
    for d in sorted(night["deliveries"], key=lambda d: d["event"]["seq"]):
        pairs.append((d, await api.post(d["event"])))
        pairs.append((d, await api.post(copy.deepcopy(d["event"]))))
    assert_all_match(pairs)


async def test_night0_everything_after_start_in_one_reversed_burst(api):
    night = load_night0()
    ds = sorted(night["deliveries"], key=lambda d: d["event"]["seq"])
    first, rest = ds[0], ds[1:][::-1]
    pairs = [(first, await api.post(first["event"]))]
    pairs += list(zip(rest, await api.burst([d["event"] for d in rest], stagger_ms=15)))
    assert_all_match(pairs)


async def test_night0_random_order_with_duplicates(api):
    rng = random.Random(3)
    night = load_night0()
    ds = sorted(night["deliveries"], key=lambda d: d["event"]["seq"])
    first, rest = ds[0], ds[1:]
    noisy = rest + [d for d in rest if rng.random() < 0.6]
    rng.shuffle(noisy)
    pairs = [(first, await api.post(first["event"]))]
    pairs += list(zip(noisy, await api.burst([copy.deepcopy(d["event"]) for d in noisy], stagger_ms=10)))
    assert_all_match(pairs)


@pytest.mark.slow
async def test_night0_six_copies_in_parallel(api):
    """Several nights at once (§6): six isolated copies of P-03 must each give the exact answers."""
    nights = [load_night0() for _ in range(6)]
    results: list[list[tuple[dict, Resp]]] = [[] for _ in nights]

    async def run(i: int) -> None:
        results[i] = await deliver(api, nights[i]["deliveries"])

    async with task_group() as tg:
        for i in range(len(nights)):
            tg.start_soon(run, i)
    for pairs in results:
        assert_all_match(pairs)
