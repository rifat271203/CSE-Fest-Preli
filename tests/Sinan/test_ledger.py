"""Ledger (10 marks): available balance after every approved debit, reserved hold and credit;
INTERNAL transfers; analyst verdicts release or capture holds (§10.1, §10.4)."""

from __future__ import annotations

import pytest

from support.asserts import check, check_ack, freeze
from support.factory import ALWAYS, Night, leaf, rule

HOLD_MEMO = rule("R-HOLD", leaf("event.memo", "eq", "hold-me"), "HOLD", "SOCIAL_ENGINEERING_SCAM")
DECLINE_MEMO = rule("R-DECLINE", leaf("event.memo", "eq", "decline-me"), "DECLINE", "MULE_ACTIVITY", priority=5)


async def test_approve_hold_decline_and_insufficient(api):
    n = Night({"C-113": 10000}, rules=[HOLD_MEMO, DECLINE_MEMO])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 1000)), "APPROVE", ["NONE"], [], [], balance=9000)
    check(await api.post(n.transfer("C-113", "23:01", 3000, memo="hold-me")), "HOLD", ["SOCIAL_ENGINEERING_SCAM"],
          ["R-HOLD"], [], balance=6000)
    check(await api.post(n.transfer("C-113", "23:02", 777, memo="decline-me")), "DECLINE", ["MULE_ACTIVITY"],
          ["R-DECLINE"], [], balance=6000)
    check(await api.post(n.cashout("C-113", "23:03", 6000, memo="hold-me")), "HOLD", balance=0)
    check(await api.post(n.bill("C-113", "23:04", 1)), "DECLINE", ["INSUFFICIENT_FUNDS"], [], [], balance=0)


@pytest.mark.parametrize("amount,decision,balance", [(5000, "APPROVE", 0), (5001, "DECLINE", 5000), (4999, "APPROVE", 1)])
async def test_funds_boundary(api, amount, decision, balance):
    n = Night({"C-113": 5000})
    check_ack(await api.post(n.start()))
    r = await api.post(n.card("C-113", "23:00", amount))
    check(r, decision, ["NONE"] if decision == "APPROVE" else ["INSUFFICIENT_FUNDS"], [], [], balance=balance)


async def test_insufficient_funds_skips_the_rules_entirely(api):
    n = Night({"C-113": 5000}, rules=[rule("R-ALL", ALWAYS, "DECLINE", "ACCOUNT_TAKEOVER", freeze=True, stop=True)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 6000)), "DECLINE", ["INSUFFICIENT_FUNDS"], [], [], balance=5000)
    check(await api.post(n.transfer("C-113", "23:01", 100)), "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ALL"],
          freeze("A-113"), balance=5000)


async def test_frozen_account_declines_before_funds_check_and_still_receives(api):
    n = Night({"C-113": 5000}, rules=[rule("R-F", leaf("event.memo", "eq", "x"), "DECLINE", "ACCOUNT_TAKEOVER",
                                           freeze=True)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 100, memo="x")), "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-F"],
          freeze("A-113"), balance=5000)
    check(await api.post(n.transfer("C-113", "23:01", 999999)), "DECLINE", ["ACCOUNT_FROZEN"], [], [], balance=5000)
    check(await api.post(n.salary("C-113", "23:02", 500)), "APPROVE", ["NONE"], [], [], balance=5500)
    check(await api.post(n.remit("C-113", "23:03", 500)), "APPROVE", ["NONE"], [], [], balance=6000)
    check(await api.post(n.cashout("C-113", "23:04", 1)), "DECLINE", ["ACCOUNT_FROZEN"], [], [], balance=6000)
    check_ack(await api.post(n.login("C-113", "23:05")))


async def test_money_in_never_goes_through_rules(api):
    n = Night({"C-113": 0}, rules=[rule("R-ALL", ALWAYS, "DECLINE", "ACCOUNT_TAKEOVER", freeze=True, stop=True)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.salary("C-113", "23:00", 1000)), "APPROVE", ["NONE"], [], [], balance=1000)
    check(await api.post(n.remit("C-113", "23:01", 2000)), "APPROVE", ["NONE"], [], [], balance=3000)


async def test_internal_transfer_credits_receiver_immediately(api):
    n = Night({"C-1": 10000, "C-2": 0})
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 3000, to="C-2", rail="INTERNAL")), "APPROVE", balance=7000)
    check(await api.post(n.cashout("C-2", "23:01", 3000)), "APPROVE", ["NONE"], [], [], balance=0)


async def test_held_internal_transfer_credits_only_on_legit(api):
    n = Night({"C-1": 10000, "C-2": 0}, rules=[HOLD_MEMO])
    check_ack(await api.post(n.start()))
    held = n.transfer("C-1", "23:00", 5000, to="C-2", rail="INTERNAL", memo="hold-me")
    check(await api.post(held), "HOLD", balance=5000)
    check(await api.post(n.cashout("C-2", "23:01", 1)), "DECLINE", ["INSUFFICIENT_FUNDS"], balance=0)
    check_ack(await api.post(n.verdict("23:02", held["seq"], "LEGIT")))
    check(await api.post(n.cashout("C-2", "23:03", 4999)), "APPROVE", balance=1)
    check(await api.post(n.transfer("C-1", "23:04", 5000)), "APPROVE", balance=0)  # sender stays debited


async def test_held_internal_transfer_released_on_fraud(api):
    n = Night({"C-1": 10000, "C-2": 0}, rules=[HOLD_MEMO])
    check_ack(await api.post(n.start()))
    held = n.transfer("C-1", "23:00", 6000, to="C-2", rail="INTERNAL", memo="hold-me")
    check(await api.post(held), "HOLD", balance=4000)
    check_ack(await api.post(n.verdict("23:01", held["seq"], "FRAUD")))
    check(await api.post(n.cashout("C-2", "23:02", 1)), "DECLINE", ["INSUFFICIENT_FUNDS"], balance=0)
    check(await api.post(n.transfer("C-1", "23:03", 10000)), "APPROVE", balance=0)


