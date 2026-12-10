"""Decision pipeline (§10.2-10.5): hold capacity, freeze, default decision, confirmed-fraud payees."""

from __future__ import annotations

from support.asserts import check, check_ack, freeze
from support.factory import ALWAYS, NEVER, Night, leaf, probe, rule

HOLD_ALL = rule("R-H", ALWAYS, "HOLD", "MULE_ACTIVITY")


async def test_hold_capacity_per_dhaka_hour_and_never_restored(api):
    n = Night({"C-113": 100000}, rules=[HOLD_ALL], capacity=2)
    check_ack(await api.post(n.start()))
    first = n.transfer("C-113", "23:05", 1000)
    check(await api.post(first), "HOLD", ["MULE_ACTIVITY"], ["R-H"], [], balance=99000)
    check(await api.post(n.transfer("C-113", "23:20", 1000)), "HOLD", balance=98000)
    check_ack(await api.post(n.verdict("23:30", first["seq"], "FRAUD")))  # releases money, not capacity
    check(await api.post(n.transfer("C-113", "23:59:59", 1000)), "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-H"], [],
          balance=98000)
    check(await api.post(n.transfer("C-113", "00:00:00", 1000)), "HOLD", ["MULE_ACTIVITY"], ["R-H"], [], balance=97000)
    check(await api.post(n.transfer("C-113", "00:59:00", 1000)), "HOLD", balance=96000)
    check(await api.post(n.transfer("C-113", "00:59:59", 1000)), "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], balance=95000)


async def test_zero_capacity_turns_every_hold_into_approve(api):
    n = Night({"C-113": 10000}, rules=[HOLD_ALL], capacity=0)
    check_ack(await api.post(n.start()))
    for i in range(3):
        check(await api.post(n.card("C-113", f"23:0{i}", 100)), "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R-H"], [],
              balance=10000 - 100 * (i + 1))


async def test_default_hold_uses_capacity_with_no_matched_rule(api):
    n = Night({"C-113": 10000}, rules=[rule("R-N", NEVER, "DECLINE", "ACCOUNT_TAKEOVER")], default=("HOLD", "NONE"),
              capacity=1)
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 1000)), "HOLD", ["NONE"], [], [], balance=9000)
    check(await api.post(n.transfer("C-113", "23:10", 1000)), "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], [], [],
          balance=8000)


async def test_default_decline_never_freezes(api):
    n = Night({"C-113": 10000}, default=("DECLINE", "ACCOUNT_TAKEOVER"))
    check_ack(await api.post(n.start()))
    for t in ("23:00", "23:01"):
        check(await api.post(n.transfer("C-113", t, 1000)), "DECLINE", ["ACCOUNT_TAKEOVER"], [], [], balance=10000)


async def test_freeze_only_the_event_account_for_the_rest_of_the_night(api):
    n = Night({"C-1": 10000, "C-2": 10000},
              rules=[rule("R-F", leaf("event.amount", "eq", 777), "DECLINE", "ACCOUNT_TAKEOVER", freeze=True, stop=True)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 777)), "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-F"], freeze("A-1"),
          balance=10000)
    check(await api.post(n.card("C-1", "23:01", 5)), "DECLINE", ["ACCOUNT_FROZEN"], [], [], balance=10000)
    check(await api.post(n.transfer("C-2", "23:02", 5)), "APPROVE", ["NONE"], [], [], balance=9995)
    check_ack(await api.post(n.login("C-1", "23:03")))
    check(await api.post(n.transfer("C-1", "03:00", 5)), "DECLINE", ["ACCOUNT_FROZEN"], [], [], balance=10000)


async def test_decline_without_freeze_leaves_account_open(api):
    n = Night({"C-113": 10000}, rules=[rule("R-D", leaf("event.amount", "eq", 777), "DECLINE", "CARD_TESTING")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.card("C-113", "23:00", 777)), "DECLINE", ["CARD_TESTING"], ["R-D"], [], balance=10000)
    check(await api.post(n.card("C-113", "23:01", 10)), "APPROVE", ["NONE"], [], [], balance=9990)


