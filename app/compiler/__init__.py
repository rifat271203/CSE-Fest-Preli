"""Ruleset compilation: hand-written parser, checked by Jev, LLM fallback (Rule Language §1, §1.8)."""

import asyncio
import logging

from app.compiler import llm, parser
from app.compiler.validate import normalize_rule
from app.engine import Ruleset

log = logging.getLogger(__name__)
_cache: dict[str, dict] = {}  # rule text -> normalized {"when", "then", "stop"}
_inflight: dict[str, asyncio.Future] = {}  # rule text -> compile in progress, shared by nights asking at once
_DOUBTS = {"UNDEFINED", "VALIDATION", "LOW_CONFIDENCE"}  # parser.LOG kinds that mean "this tree may be wrong"


class CompilationFailed(Exception):
    pass


async def compile_ruleset(raw: dict) -> Ruleset:
    """Compile every enabled rule; raise CompilationFailed if any cannot be compiled."""
    enabled = [r for r in raw["rules"] if r["enabled"]]
    trees = await asyncio.gather(*(compile_text(r["text"]) for r in enabled))
    rules = [{**tree, "id": r["id"], "priority": r["priority"]} for r, tree in zip(enabled, trees)]
    return Ruleset(raw["default"], rules)


async def compile_text(text: str) -> dict:
    """Cached; nights that ask for the same text at the same moment share one compile."""
    if text in _cache:
        return _cache[text]
    if text in _inflight:
        return await asyncio.shield(_inflight[text])
    fut = asyncio.get_running_loop().create_future()
    _inflight[text] = fut
    try:
        tree = await _compile(text)
    except BaseException as exc:
        fut.set_exception(exc)
        fut.exception()  # mark retrieved: no "exception was never retrieved" warning when nobody else waited
        raise
    else:
        fut.set_result(tree)
        return tree
    finally:
        del _inflight[text]


async def _compile(text: str) -> dict:
    """Parser first. A tree the parser doubts goes straight to the LLM; a confident one is checked by Jev."""
    parsed, doubtful = _try_parser(text)
    if parsed is not None and not doubtful and await llm.verify(text, parsed):
        _cache[text] = parsed
        return parsed
    try:
        tree = await llm.compile_rule(text)
    except Exception as exc:
        if parsed is None:
            log.warning("LLM could not compile %r: %s", text, exc)
            raise CompilationFailed(text) from exc
        # A 422 would drop the whole ruleset to its default: one doubtful rule costs less.
        log.warning("LLM failed on %r (%s); keeping the parser's best guess", text, exc)
        return parsed  # not cached: the LLM gets another try next time
    _cache[text] = tree
    return tree


def _try_parser(text: str) -> tuple[dict | None, bool]:
    """(tree or None, whether the parser logged a doubt about it)."""
    start = len(parser.LOG)
    try:
        # _compile_text, not parse(): parse() caches by text and a cache hit skips the checks that write LOG.
        tree = normalize_rule(parser._compile_text(text))
    except Exception as exc:  # the parser is strict: any doubt goes to the LLM
        log.info("parser declined %r: %s", text, exc)
        return None, False
    finally:
        doubts = {entry[0] for entry in parser.LOG[start:]}
        del parser.LOG[start:]  # nobody else reads it; keeps it from growing for 48 h
    if doubts & _DOUBTS:
        log.info("parser unsure about %r (%s): asking the LLM", text, sorted(doubts))
    return tree, bool(doubts & _DOUBTS)
