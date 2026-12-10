"""Latency budgets.  The grader times out at 8 s per request and the service runs on a small
free-tier box, so in-process numbers must leave a wide margin."""

from __future__ import annotations

import statistics
import time

import pytest

from support.asserts import check_ack
from support.factory import Night, probe
from support.oracle import BUILTINS, FEATURES

pytestmark = [pytest.mark.perf, pytest.mark.fake_rules]


async def test_health_is_instant(api):
    t0 = time.perf_counter()
    for _ in range(20):
        r = await api.health()
        assert r.status == 200
    assert (time.perf_counter() - t0) / 20 < 0.05


@pytest.mark.slow
async def test_long_night_reading_every_feature(api):
    """A long night with a rule that reads all ~50 facts.  Rescanning the history per feature is fine
    (the reference does it: ~30 ms at 400 events); quadratic work or a blocking call is not."""
    n = Night({"C-1": 10**12, "C-2": 10**12}, rules=[probe(*FEATURES, *BUILTINS)])
    check_ack(await api.post(n.start()))
    lat = []
    for i in range(400):
        c = "C-1" if i % 3 else "C-2"
        h, m, s = 22, 31 + i // 60, i % 60
        at = f"{h % 24:02d}:{m:02d}:{s:02d}"
        kind = i % 6
        if kind == 0:
            ev = n.login(c, at, success=i % 4 == 0, device=f"D-{i % 5}")
        elif kind == 1:
            ev = n.card(c, at, 50 + i, card=f"K-{i % 3}")
        elif kind == 2:
            ev = n.cashout(c, at, 100 + i, agent=f"AG-{i % 7}")
        else:
            ev = n.transfer(c, at, 1000 + i, to=f"X-{i % 9}", device=f"D-{i % 5}")
        r = await api.post(ev)
        assert r.status == 200, r
        lat.append(r.elapsed)
    tail = sorted(lat)[int(len(lat) * 0.99) - 1]
    assert tail < 0.5, f"p99 {tail * 1000:.0f} ms, median {statistics.median(lat) * 1000:.1f} ms"
    late = statistics.mean(lat[-50:])
    assert late < 0.15, f"the last 50 events averaged {late * 1000:.0f} ms: per-event work grows too fast with history"
