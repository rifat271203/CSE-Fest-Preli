"""OpenRouter calls: Jev checks a parser tree; the LLM compiles one rule text into a validated rule tree."""

import asyncio
import json
import logging
import os
import re
import time
from typing import Any

from openrouter import OpenRouter

from app.compiler.validate import InvalidRule, is_known_fact, normalize_rule
from app.keywords import BUILTINS, EVENT_FIELDS, FEATURES

log = logging.getLogger(__name__)

MODEL = "anthropic/claude-haiku-5.5"  # team choice; gemini-3.5-flash-lite cannot turn thinking off
# Whole compile of one rule, retries included. Worst path is Jev (2 s) then this: 6.5 s inside the 8 s limit.
# 2 s was too tight: one Haiku call takes 1.7-2.3 s alone and more under load, so a slow call lost the LLM answer.
BUDGET_S = 4.5
CALL_TIMEOUT_S = 4.5  # one slow call may use it all; a retry still happens after a fast invalid answer
JEV_MODEL = "typesafe/jev-1.14"  # TypeSafe decisions model: probability that the parser's tree is right
JEV_TIMEOUT_S = 2.0
JEV_THRESHOLD = 0.5  # measured on 274 parser cases: rejects 17 correct trees, catches 249/274 corrupted ones
# OpenRouter routing: fastest provider first, never above $0.80 per 1M output tokens (USD), and only
# providers that honour every parameter we send (JSON output, reasoning off).
PROVIDER = {"sort": "latency", "max_price": {"completion": 0.8}, "require_parameters": True}

_client: OpenRouter | None = None


def _get_client() -> OpenRouter:
    global _client
    if _client is None:
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY is not set")
        _client = OpenRouter(api_key=key)
    return _client


def _keyword_table() -> str:
    lines = ["Event fields (read from the current event):"]
    lines += [f"- {k}: {v}" for k, v in EVENT_FIELDS.items()]
    lines.append("Built-in facts:")
    lines += [f"- {k}: {v}" for k, v in BUILTINS.items()]
    lines.append("Features (computed from tonight's history):")
    lines += [f"- {k}: {f.meaning}" for k, f in FEATURES.items()]
    return "\n".join(lines)


KEYWORD_TABLE = _keyword_table()

# How the desk speaks (Rule Language §1.7): shared by the compile prompt and Jev's check.
CONVENTIONS = """Operators and how the desk says them:
  gte: "X or more", "at least X"      lte: "X or less", "no more than X"
  gt: "more than X"                   lt: "less than X"
  eq: "is X", "equals X"              neq: "is not equal to X", "is something other than X"
  in: "is one of" [list]              not_in: "is none of" [list], also for a list of one element
  contains_any: "contains any of these, ignoring case:" [list of strings]
  is_missing: "is missing or null" (value null)
Grouping: "both ... and ...", "all of these:", "N things:" -> all; "either ... or ...", "any one of these:" -> any;
"it is not the case that ..." -> not, over the whole group it covers. An empty list or group is said as one
("one of an empty list of values, which is never true", "all of an empty list of conditions, which is always
true") and compiles to [] exactly.
Values: numbers are integers exactly as written. Quoted text is a string, kept exactly (case, spaces,
Bangla). true/false are booleans, null is null. "whether X is false" is X eq false, never a not over
X eq true: the two differ when X is missing. "the number 1" is the integer 1 and "the string "7000"" is
the string "7000", even when the fact holds another type: keep the stated type. Plain words for published
enum values map to the exact value: "sent by RTGS" -> event.rail eq "RTGS", "elderly customers" ->
event.customer.segment eq "ELDERLY", "aged 60 or more" -> event.customer.age_band eq "60+".
Every part of the condition is said once; nothing is added that is not said. Keep the nesting exactly as spoken.
Outcome: "approve it" / "hold it" / "decline it" is then.decision, said even when it equals the default.
"as an account takeover" / "as mule activity" / "as a social engineering scam" / "as card testing" /
"as a dormant reactivation" / "with no fraud reason" is then.reason. "freeze the account" makes then.freeze
true (DECLINE only); not said means false. "don't check any further rules" is stop true; "keep checking the
rest" is stop false. The outcome may be said first or last, in one sentence or two.
Facts: each leaf uses exactly one keyword from the table, the one whose meaning fits every detail (what is
counted, which event types, same account / customer / card / device / payee, the window in minutes, whether
the current event counts). "Outgoing payments" means transfers, MFS cash-outs, card payments and bill
payments. "A transfer to a payee they have never paid before" is counterparty.is_new eq true. A text may
name, on purpose, something the table does not define (a risk score, a count over a window the table lacks):
that leaf uses a placeholder fact "unknown.<name>" or "x.undefined", which is correct, and never a nearby
keyword or window."""

