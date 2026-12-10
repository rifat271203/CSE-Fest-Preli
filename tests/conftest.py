import httpx
import pytest

from app import compiler, sequencer
from app.compiler import llm
from app.main import app

SIM = {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}
NIGHT0_ATO_02 = {
    "when": {"all": [
        SIM,
        {"fact": "counterparty.is_new", "op": "eq", "value": True},
        {"any": [
            {"fact": "event.amount", "op": "gte", "value": 50000},
            {"fact": "f.out_count_10m", "op": "gte", "value": 1},
        ]},
    ]},
    "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True},
    "stop": True,
}
NIGHT0_ATO_03 = {
    "when": {"all": [{"fact": "f.failed_logins_45m", "op": "gte", "value": 2}, SIM]},
    "then": {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False},
    "stop": False,
}
# Rule Language §1.7: what the Night 0 texts compile to.
KNOWN_TEXTS: dict[str, dict] = {}


@pytest.fixture(autouse=True)
def fresh_state(request, monkeypatch):
    async def jev_approves(text: str, tree: dict) -> bool:
        return True

    if "llm" not in request.keywords:  # tests marked llm (run with --llm) check the real Jev too
        monkeypatch.setattr(llm, "verify", jev_approves)  # no network in tests; test_llm covers a rejection
    sequencer.sessions.clear()
    compiler._cache.clear()
    KNOWN_TEXTS.clear()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def fake_llm(monkeypatch):
    """LLM stand-in: answers from KNOWN_TEXTS (or a `contains` match), fails otherwise."""
    calls: list[str] = []

    async def compile_rule(text: str) -> dict:
        calls.append(text)
        for key, tree in KNOWN_TEXTS.items():
            if key == text or key in text:
                return tree
        raise RuntimeError("fake LLM does not know this text")

    monkeypatch.setattr(llm, "compile_rule", compile_rule)
    return calls


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test/") as c:
        yield c
