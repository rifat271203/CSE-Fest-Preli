import json
from types import SimpleNamespace

import pytest
from conftest import NIGHT0_ATO_03

from app import compiler
from app.compiler import llm

pytestmark = pytest.mark.anyio
ATO_03_TEXT = ("If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM "
               "was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep "
               "checking the rest.")


class FakeChat:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    async def send_async(self, **kwargs):
        self.calls.append(kwargs)
        message = SimpleNamespace(content=self.replies.pop(0))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


@pytest.fixture
def chat(monkeypatch):
    def install(*replies):
        fake = FakeChat(replies)
        monkeypatch.setattr(llm, "_client", SimpleNamespace(chat=fake))
        return fake

    return install


async def test_valid_answer_in_fences(chat) -> None:
    fake = chat("```json\n" + json.dumps(NIGHT0_ATO_03) + "\n```")
    assert await llm.compile_rule(ATO_03_TEXT) == NIGHT0_ATO_03
    call = fake.calls[0]
    assert call["model"] == llm.MODEL
    assert call["provider"]["sort"] == "latency"
    assert call["provider"]["max_price"] == {"completion": 0.8}
    assert call["messages"][1] == {"role": "user", "content": ATO_03_TEXT}


async def test_invalid_answer_is_retried_with_the_error(chat) -> None:
    bad = {**NIGHT0_ATO_03, "when": {"fact": "f.failed_logins_50m", "op": "gte", "value": 2}}
    fake = chat(json.dumps(bad), json.dumps(NIGHT0_ATO_03))
    assert await llm.compile_rule(ATO_03_TEXT) == NIGHT0_ATO_03
    assert "f.failed_logins_50m" in fake.calls[1]["messages"][-1]["content"]


async def test_two_bad_answers_fail_the_compile(chat) -> None:
    chat("not json", "still not json")
    with pytest.raises(compiler.CompilationFailed):
        await compiler.compile_text("text")


async def test_unknown_facts_and_number_types_are_normalized(chat) -> None:
    tree = {"when": {"all": [{"fact": "unknown.risk_score", "op": "gte", "value": 80.0},
                             {"fact": "event.memo", "op": "is_missing", "value": "x"}]},
            "then": {"decision": "HOLD", "reason": "NONE"}, "stop": False}
    chat(json.dumps(tree))
    out = await llm.compile_rule("t")
    assert out["when"]["all"][0]["value"] == 80 and type(out["when"]["all"][0]["value"]) is int
    assert out["when"]["all"][1]["value"] is None
    assert out["then"]["freeze"] is False


async def test_compiler_caches_by_text(chat, monkeypatch) -> None:
    monkeypatch.setattr(compiler, "_try_parser", lambda text: (None, False))
    fake = chat(json.dumps(NIGHT0_ATO_03))
    first = await compiler.compile_text(ATO_03_TEXT)
    assert await compiler.compile_text(ATO_03_TEXT) == first
    assert len(fake.calls) == 1


async def test_missing_configuration_fails(monkeypatch) -> None:
    monkeypatch.setattr(llm, "_client", None)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        await llm.compile_rule("text")


async def test_jev_rejection_goes_to_the_llm(monkeypatch) -> None:
    parser_tree = {**NIGHT0_ATO_03, "stop": True}
    monkeypatch.setattr(compiler, "_try_parser", lambda text: (parser_tree, False))

    async def jev_rejects(text: str, tree: dict) -> bool:
        return False

    async def llm_answer(text: str) -> dict:
        return NIGHT0_ATO_03

    async def llm_down(text: str) -> dict:
        raise TimeoutError

    monkeypatch.setattr(llm, "verify", jev_rejects)
    monkeypatch.setattr(llm, "compile_rule", llm_answer)
    assert await compiler.compile_text("rejected") == NIGHT0_ATO_03
    monkeypatch.setattr(llm, "compile_rule", llm_down)
    assert await compiler.compile_text("rejected, LLM down") == parser_tree  # a 422 would cost the whole ruleset
    assert "rejected, LLM down" not in compiler._cache


async def test_jev_failure_trusts_the_parser(monkeypatch) -> None:
    monkeypatch.undo()  # drop the autouse stub: exercise the real verify
    monkeypatch.setattr(llm, "_client", None)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert await llm.verify("any text", NIGHT0_ATO_03) is True


