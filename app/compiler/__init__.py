"""Ruleset compilation: hand-written parser first, LLM fallback (Rule Language §1, §1.8)."""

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
    if text in _cache:
        return _cache[text]
    tree = _try_parser(text)
    if tree is None:
        try:
            tree = await llm.compile_rule(text)
        except Exception as exc:
            log.warning("LLM could not compile %r: %s", text, exc)
            raise CompilationFailed(text) from exc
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