async def test_freeze_from_any_matched_decline_rule(api):
    """Two DECLINE rules match; only the second asks for a freeze -> the account is frozen."""
    n = Night({"C-113": 10000}, rules=[rule("R-1", ALWAYS, "DECLINE", "MULE_ACTIVITY", priority=1),
                                       rule("R-2", ALWAYS, "DECLINE", "MULE_ACTIVITY", freeze=True, priority=2)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 100)), "DECLINE", matched=["R-1", "R-2"],
          actions=freeze("A-113"), balance=10000)
    check(await api.post(n.transfer("C-113", "23:01", 100)), "DECLINE", ["ACCOUNT_FROZEN"], [], [], balance=10000)


async def test_hold_rule_with_freeze_flag_freezes_nothing(api):
    """freeze is "only on DECLINE rules"; a HOLD result never carries a FREEZE action."""
    n = Night({"C-113": 10000}, rules=[rule("R-H", ALWAYS, "HOLD", "ACCOUNT_TAKEOVER", freeze=True)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-113", "23:00", 100)), "HOLD", ["ACCOUNT_TAKEOVER"], ["R-H"], [], balance=9900)
    check(await api.post(n.transfer("C-113", "23:01", 100)), "HOLD", balance=9800)


async def test_confirmed_fraud_payee_for_every_later_sender(api):
    n = Night({"C-1": 100000, "C-2": 100000},
              rules=[rule("R-CF", leaf("counterparty.confirmed_fraud", "eq", True), "DECLINE", "MULE_ACTIVITY",
                          stop=True, priority=1)])
    check_ack(await api.post(n.start()))
    t1 = n.transfer("C-1", "23:00", 1000, to="X-666")
    check(await api.post(t1), "APPROVE", ["NONE"], [], [], balance=99000, facts={"counterparty.confirmed_fraud": False})
    check_ack(await api.post(n.verdict("23:01", t1["seq"], "FRAUD")))  # not a HOLD: no money effect
    check(await api.post(n.transfer("C-2", "23:02", 500, to="X-666")), "DECLINE", ["MULE_ACTIVITY"], ["R-CF"], [],
          balance=100000, facts={"counterparty.confirmed_fraud": True})
    check(await api.post(n.transfer("C-2", "23:03", 500, to="X-777")), "APPROVE",
          facts={"counterparty.confirmed_fraud": False}, balance=99500)
    check(await api.post(n.card("C-1", "23:04", 100)), "APPROVE", facts={"counterparty.confirmed_fraud": None},
          balance=98900)
    check(await api.post(n.transfer("C-1", "23:05", 1, to="X-666")), "DECLINE", ["MULE_ACTIVITY"], balance=98900)


async def test_fraud_verdict_on_declined_transfer_still_marks_payee(api):
    n = Night({"C-1": 100}, rules=[probe("counterparty.confirmed_fraud")])
    check_ack(await api.post(n.start()))
    t1 = n.transfer("C-1", "23:00", 1000, to="X-9")  # insufficient funds
    check(await api.post(t1), "DECLINE", ["INSUFFICIENT_FUNDS"], [], [], balance=100)
    check_ack(await api.post(n.verdict("23:01", t1["seq"], "FRAUD")))
    check(await api.post(n.transfer("C-1", "23:02", 10, to="X-9")), "APPROVE",
          facts={"counterparty.confirmed_fraud": True}, balance=90)


async def test_legit_verdict_and_non_transfer_fraud_mark_nobody(api):
    n = Night({"C-1": 10000}, rules=[probe("counterparty.confirmed_fraud")])
    check_ack(await api.post(n.start()))
    t1 = n.transfer("C-1", "23:00", 10, to="X-1")
    c1 = n.card("C-1", "23:01", 10)
    await api.post(t1)
    await api.post(c1)
    check_ack(await api.post(n.verdict("23:02", t1["seq"], "LEGIT")))
    check_ack(await api.post(n.verdict("23:03", c1["seq"], "FRAUD")))
    check(await api.post(n.transfer("C-1", "23:04", 10, to="X-1")), "APPROVE",
          facts={"counterparty.confirmed_fraud": False}, balance=9970)


async def test_system_codes_responses_carry_no_rules(api):
    n = Night({"C-113": 50}, rules=[rule("R-A", ALWAYS, "APPROVE", "NONE")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.bill("C-113", "23:00", 51)), "DECLINE", ["INSUFFICIENT_FUNDS"], [], [], balance=50)
    check(await api.post(n.bill("C-113", "23:01", 50)), "APPROVE", ["NONE"], ["R-A"], [], balance=0)