async def test_declined_internal_transfer_credits_nobody(api):
    n = Night({"C-1": 10000, "C-2": 0}, rules=[DECLINE_MEMO])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 6000, to="C-2", rail="INTERNAL", memo="decline-me")), "DECLINE",
          balance=10000)
    check(await api.post(n.cashout("C-2", "23:01", 1)), "DECLINE", ["INSUFFICIENT_FUNDS"], balance=0)


async def test_capacity_exceeded_internal_transfer_credits_immediately(api):
    n = Night({"C-1": 10000, "C-2": 0}, rules=[HOLD_MEMO], capacity=0)
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 6000, to="C-2", rail="INTERNAL", memo="hold-me")), "APPROVE",
          ["HOLD_CAPACITY_EXCEEDED"], ["R-HOLD"], [], balance=4000)
    check(await api.post(n.cashout("C-2", "23:01", 6000)), "APPROVE", balance=0)


async def test_fraud_verdict_twice_releases_once(api):
    n = Night({"C-113": 10000}, rules=[HOLD_MEMO])
    check_ack(await api.post(n.start()))
    held = n.transfer("C-113", "23:00", 4000, memo="hold-me")
    check(await api.post(held), "HOLD", balance=6000)
    check_ack(await api.post(n.verdict("23:01", held["seq"], "FRAUD")))
    check_ack(await api.post(n.verdict("23:02", held["seq"], "FRAUD")))
    check(await api.post(n.transfer("C-113", "23:03", 10000)), "APPROVE", balance=0)
    check(await api.post(n.transfer("C-113", "23:04", 1)), "DECLINE", ["INSUFFICIENT_FUNDS"], balance=0)


async def test_legit_then_fraud_verdict_changes_no_money(api):
    n = Night({"C-113": 10000}, rules=[HOLD_MEMO])
    check_ack(await api.post(n.start()))
    held = n.transfer("C-113", "23:00", 4000, memo="hold-me")
    check(await api.post(held), "HOLD", balance=6000)
    check_ack(await api.post(n.verdict("23:01", held["seq"], "LEGIT")))
    check_ack(await api.post(n.verdict("23:02", held["seq"], "FRAUD")))
    check(await api.post(n.transfer("C-113", "23:03", 6000)), "APPROVE", balance=0)
    check(await api.post(n.transfer("C-113", "23:04", 1)), "DECLINE", ["INSUFFICIENT_FUNDS"], balance=0)


@pytest.mark.parametrize("kind", ["approved", "declined", "login", "capacity_exceeded"])
async def test_verdict_on_a_non_hold_moves_no_money(api, kind):
    n = Night({"C-113": 10000}, rules=[HOLD_MEMO, DECLINE_MEMO], capacity=0)
    check_ack(await api.post(n.start()))
    if kind == "approved":
        ev, left = n.transfer("C-113", "23:00", 1000), 9000
    elif kind == "declined":
        ev, left = n.transfer("C-113", "23:00", 1000, memo="decline-me"), 10000
    elif kind == "login":
        ev, left = n.login("C-113", "23:00"), 10000
    else:
        ev, left = n.transfer("C-113", "23:00", 1000, memo="hold-me"), 9000
    await api.post(ev)
    check_ack(await api.post(n.verdict("23:01", ev["seq"], "FRAUD")))
    check(await api.post(n.transfer("C-113", "23:02", left)), "APPROVE", balance=0)


async def test_verdict_about_a_future_event_does_nothing_later(api):
    n = Night({"C-113": 10000}, rules=[HOLD_MEMO])
    check_ack(await api.post(n.start()))
    check_ack(await api.post(n.verdict("23:00", ref_seq=4, verdict="FRAUD")))  # seq 2 names seq 4
    check_ack(await api.post(n.login("C-113", "23:01")))
    held = n.transfer("C-113", "23:02", 4000, memo="hold-me")
    check(await api.post(held), "HOLD", balance=6000)
    check(await api.post(n.transfer("C-113", "23:03", 6000)), "APPROVE", balance=0)  # still reserved
    check_ack(await api.post(n.verdict("23:04", held["seq"], "FRAUD")))
    check(await api.post(n.transfer("C-113", "23:05", 4000)), "APPROVE", balance=0)


async def test_amounts_beyond_53_bits_are_exact(api):
    big = 2**53 + 1  # 9007199254740993: a float or a JS number would round it
    n = Night({"C-113": big})
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 2**53)), "APPROVE", balance=1)
    check(await api.post(n.salary("C-113", "23:01", 2**63)), "APPROVE", balance=2**63 + 1)


async def test_accounts_are_independent(api):
    n = Night({"C-1": 1000, "C-2": 5000})
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 2000)), "DECLINE", ["INSUFFICIENT_FUNDS"], balance=1000)
    check(await api.post(n.transfer("C-2", "23:01", 2000)), "APPROVE", balance=3000)


async def test_balance_after_only_on_money_events(api):
    n = Night()
    check_ack(await api.post(n.start()))
    for ev in (n.login("C-113", "23:00"), n.sim_swap("C-113", "23:01"), n.device_change("C-113", "23:02"),
               n.password_reset("C-113", "23:03"), n.beneficiary_add("C-113", "23:04"),
               n.verdict("23:05", 2), n.rules_update("23:06", []), n.end("23:07")):
        check_ack(await api.post(ev))
