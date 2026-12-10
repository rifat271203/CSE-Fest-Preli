"""The fake rule compiler used instead of the LLM."""

from __future__ import annotations

import asyncio
import copy
import json
import time

from support import catalog


def fake_compile(text: str) -> dict:
    """"@json:{...}" -> that rule; "@fail..." -> error; "@sleep:S:<text>" -> sleep S s, then <text>;
    any catalog text -> its compiled rule; anything else -> error (-> 422)."""
    if text.startswith("@sleep:"):
        secs, _, rest = text[len("@sleep:"):].partition(":")
        time.sleep(float(secs))
        return fake_compile(rest)
    if text.startswith("@json:"):
        return json.loads(text[len("@json:"):])
    if text.startswith("@fail"):
        raise RuntimeError(f"fake compiler cannot compile {text!r}")
    hit = catalog.lookup(text)
    if hit is None:
        raise RuntimeError(f"fake compiler: unknown rule text {text[:80]!r}")
    return copy.deepcopy(hit)


class FakeCompiler:
    def __init__(self):
        self.calls: list[str] = []
        self.state = "unpatched"

    def compile(self, text: str) -> dict:
        self.calls.append(text)
        return fake_compile(text)

    async def compile_async(self, text: str) -> dict:
        self.calls.append(text)
        if text.startswith("@sleep:"):
            secs, _, rest = text[len("@sleep:"):].partition(":")
            await asyncio.sleep(float(secs))
            return fake_compile(rest)
        return fake_compile(text)
