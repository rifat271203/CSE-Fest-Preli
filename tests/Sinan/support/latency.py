"""Collects request latencies from the end-to-end LLM tests and prints a summary at the end of the run."""

from __future__ import annotations

import statistics
from collections import defaultdict

# group label -> list of (description, seconds)
RECORDS: dict[str, list[tuple[str, float]]] = defaultdict(list)


def record(group: str, what: str, seconds: float) -> None:
    RECORDS[group].append((what, seconds))


def _pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    k = max(0, min(len(xs) - 1, round(p / 100 * (len(xs) - 1))))
    return xs[k]


def summary_lines() -> list[str]:
    if not RECORDS:
        return []
    lines = [f"{'group':<44} {'n':>4} {'p50':>7} {'p95':>7} {'max':>7}  slowest"]
    for group in sorted(RECORDS):
        rows = RECORDS[group]
        xs = [s for _, s in rows]
        worst = max(rows, key=lambda r: r[1])
        lines.append(
            f"{group:<44} {len(xs):>4} {statistics.median(xs):>6.2f}s {_pct(xs, 95):>6.2f}s {max(xs):>6.2f}s  {worst[0]}"
        )
    return lines
