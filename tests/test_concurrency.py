import asyncio
import random

import pytest
from factory import event, start, transfer

from app.compiler import llm

pytestmark = pytest.mark.anyio


async def post(client, body, delay=0.0):
    await asyncio.sleep(delay)
    response = await client.post("decide", json=body)
    return body["seq"], response.status_code, response.json()


async def test_rush_on_one_account_never_overspends(client) -> None:
    await post(client, start(balance=1000))
    burst = [transfer(seq, seq, 100) for seq in range(2, 32)]  # 30 requests
    random.Random(7).shuffle(burst)
    results = sorted(await asyncio.gather(*(post(client, ev, k * 0.002) for k, ev in enumerate(burst))))
    decisions = [(seq, body["decision"], body["balance_after"]) for seq, _, body in results]
    # Same answers as one-by-one in seq order: the first 10 fit the balance, the rest don't.
    assert decisions == [(s, "APPROVE", 1000 - 100 * (s - 1)) for s in range(2, 12)] + [
        (s, "DECLINE", 0) for s in range(12, 32)]


async def test_parallel_nights_are_isolated(client) -> None:
    async def night(session: str, amount: int):
        await post(client, start(session=session, balance=500))
        sends = [transfer(seq, seq, amount, session=session) for seq in range(2, 6)]
        return [body["balance_after"] for _, _, body in await asyncio.gather(*(post(client, e) for e in sends))]

    results = await asyncio.gather(*(night(f"S-{n}", n * 10) for n in range(1, 6)))
    for n, balances in enumerate(results, start=1):
        assert balances == [500 - n * 10 * k for k in range(1, 5)]


async def test_events_wait_for_a_slow_rules_update(client, monkeypatch) -> None:
    async def slow_compile(text: str) -> dict:
        await asyncio.sleep(0.3)
        return {"when": {"all": []}, "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False},
                "stop": False}

    monkeypatch.setattr(llm, "compile_rule", slow_compile)
    await post(client, start())
    update = event(2, "RULES_UPDATE", 1, rules={
        "version": "R", "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [{"id": "R-1", "priority": 1, "enabled": True, "text": "hold all"}]})
    (_, s_tr, tr), (_, s_up, up) = await asyncio.gather(post(client, transfer(3, 2, 10)), post(client, update, 0.01))
    assert (s_up, up["decision"]) == (200, "ACK")
    assert (s_tr, tr["decision"], tr["matched_rules"]) == (200, "HOLD", ["R-1"])