JEV_QUESTION = {"correct": {
    "type": "noul",
    "instructions": "Is `compiled` an exact compilation of `rule_text` into the JSON rule language? Check every leaf "
                    "(fact keyword, operator, value), the all/any/not grouping, then.decision, then.reason, "
                    "then.freeze and stop, using the desk's `conventions` and the `keyword_table`. Judge meaning, "
                    "not wording: the order of children inside all/any does not matter, and a placeholder fact "
                    "(unknown.* or x.undefined) is right for anything the table does not define.",
    "criteria": {"true": "Every part matches the text exactly under the conventions.",
                 "false": "Any fact, operator, value, grouping, decision, reason, freeze or stop differs from the text."},
}}


async def verify(text: str, tree: dict) -> bool:
    """Jev's verdict on the parser's tree. If Jev fails, times out or refuses, the parser is trusted."""
    try:
        result = await asyncio.wait_for(
            _get_client().alpha.decisions.create_async(
                model=JEV_MODEL,
                questions=JEV_QUESTION,
                state={"rule_text": text, "compiled": tree, "conventions": CONVENTIONS, "keyword_table": KEYWORD_TABLE},
                timeout_ms=int(JEV_TIMEOUT_S * 1000),
            ),
            JEV_TIMEOUT_S,
        )
        p_correct = getattr(result.answers.get("correct"), "noul", None)
    except Exception as exc:
        log.warning("Jev could not check %r, trusting the parser: %r", text, exc)
        return True
    if p_correct is None:
        return True
    return p_correct >= JEV_THRESHOLD


EXAMPLE_TEXT = (
    "Decline it as an account takeover and freeze the account when three things come together: the customer's "
    "latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer has never paid before, "
    "and either the amount is at least 50000 Taka or this account already made at least 1 outgoing payment (a "
    "transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before this one. Once that matches, "
    "don't check any further rules."
)
EXAMPLE_TREE = {
    "when": {"all": [
        {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
        {"fact": "counterparty.is_new", "op": "eq", "value": True},
        {"any": [{"fact": "event.amount", "op": "gte", "value": 50000},
                 {"fact": "f.out_count_10m", "op": "gte", "value": 1}]},
    ]},
    "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True},
    "stop": True,
}

SYSTEM_PROMPT = f"""You compile one bank fraud rule, spoken in English, into an exact JSON rule. Output only JSON.

Output shape:
{{"when": CONDITION, "then": {{"decision": D, "reason": R, "freeze": BOOL}}, "stop": BOOL}}
CONDITION is one of:
  {{"fact": KEYWORD, "op": OP, "value": VALUE}}
  {{"all": [CONDITION, ...]}}   every child true ("both ... and ...", "all of these:", "N things:")
  {{"any": [CONDITION, ...]}}   at least one child true ("either ... or ...", "any one of these:")
  {{"not": CONDITION}}          "it is not the case that ..."
D: APPROVE ("approve it"), HOLD ("hold it"), DECLINE ("decline it").
R: ACCOUNT_TAKEOVER ("as an account takeover"), MULE_ACTIVITY ("as mule activity"),
   SOCIAL_ENGINEERING_SCAM ("as a social engineering scam"), CARD_TESTING ("as card testing"),
   DORMANT_REACTIVATION ("as a dormant reactivation"), NONE ("with no fraud reason").
freeze: true only when the text says "freeze the account" (DECLINE rules only), else false.
stop: true for "don't check any further rules", false for "keep checking the rest".

{CONVENTIONS}
In your output, use "unknown.<short_snake_name>" for a fact the table does not define.

{KEYWORD_TABLE}

Example text: {EXAMPLE_TEXT}
Example output: {json.dumps(EXAMPLE_TREE)}"""


async def compile_rule(text: str) -> dict:
    """Ask the model, validate, retry once with the error if time remains."""
    client = _get_client()
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": text},
    ]
    deadline = time.monotonic() + BUDGET_S
    last_error: Exception | None = None
    last_answer: Any = None  # latest reply that parsed as JSON
    for _ in range(2):
        remaining = deadline - time.monotonic()
        if remaining < 1.0:
            break
        timeout = min(CALL_TIMEOUT_S, remaining)
        content = ""
        try:
            result = await asyncio.wait_for(
                client.chat.send_async(
                    model=MODEL,
                    messages=messages,
                    # No temperature: Haiku 5.5 endpoints refuse it. No JSON schema: they refuse the recursive
                    # condition schema, so plain JSON mode and normalize_rule do the checking.
                    max_completion_tokens=16384,
                    reasoning={"effort": "none"},  # thinking off
                    provider=PROVIDER,
                    response_format={"type": "json_object"},
                    timeout_ms=int(timeout * 1000),
                ),
                timeout,
            )
            content = _content(result)
            last_answer = _extract_json(content)
            return _check_windows(text, normalize_rule(last_answer))
        except (InvalidRule, ValueError) as exc:
            last_error = exc
            messages += [
                {"role": "assistant", "content": content},
                {"role": "user", "content": f"That output is invalid: {exc}. Reply with the corrected JSON only."},
            ]
        except Exception as exc:  # network, timeout, provider error
            last_error = exc
    if last_answer is not None:
        # Still a made-up keyword or a swapped window: that leaf becomes unknown.<name>, as the prompt asks.
        try:
            return _check_windows(text, normalize_rule(_placeholder_facts(text, last_answer)))
        except (InvalidRule, ValueError, TypeError, AttributeError) as exc:
            last_error = exc
    raise RuntimeError(f"LLM compile failed: {last_error}")


