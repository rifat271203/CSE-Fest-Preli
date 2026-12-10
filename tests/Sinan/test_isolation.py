"""Isolation (6 marks): nights never share state - balances, rules, holds, freezes, confirmed-fraud
payees, seq numbering, history - even when they reuse the same customer and account ids (§6)."""

from __future__ import annotations

import pytest

from support.asserts import check, check_ack, check_error, freeze
from support.factory import ALWAYS, Night, probe, rule

pytestmark = pytest.mark.fake_rules


async def test_same_ids_different_balances(api):
    a, b = Night({"C-1": 100}), Night({"C-1": 10_000})
    check_ack(await api.post(a.start()))
    check_ack(await api.post(b.start()))
    check(await api.post(a.card("C-1", "23:00", 500)), "DECLINE", ["INSUFFICIENT_FUNDS"], balance=100)
    check(await api.post(b.card("C-1", "23:00", 500)), "APPROVE", balance=9500)


async def test_rules_and_updates_are_per_night(api):
    a = Night({"C-1": 10_000}, rules=[rule("R-A", ALWAYS, "DECLINE", "MULE_ACTIVITY")])
    b = Night({"C-1": 10_000})
    check_ack(await api.post(a.start()))
    check_ack(await api.post(b.start()))
    check_ack(await api.post(b.rules_update("23:00", [rule("R-B", ALWAYS, "HOLD", "ACCOUNT_TAKEOVER")])))
    check(await api.post(a.card("C-1", "23:01", 10)), "DECLINE", ["MULE_ACTIVITY"], ["R-A"])
    check(await api.post(b.card("C-1", "23:01", 10)), "HOLD", ["ACCOUNT_TAKEOVER"], ["R-B"])


async def test_freeze_is_per_night(api):
    a = Night({"C-1": 10_000}, rules=[rule("R-F", ALWAYS, "DECLINE", "ACCOUNT_TAKEOVER", freeze=True)])
    b = Night({"C-1": 10_000})
    check_ack(await api.post(a.start()))
    check_ack(await api.post(b.start()))
    check(await api.post(a.card("C-1", "23:00", 10)), "DECLINE", actions=freeze("A-1"))
    check(await api.post(b.card("C-1", "23:00", 10)), "APPROVE", ["NONE"], [], [], balance=9990)


async def test_hold_capacity_is_per_night(api):
    a = Night({"C-1": 10_000}, rules=[rule("R-H", ALWAYS, "HOLD", "MULE_ACTIVITY")], capacity=1)
    b = Night({"C-1": 10_000}, rules=[rule("R-H", ALWAYS, "HOLD", "MULE_ACTIVITY")], capacity=1)
    check_ack(await api.post(a.start()))
    check_ack(await api.post(b.start()))
    check(await api.post(a.card("C-1", "23:00", 10)), "HOLD")
    check(await api.post(b.card("C-1", "23:00", 10)), "HOLD")
    check(await api.post(a.card("C-1", "23:01", 10)), "APPROVE", ["HOLD_CAPACITY_EXCEEDED"])


async def test_confirmed_fraud_payee_is_per_night(api):
    a = Night({"C-1": 10_000}, rules=[probe("counterparty.confirmed_fraud")])
    b = Night({"C-1": 10_000}, rules=[probe("counterparty.confirmed_fraud")])
    check_ack(await api.post(a.start()))
    check_ack(await api.post(b.start()))
    t = a.transfer("C-1", "23:00", 10, to="X-666")
    await api.post(t)
    check_ack(await api.post(a.verdict("23:01", t["seq"], "FRAUD")))
    check(await api.post(a.transfer("C-1", "23:02", 10, to="X-666")), "APPROVE",
          facts={"counterparty.confirmed_fraud": True})
    check(await api.post(b.transfer("C-1", "23:02", 10, to="X-666")), "APPROVE",
          facts={"counterparty.confirmed_fraud": False})


async def test_seq_numbering_is_per_night(api):
    a, b = Night({"C-1": 10_000}), Night({"C-1": 10_000})
    check_ack(await api.post(a.start()))
    for i in range(5):
        await api.post(a.card("C-1", f"23:0{i}", 10))
    check_ack(await api.post(b.start()))
    r = await api.post(b.card("C-1", "23:00", 10))  # seq 2 in night B is new, not stale
    check(r, "APPROVE", balance=9990)
    assert r.elapsed < 1.0


async def test_session_ids_are_compared_exactly(api):
    a = Night({"C-1": 100}, session_id="NIGHT-7")
    check_ack(await api.post(a.start()))
    for sid in ("night-7", "NIGHT-7 ", " NIGHT-7", "NIGHT-07"):
        b = Night({"C-1": 100}, session_id=sid)
        check_error(await api.post(b.card("C-1", "23:00", 10, seq=2)), 400, "UNKNOWN_SESSION")
    check(await api.post(a.card("C-1", "23:00", 10)), "APPROVE", balance=90)


async def test_a_new_night_with_an_old_session_id_is_a_mismatch_not_a_reset(api):
    """The grader never reuses a session_id; if one comes back with another config it is 409, not a reset."""
    a = Night({"C-1": 100})
    check_ack(await api.post(a.start()))
    check(await api.post(a.card("C-1", "23:00", 60)), "APPROVE", balance=40)
    b = Night({"C-1": 999}, session_id=a.sid)
    check_error(await api.post(b.start()), 409, "PAYLOAD_MISMATCH")
    check(await api.post(a.card("C-1", "23:01", 40)), "APPROVE", balance=0)


async def test_history_features_do_not_leak_between_nights(api):
    a = Night({"C-1": 10_000}, rules=[probe("f.out_count_30m", "f.failed_logins_30m", "f.senders_15m")])
    b = Night({"C-1": 10_000}, rules=[probe("f.out_count_30m", "f.failed_logins_30m", "f.senders_15m")])
    check_ack(await api.post(a.start()))
    check_ack(await api.post(b.start()))
    for i in range(3):
        await api.post(a.login("C-1", f"23:0{i}", success=False))
        await api.post(a.transfer("C-1", f"23:0{i}:30", 10, to="X-1"))
    check(await api.post(b.transfer("C-1", "23:10", 10, to="X-1")), "APPROVE",
          facts={"f.out_count_30m": 0, "f.failed_logins_30m": 0, "f.senders_15m": 1})
