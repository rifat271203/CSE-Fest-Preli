"""The real English -> rule compiler (costs OpenRouter credit: run with --llm).

For every catalog text the compiled rule must be equivalent to the expected one:
* then.decision, then.reason, then.freeze and stop exactly equal;
* the same set of echoed facts (built-ins and features: they are graded in `facts`);
* the conditions agree on thousands of random fact assignments (integers near every threshold,
  strings from the rule, booleans, null and missing, wrong types).
Each text must compile within 6 s (the request limit is 8 s, and compiling counts).
"""

from __future__ import annotations

import importlib
import inspect
import os
import random
import time

import anyio
import pytest

from support import catalog
from support.client import task_group
from support.oracle import MISSING, eval_cond, is_echoed_fact, leaf_facts

pytestmark = pytest.mark.llm
SAMPLES = 3000


def leaves(cond: dict):
    for key in ("all", "any"):
        if key in cond:
            for c in cond[key]:
                yield from leaves(c)
            return
    if "not" in cond:
        yield from leaves(cond["not"])
    else:
        yield cond


def value_pool(conds: list[dict]) -> dict[str, list]:
    pool: dict[str, list] = {}
    for cond in conds:
        for lf in leaves(cond):
            vals = pool.setdefault(lf["fact"], [MISSING, None, True, False, 0, 1, -1, "", "x"])
            v = lf.get("value")
            for x in v if isinstance(v, list) else [v]:
                vals.append(x)
                if isinstance(x, int) and not isinstance(x, bool):
                    vals += [x - 1, x + 1, x * 2]
                if isinstance(x, str):
                    vals += [x.upper(), f"pre {x.lower()} post"]
    return pool


def _placeholders(cond: dict) -> dict:
    """Rename every fact outside the keyword table to one placeholder."""
    for key in ("all", "any"):
        if key in cond:
            return {key: [_placeholders(c) for c in cond[key]]}
    if "not" in cond:
        return {"not": _placeholders(cond["not"])}
    known = is_echoed_fact(cond["fact"]) or cond["fact"].startswith(("event.", "counterparty.", "txn."))
    return cond if known else {**cond, "fact": "x.undefined"}


def equivalent(a: dict, b: dict, rng: random.Random) -> tuple[bool, dict | None]:
    pool = value_pool([a, b])
    for _ in range(SAMPLES):
        env = {f: rng.choice(vs) for f, vs in pool.items()}

        def fact(name):
            return env.get(name, MISSING)

        if eval_cond(a, fact) != eval_cond(b, fact):
            return False, env
    return True, None


def hook():
    """The app's whole text -> rule path (the team's: hand-written parser first, then the LLM)."""
    modname, attr = os.environ.get("NW_LLM_ENTRY", "app.compiler:compile_text").split(":")
    try:
        return getattr(importlib.import_module(modname), attr)
    except (ImportError, AttributeError) as e:
        pytest.fail(f"no compiler to test: {modname}.{attr} ({e})")


async def compile_text(fn, text: str) -> dict:
    if inspect.iscoroutinefunction(fn):
        return await fn(text)
    return await anyio.to_thread.run_sync(fn, text)


@pytest.mark.parametrize("name,text,expected,trap", catalog.ENTRIES, ids=[e[0] for e in catalog.ENTRIES])
async def test_compiles_to_an_equivalent_rule(name, text, expected, trap):
    fn = hook()
    t0 = time.perf_counter()
    got = await compile_text(fn, text)
    took = time.perf_counter() - t0
    assert isinstance(got, dict) and {"when", "then", "stop"} <= got.keys(), f"bad shape: {got}"
    then, want = got["then"], expected["then"]
    for k in ("decision", "reason"):
        assert then.get(k) == want[k], f"then.{k}: expected {want[k]}, got {then.get(k)}"
    assert bool(then.get("freeze", False)) == want["freeze"], f"freeze: expected {want['freeze']}, got {then}"
    assert got["stop"] is expected["stop"], f"stop: expected {expected['stop']}, got {got['stop']}"
    # A fact the table does not define reads as missing whatever it is called (x.undefined, unknown.*, ...).
    got = {**got, "when": _placeholders(got["when"])}
    expected = {**expected, "when": _placeholders(expected["when"])}
    want_facts = {f for f in leaf_facts(expected["when"]) if is_echoed_fact(f)}
    got_facts = {f for f in leaf_facts(got["when"]) if is_echoed_fact(f)}
    assert got_facts == want_facts, f"echoed facts differ: expected {sorted(want_facts)}, got {sorted(got_facts)}"
    ok, env = equivalent(got["when"], expected["when"], random.Random(name))
    assert ok, f"conditions disagree when facts are {env}\n got: {got['when']}\n want: {expected['when']}"
    assert took < 6.0, f"compiling took {took:.1f}s"


async def test_night0_ruleset_compiles_in_parallel_within_budget():
    fn = hook()
    texts = [catalog.NIGHT0_R1_ATO02, catalog.NIGHT0_R2_ATO02, catalog.NIGHT0_R2_ATO03]
    t0 = time.perf_counter()
    async with task_group() as tg:
        for t in texts:
            tg.start_soon(compile_text, fn, t)
    assert time.perf_counter() - t0 < 6.0


async def test_same_text_compiles_the_same_way_every_time():
    fn = hook()
    first = await compile_text(fn, catalog.NIGHT0_R2_ATO03)
    for _ in range(2):
        again = await compile_text(fn, catalog.NIGHT0_R2_ATO03)
        ok, env = equivalent(first["when"], again["when"], random.Random(1))
        assert ok and first["then"] == again["then"] and first["stop"] == again["stop"], (first, again, env)
