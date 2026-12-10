"""Idempotency (9 marks): a duplicate (same seq, same payload) gets exactly the first answer,
even after the rules, balances or freezes have changed, and never moves money twice (§6, §8.4)."""

from __future__ import annotations

import copy

import pytest

from support.asserts import check, check_ack, check_error, freeze, strict_eq
from support.factory import ALWAYS, Night, leaf, mutate, rule


def same_response(a, b) -> None:
    assert a.status == b.status and strict_eq(
        {k: v for k, v in (a.body or {}).items() if k != "explanation"},
        {k: v for k, v in (b.body or {}).items() if k != "explanation"},
    ), f"duplicate answered differently:\n first: {a}\n again: {b}"


async def test_duplicate_non_money_event(api):
    n = Night()
    check_ack(await api.post(n.start()))
    ev = n.login("C-113", "23:00")
    a, b = await api.post(ev), await api.post(copy.deepcopy(ev))
    check_ack(a)
    same_response(a, b)


async def test_duplicate_hold_does_not_reserve_twice(api):
    n = Night({"C-113": 10000}, rules=[rule("R-H", leaf("event.amount", "gte", 4000), "HOLD", "MULE_ACTIVITY")])
    check_ack(await api.post(n.start()))
    ev = n.transfer("C-113", "23:00", 4000)
    first = await api.post(ev)
    check(first, "HOLD", ["MULE_ACTIVITY"], ["R-H"], [], balance=6000)
    same_response(first, await api.post(copy.deepcopy(ev)))
    check(await api.post(n.transfer("C-113", "23:01", 3000)), "APPROVE", ["NONE"], [], [], balance=3000)


async def test_duplicate_after_rules_update_repeats_old_answer(api):
    n = Night({"C-113": 10000})
    check_ack(await api.post(n.start()))
    ev = n.transfer("C-113", "23:00", 1000)
    first = await api.post(ev)
    check(first, "APPROVE", ["NONE"], [], [], balance=9000)
    check_ack(await api.post(n.rules_update("23:01", [rule("R-D", ALWAYS, "DECLINE", "ACCOUNT_TAKEOVER", freeze=True)])))
    same_response(first, await api.post(copy.deepcopy(ev)))


async def test_duplicate_after_freeze_repeats_old_answer(api):
    n = Night({"C-113": 10000}, rules=[rule("R-F", leaf("event.amount", "eq", 777), "DECLINE", "ACCOUNT_TAKEOVER",
                                            freeze=True, stop=True)])
    check_ack(await api.post(n.start()))
    ok = n.transfer("C-113", "23:00", 1000)
    first = await api.post(ok)
    check(first, "APPROVE", ["NONE"], [], [], balance=9000)
    check(await api.post(n.transfer("C-113", "23:01", 777)), "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-F"],
          freeze("A-113"), balance=9000)
    same_response(first, await api.post(copy.deepcopy(ok)))  # not ACCOUNT_FROZEN


async def test_duplicate_of_declined_event_after_balance_changed(api):
    n = Night({"C-113": 100})
    check_ack(await api.post(n.start()))
    ev = n.transfer("C-113", "23:00", 500)
    first = await api.post(ev)
    check(first, "DECLINE", ["INSUFFICIENT_FUNDS"], [], [], balance=100)
    check(await api.post(n.salary("C-113", "23:01", 10000)), "APPROVE", ["NONE"], [], [], balance=10100)
    same_response(first, await api.post(copy.deepcopy(ev)))


async def test_duplicate_session_start_mid_night_does_not_reset(api):
    n = Night({"C-113": 10000})
    start = n.start()
    check_ack(await api.post(start))
    check(await api.post(n.transfer("C-113", "23:00", 4000)), "APPROVE", balance=6000)
    check_ack(await api.post(copy.deepcopy(start)))
    check(await api.post(n.transfer("C-113", "23:01", 6000)), "APPROVE", balance=0)
    check(await api.post(n.transfer("C-113", "23:02", 1)), "DECLINE", ["INSUFFICIENT_FUNDS"], balance=0)