def _leaves(cond: dict):
    for key in ("all", "any"):
        if key in cond:
            for child in cond[key]:
                yield from _leaves(child)
            return
    if "not" in cond:
        yield from _leaves(cond["not"])
    else:
        yield cond


def _window_said(text: str, minutes: int) -> bool:
    said = text.lower()
    phrases = [f"{minutes} minute"]
    if minutes % 60 == 0:
        phrases.append(f"{minutes // 60} hour")
    if minutes == 60:
        phrases += ["an hour", "one hour"]
    return any(p in said for p in phrases)


def _check_windows(text: str, tree: dict) -> dict:
    """Reject a feature whose window the text never states: the model likes to swap 50 minutes for 60.

    The retry gets the error; if it errs again, _placeholder_facts turns that leaf into unknown.<name>.
    """
    for leaf in _leaves(tree["when"]):
        feature = FEATURES.get(leaf["fact"])
        if feature is not None and feature.window is not None and not _window_said(text, feature.window):
            raise InvalidRule(f"{leaf['fact']} counts over {feature.window} minutes, but the text names no "
                              f"{feature.window}-minute window. Use the keyword whose window matches the text "
                              "exactly, or unknown.<short_snake_name> if the table has none")
    return tree


def _placeholder_facts(text: str, tree: dict) -> dict:
    """The raw answer with every made-up keyword or unstated window replaced by unknown.<name>."""

    def fix(cond: Any) -> Any:
        if not isinstance(cond, dict):
            return cond
        for key in ("all", "any"):
            if isinstance(cond.get(key), list):
                return {**cond, key: [fix(c) for c in cond[key]]}
        if "not" in cond:
            return {**cond, "not": fix(cond["not"])}
        fact = cond.get("fact")
        if not isinstance(fact, str) or fact.startswith("unknown.") or fact == "x.undefined":
            return cond
        feature = FEATURES.get(fact)
        unstated = feature is not None and feature.window is not None and not _window_said(text, feature.window)
        if is_known_fact(fact) and not unstated:
            return cond
        return {**cond, "fact": "unknown." + fact.rsplit(".", 1)[-1]}

    return {**tree, "when": fix(tree.get("when"))}


def _content(result: Any) -> str:
    content = result.choices[0].message.content
    if isinstance(content, list):  # content parts
        content = "".join(getattr(p, "text", None) or (p.get("text", "") if isinstance(p, dict) else "") for p in content)
    if not isinstance(content, str) or not content.strip():
        raise ValueError("empty model output")
    return content


def _extract_json(content: str) -> Any:
    try:
        return json.loads(content)
    except ValueError:
        match = re.search(r"\{.*\}", content, re.S)  # models like to wrap JSON in prose or fences
        if match is None:
            raise ValueError("no JSON object in model output") from None
        return json.loads(match.group(0))
