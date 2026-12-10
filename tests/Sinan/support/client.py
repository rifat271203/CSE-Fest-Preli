"""Thin async client that talks to the service the way the grader does."""

from __future__ import annotations

import contextlib
import json
import time
from dataclasses import dataclass, field
from typing import Any

import anyio
import httpx
import pytest

GRADER_TIMEOUT = 8.0  # Problem Statement §6.2: no answer within 8 s = every check fails

CONTRACT = """\
The service has no rule-compiler hook the tests can replace.

Tests feed compiled rules as text "@json:{...}" and swap the LLM for a fake one, so they are
deterministic and never spend credit.  By default they replace

    # app/compiler/llm.py
    async def compile_rule(text: str) -> dict:    # a plain `def` works too
        '''English rule text -> {"when": <condition>, "then": {"decision", "reason", "freeze"},
        "stop": bool}  (Rule Language §1.1, without "id").  Raise on failure -> 422.'''

which the app must call at run time as `llm.compile_rule(...)` (module attribute lookup),
so monkeypatching works.  Point elsewhere with NW_COMPILER_HOOK=module.path:function_name.
"""


@dataclass
class Resp:
    status: int
    body: Any
    elapsed: float
    event: dict | None = field(default=None, repr=False)

    @property
    def seq(self) -> int | None:
        return self.event.get("seq") if isinstance(self.event, dict) else None

    def __str__(self) -> str:
        return f"seq={self.seq} HTTP {self.status} {json.dumps(self.body, ensure_ascii=False)} ({self.elapsed*1000:.0f} ms)"


class Api:
    def __init__(self, client: httpx.AsyncClient, *, live: bool = False, compiler: Any = None):
        self.client = client
        self.live = live
        self.compiler = compiler

    def _guard(self, event: Any) -> None:
        """Fail loudly when a test needs the fake compiler and it is unavailable."""
        if not isinstance(event, dict):
            return
        rules = None
        if event.get("type") == "SESSION_START":
            config = event.get("config")
            rules = config.get("rules") if isinstance(config, dict) else None
        elif event.get("type") == "RULES_UPDATE":
            rules = event.get("rules")
        listed = rules.get("rules") if isinstance(rules, dict) else None
        texts = [r.get("text") for r in listed if isinstance(r, dict)] if isinstance(listed, list) else []
        texts = [t for t in texts if isinstance(t, str)]
        if not texts:
            return
        if self.live:
            if any(t.startswith("@") for t in texts):
                pytest.skip("synthetic rule text needs the fake compiler; not available against a live URL")
            return
        state = getattr(self.compiler, "state", "patched")
        if state.startswith("missing"):
            pytest.fail(f"{CONTRACT}\n({state})", pytrace=False)

    async def health(self, timeout: float = 90.0) -> Resp:
        t0 = time.perf_counter()
        with anyio.fail_after(timeout):
            r = await self.client.get("/health")
        return Resp(r.status_code, _json(r), time.perf_counter() - t0)

    async def post(self, event: Any = None, *, raw: bytes | None = None, timeout: float = GRADER_TIMEOUT + 0.5) -> Resp:
        if raw is None:
            self._guard(event)
            raw = json.dumps(event, ensure_ascii=False).encode()
        t0 = time.perf_counter()
        try:
            with anyio.fail_after(timeout):
                r = await self.client.post("/decide", content=raw, headers={"content-type": "application/json"})
        except TimeoutError:
            seq = event.get("seq") if isinstance(event, dict) else None
            pytest.fail(f"no response within {timeout:.1f} s for seq={seq} (grader timeout is 8 s)", pytrace=False)
        return Resp(r.status_code, _json(r), time.perf_counter() - t0, event)

    async def play(self, events: list[dict]) -> list[Resp]:
        """Send one by one, waiting for each answer (a 'seq' wave)."""
        return [await self.post(e) for e in events]

    async def burst(self, events: list[dict], stagger_ms: float = 0.0) -> list[Resp]:
        """Send all at once (optionally staggered), like an out-of-order wave or a rush.

        Results are returned in the order of `events`.
        """
        results: list[Resp | None] = [None] * len(events)

        async def one(i: int, ev: dict) -> None:
            if stagger_ms:
                await anyio.sleep(i * stagger_ms / 1000)
            results[i] = await self.post(ev)

        async with task_group() as tg:
            for i, ev in enumerate(events):
                tg.start_soon(one, i, ev)
        return results  # type: ignore[return-value]


@contextlib.asynccontextmanager
async def task_group():
    """anyio task group that re-raises the first real failure instead of an exception group
    (a pytest.fail inside a task would otherwise break the anyio test runner)."""
    try:
        async with anyio.create_task_group() as tg:
            yield tg
    except BaseExceptionGroup as eg:
        e: BaseException = eg
        while isinstance(e, BaseExceptionGroup):
            e = e.exceptions[0]
        raise e from None


def _json(r: httpx.Response) -> Any:
    try:
        return r.json()
    except ValueError:
        return None