async def test_duplicates_after_session_end_still_answered(api):
    n = Night({"C-113": 10000})
    check_ack(await api.post(n.start()))
    t = n.transfer("C-113", "23:00", 4000)
    first = await api.post(t)
    end = n.end("23:30")
    check_ack(await api.post(end))
    same_response(first, await api.post(copy.deepcopy(t)))
    check_ack(await api.post(copy.deepcopy(end)))


async def test_concurrent_duplicate_storm_moves_money_once(api):
    n = Night({"C-113": 10000})
    check_ack(await api.post(n.start()))
    ev = n.cashout("C-113", "23:00", 3000)
    rs = await api.burst([copy.deepcopy(ev) for _ in range(20)])
    for r in rs:
        check(r, "APPROVE", ["NONE"], [], [], balance=7000)
    check(await api.post(n.cashout("C-113", "23:01", 7000)), "APPROVE", balance=0)


async def test_duplicates_counted_once_in_features(api):
    n = Night({"C-113": 10000}, rules=[rule("R-P", leaf("f.out_count_10m", "gte", 0), "APPROVE", "NONE")])
    check_ack(await api.post(n.start()))
    ev = n.bill("C-113", "23:00", 100)
    await api.post(ev)
    await api.post(copy.deepcopy(ev))
    check(await api.post(n.bill("C-113", "23:01", 100)), "APPROVE", facts={"f.out_count_10m": 1}, balance=9800)


@pytest.mark.parametrize("path,value", [("amount", 1001), ("memo", "different"), ("counterparty.first_seen", "2026-01-01"),
                                        ("ts", "2026-12-10T23:00:01+06:00"), ("customer.segment", "ELDERLY")])
async def test_payload_mismatch_after_processing(api, path, value):
    n = Night({"C-113": 10000})
    check_ack(await api.post(n.start()))
    ev = n.transfer("C-113", "23:00", 1000, memo="rent")
    first = await api.post(ev)
    changed = mutate(ev, path, value)
    if path == "ts":  # keep the copy valid otherwise: received_at is never earlier than ts
        changed = mutate(changed, "received_at", value)
    check_error(await api.post(changed), 409, "PAYLOAD_MISMATCH")
    same_response(first, await api.post(copy.deepcopy(ev)))  # the stored answer is untouched
    check(await api.post(n.transfer("C-113", "23:05", 9000)), "APPROVE", balance=0)


async def test_payload_mismatch_on_non_money_and_session_start(api):
    n = Night({"C-113": 10000})
    start = n.start()
    check_ack(await api.post(start))
    check_error(await api.post(mutate(start, "config.accounts", [{"account_id": "A-113", "customer_id": "C-113",
                                                                   "balance": 1}])), 409, "PAYLOAD_MISMATCH")
    login = n.login("C-113", "23:00", success=False)
    check_ack(await api.post(login))
    check_error(await api.post(mutate(login, "success", True)), 409, "PAYLOAD_MISMATCH")
    check(await api.post(n.transfer("C-113", "23:01", 10000)), "APPROVE", balance=0)


async def test_duplicate_of_compilation_failure_is_422_again(api):
    n = Night({"C-113": 10000})
    check_ack(await api.post(n.start()))
    upd = n.rules_update("23:00", [{"id": "R-X", "priority": 1, "enabled": True, "text": "@fail: gibberish"}])
    check_error(await api.post(upd), 422, "COMPILATION_FAILED")
    check_error(await api.post(copy.deepcopy(upd)), 422, "COMPILATION_FAILED")


async def test_duplicate_of_invalid_event_is_rejected_again(api):
    n = Night()
    check_ack(await api.post(n.start()))
    bad = mutate(n.login("C-113", "23:00", seq=2), "success", "no")
    check_error(await api.post(bad), 400, "INVALID_FIELD")
    check_error(await api.post(copy.deepcopy(bad)), 400, "INVALID_FIELD")
    check_ack(await api.post(n.login("C-113", "23:00")))
