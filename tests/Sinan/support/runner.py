"""Compare whole nights of responses with the oracle."""

from __future__ import annotations

from support.asserts import diff_against_expected
from support.client import Resp
from support.factory import Night
from support.fakes import fake_compile
from support.oracle import expected_night


def expected_for(n: Night, lost: set[int] | frozenset[int] = frozenset()) -> dict[int, tuple[int, dict]]:
    """Expected answer per seq when the night is processed in order without the `lost` seqs."""
    return expected_night([e for e in n.events if e["seq"] not in lost], fake_compile)


def assert_responses(rs: list[Resp], expected: dict[int, tuple[int, dict]], label: str = "") -> None:
    problems = []
    for r in rs:
        status, body = expected[r.seq]
        for p in diff_against_expected(r, status, body):
            problems.append(f"seq {r.seq} {r.event.get('type')}: {p}")
    if problems:
        head = f"{label}: " if label else ""
        raise AssertionError(f"{head}{len(problems)} problem(s); first ones:\n" + "\n".join(problems[:25]))