DORMANT = ("Decline it as a dormant reactivation, freeze the account, and don't check any further rules if "
           "both of these hold: the customer was last active 180 days or more before tonight, and the amount is at "
           "least 90 percent of the customer's average monthly outgoing amount.")


async def test_parser_doubt_skips_jev_and_asks_the_llm(monkeypatch, fake_llm) -> None:
    """The parser drops "180 days" from this rule and logs a doubt: its tree must not be used."""
    from conftest import KNOWN_TEXTS

    async def jev_must_not_run(text: str, tree: dict) -> bool:
        raise AssertionError("Jev checked a tree the parser already doubted")

    monkeypatch.setattr(llm, "verify", jev_must_not_run)
    KNOWN_TEXTS[DORMANT] = NIGHT0_ATO_03
    for _ in range(2):  # the second parse must log its doubt again, not hide behind the parser's cache
        compiler._cache.clear()
        assert await compiler.compile_text(DORMANT) == NIGHT0_ATO_03
    assert fake_llm == [DORMANT, DORMANT]


async def test_doubtful_tree_is_the_fallback_when_the_llm_fails(fake_llm) -> None:
    tree = await compiler.compile_text(DORMANT)  # fake LLM does not know it: fails
    assert tree["then"]["reason"] == "DORMANT_REACTIVATION"
    assert DORMANT not in compiler._cache


async def test_simultaneous_requests_share_one_compile(monkeypatch) -> None:
    import asyncio

    calls = []

    async def slow_llm(text: str) -> dict:
        calls.append(text)
        await asyncio.sleep(0.05)
        return NIGHT0_ATO_03

    monkeypatch.setattr(compiler, "_try_parser", lambda text: (None, False))
    monkeypatch.setattr(llm, "compile_rule", slow_llm)
    trees = await asyncio.gather(*(compiler.compile_text("same text") for _ in range(12)))
    assert trees == [NIGHT0_ATO_03] * 12 and calls == ["same text"]
    assert not compiler._inflight


async def test_simultaneous_failures_all_fail(monkeypatch) -> None:
    import asyncio

    async def llm_down(text: str) -> dict:
        await asyncio.sleep(0.01)
        raise TimeoutError

    monkeypatch.setattr(compiler, "_try_parser", lambda text: (None, False))
    monkeypatch.setattr(llm, "compile_rule", llm_down)
    results = await asyncio.gather(*(compiler.compile_text("bad") for _ in range(3)), return_exceptions=True)
    assert all(isinstance(r, compiler.CompilationFailed) for r in results)
    assert not compiler._inflight


async def test_window_the_text_never_states_is_retried(chat) -> None:
    text = ATO_03_TEXT.replace("45 minutes", "50 minutes")
    swapped = {**NIGHT0_ATO_03, "when": {"all": [{"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
                                                  NIGHT0_ATO_03["when"]["all"][1]]}}
    honest = {**NIGHT0_ATO_03, "when": {"all": [{"fact": "unknown.failed_logins_50m", "op": "gte", "value": 2},
                                                 NIGHT0_ATO_03["when"]["all"][1]]}}
    fake = chat(json.dumps(swapped), json.dumps(honest))
    assert await llm.compile_rule(text) == honest
    assert "no 45-minute window" in fake.calls[1]["messages"][-1]["content"]


async def test_window_swapped_twice_becomes_a_placeholder(chat) -> None:
    text = ATO_03_TEXT.replace("45 minutes", "50 minutes")
    swapped = {**NIGHT0_ATO_03, "when": {"all": [{"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
                                                  NIGHT0_ATO_03["when"]["all"][1]]}}
    invented = {**NIGHT0_ATO_03, "when": {"all": [{"fact": "f.failed_logins_50m", "op": "gte", "value": 2},
                                                   NIGHT0_ATO_03["when"]["all"][1]]}}
    chat(json.dumps(swapped), json.dumps(invented))
    tree = await llm.compile_rule(text)
    assert tree["when"]["all"][0]["fact"] == "unknown.failed_logins_50m"
    assert tree["when"]["all"][1] == NIGHT0_ATO_03["when"]["all"][1]
