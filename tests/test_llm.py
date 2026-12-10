import json
from types import SimpleNamespace

import pytest
from conftest import NIGHT0_ATO_03

from app import compiler
from app.compiler import llm

pytestmark = pytest.mark.anyio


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
        monkeypatch.setenv("OPENROUTER_MODEL", "test/model")
        return fake

    return install


async def test_valid_answer_in_fences(chat) -> None:
    fake = chat("```json\n" + json.dumps(NIGHT0_ATO_03) + "\n```")
    assert await llm.compile_rule("some text") == NIGHT0_ATO_03
    call = fake.calls[0]
    assert call["model"] == "test/model" and call["temperature"] == 0
    assert call["provider"]["sort"] == "latency"
    assert call["provider"]["max_price"] == {"completion": 0.8}
    assert call["messages"][1] == {"role": "user", "content": "some text"}


async def test_invalid_answer_is_retried_with_the_error(chat) -> None:
    bad = {**NIGHT0_ATO_03, "when": {"fact": "f.failed_logins_50m", "op": "gte", "value": 2}}
    fake = chat(json.dumps(bad), json.dumps(NIGHT0_ATO_03))
    assert await llm.compile_rule("text") == NIGHT0_ATO_03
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


async def test_compiler_caches_by_text(chat) -> None:
    fake = chat(json.dumps(NIGHT0_ATO_03))
    first = await compiler.compile_text("same words")
    assert await compiler.compile_text("same words") == first
    assert len(fake.calls) == 1


async def test_missing_configuration_fails(monkeypatch) -> None:
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    with pytest.raises(RuntimeError):
        await llm.compile_rule("text")
