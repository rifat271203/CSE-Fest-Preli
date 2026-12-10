import asyncio

import pytest
from conftest import KNOWN_TEXTS
from factory import event, start, transfer, ts

pytestmark = pytest.mark.anyio


async def post(client, body, delay=0.0):
    await asyncio.sleep(delay)
    response = await client.post("decide", json=body)
    return response.status_code, response.json()


def rules_update(seq, minute, text):
    return event(seq, "RULES_UPDATE", minute, rules={
        "version": "R-9", "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [{"id": "R-X", "priority": 1, "enabled": True, "text": text}],
    })


HOLD_ALL = {"when": {"all": []}, "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False}, "stop": False}


async def test_out_of_order_wave_is_processed_in_seq_order(client) -> None:
    await post(client, start(balance=100))
    later, earlier = await asyncio.gather(
        post(client, transfer(3, 2, 80)), post(client, transfer(2, 1, 50), delay=0.05)
    )
    assert earlier[1]["decision"] == "APPROVE" and earlier[1]["balance_after"] == 50
    assert later[1]["reason_codes"] == ["INSUFFICIENT_FUNDS"]


async def test_duplicate_replays_first_answer_even_after_rules_change(client, fake_llm) -> None:
    KNOWN_TEXTS["hold everything"] = HOLD_ALL
    await post(client, start())
    first = await post(client, transfer(2, 1, 10))
    assert (await post(client, rules_update(3, 2, "hold everything")))[0] == 200
    assert (await post(client, transfer(4, 3, 10)))[1]["decision"] == "HOLD"
    again = transfer(2, 1, 10)
    again["received_at"] = ts(1.5)  # same event, later network arrival
    assert await post(client, again) == first


async def test_payload_mismatch(client) -> None:
    await post(client, start())
    await post(client, transfer(2, 1, 10))
    assert await post(client, transfer(2, 1, 11)) == (409, {"error": "PAYLOAD_MISMATCH"})
    assert await post(client, {**start(), "config": {**start()["config"], "gap_timeout_ms": 1}}) == (
        409, {"error": "PAYLOAD_MISMATCH"})


async def test_gap_is_given_up_and_late_copy_is_stale(client) -> None:
    await post(client, start(gap_ms=200))
    status, body = await post(client, transfer(3, 2, 10))  # seq 2 never arrives
    assert status == 200 and body["balance_after"] == 99990
    assert await post(client, transfer(2, 1, 10)) == (409, {"error": "STALE_SEQ"})


async def test_several_gaps_in_one_burst_expire_together(client) -> None:
    await post(client, start(gap_ms=300))
    loop = asyncio.get_running_loop()
    began = loop.time()
    # seqs 2, 4 and 6 never arrive; one gap timeout must release all of 3, 5 and 7, not one timeout per gap
    results = await asyncio.gather(*(post(client, transfer(seq, seq, 10)) for seq in (3, 5, 7)))
    assert [status for status, _ in results] == [200, 200, 200]
    assert loop.time() - began < 0.6


async def test_waiting_event_released_when_gap_fills(client) -> None:
    await post(client, start(gap_ms=5000))
    results = await asyncio.gather(post(client, transfer(3, 2, 10)), post(client, event(2, "SIM_SWAP", 1), 0.05))
    assert [r[0] for r in results] == [200, 200]


async def test_failed_compile_is_422_keeps_previous_rules_and_replays(client, fake_llm) -> None:
    KNOWN_TEXTS["hold everything"] = HOLD_ALL
    await post(client, start())
    assert (await post(client, rules_update(2, 1, "hold everything")))[0] == 200
    bad = rules_update(3, 2, "gibberish nobody can compile")
    assert await post(client, bad) == (422, {"error": "COMPILATION_FAILED"})
    assert await post(client, bad) == (422, {"error": "COMPILATION_FAILED"})
    assert (await post(client, transfer(4, 3, 10)))[1]["decision"] == "HOLD"


async def test_failed_session_start_uses_default(client, fake_llm) -> None:
    ruleset = {"version": "R", "default": {"decision": "HOLD", "reason": "NONE"},
               "rules": [{"id": "R1", "priority": 1, "enabled": True, "text": "unknowable"}]}
    assert await post(client, start(rules=ruleset)) == (422, {"error": "COMPILATION_FAILED"})
    body = (await post(client, transfer(2, 1, 10)))[1]
    assert (body["decision"], body["reason_codes"], body["matched_rules"]) == ("HOLD", ["NONE"], [])


async def test_disabled_rules_are_not_compiled(client, fake_llm) -> None:
    ruleset = {"version": "R", "default": {"decision": "APPROVE", "reason": "NONE"},
               "rules": [{"id": "R1", "priority": 1, "enabled": False, "text": "unknowable"}]}
    assert (await post(client, start(rules=ruleset)))[0] == 200
    assert fake_llm == []


async def test_journal_restores_nights_after_a_restart(client, fake_llm, monkeypatch, tmp_path) -> None:
    from app import sequencer

    monkeypatch.setenv("JOURNAL_DIR", str(tmp_path))
    monkeypatch.setattr(sequencer, "_journal_file", None)
    sequencer.open_journal()
    KNOWN_TEXTS["hold everything"] = HOLD_ALL
    await post(client, start(balance=100, gap_ms=100))
    first = await post(client, transfer(2, 1, 30))
    await post(client, rules_update(3, 2, "hold everything"))
    bad = await post(client, rules_update(4, 3, "gibberish nobody can compile"))
    held = await post(client, transfer(6, 4, 20))  # seq 5 never arrives: given up
    sequencer._journal_file.close()

    sequencer.sessions.clear()  # the restart
    monkeypatch.setattr(sequencer, "_journal_file", None)
    KNOWN_TEXTS.clear()  # no recompiling at boot: the journal carries the compiled rules
    sequencer.open_journal()
    assert await post(client, transfer(2, 1, 30)) == first
    assert await post(client, rules_update(4, 3, "gibberish nobody can compile")) == bad
    assert await post(client, transfer(6, 4, 20)) == held
    assert await post(client, transfer(5, 4, 1)) == (409, {"error": "STALE_SEQ"})
    after = await post(client, transfer(7, 5, 10))
    assert (after[1]["decision"], after[1]["balance_after"]) == ("HOLD", 40)  # rules and balance survived
    sequencer._journal_file.close()
    monkeypatch.setattr(sequencer, "_journal_file", None)
