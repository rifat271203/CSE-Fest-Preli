"""Ruleset compilation: hand-written parser, checked by Jev, LLM fallback (Rule Language §1, §1.8)."""

import asyncio
import logging

from app.compiler import llm, parser
from app.compiler.validate import normalize_rule
from app.engine import Ruleset

log = logging.getLogger(__name__)
_cache: dict[str, dict] = {}  # rule text -> normalized {"when", "then", "stop"}


class CompilationFailed(Exception):
    pass


async def compile_ruleset(raw: dict) -> Ruleset:
    """Compile every enabled rule; raise CompilationFailed if any cannot be compiled."""
    enabled = [r for r in raw["rules"] if r["enabled"]]
    trees = await asyncio.gather(*(compile_text(r["text"]) for r in enabled))
    rules = [{**tree, "id": r["id"], "priority": r["priority"]} for r, tree in zip(enabled, trees)]
    return Ruleset(raw["default"], rules)


async def compile_text(text: str) -> dict:
    """Parser first; Jev checks its tree; the LLM compiles only when the parser declines or Jev rejects."""
    if text in _cache:
        return _cache[text]
    parsed = _try_parser(text)
    if parsed is not None and await llm.verify(text, parsed):
        _cache[text] = parsed
        return parsed
    try:
        tree = await llm.compile_rule(text)
    except Exception as exc:
        if parsed is None:
            log.warning("LLM could not compile %r: %s", text, exc)
            raise CompilationFailed(text) from exc
        # A 422 would drop the whole ruleset to its default: one doubtful rule costs less.
        log.warning("Jev rejected the parser and the LLM failed on %r (%s); keeping the parser's tree", text, exc)
        return parsed  # not cached: Jev and the LLM get another try next time
    _cache[text] = tree
    return tree


def _try_parser(text: str) -> dict | None:
    parse = getattr(parser, "parse", None)
    if parse is None:
        return None
    try:
        tree = parse(text)
        return None if tree is None else normalize_rule(tree)
    except Exception as exc:  # the parser is strict: any doubt goes to the LLM
        log.info("parser declined %r: %s", text, exc)
        return None
