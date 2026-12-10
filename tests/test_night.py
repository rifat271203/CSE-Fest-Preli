from factory import event, start, transfer

from app.engine import Ruleset
from app.night import Night

DEFAULT = {"decision": "APPROVE", "reason": "NONE"}


def night(rules=(), capacity=5, accounts=None) -> Night:
    n = Night(start(capacity=capacity, accounts=accounts, balance=1000)["config"])
    n.ruleset = Ruleset(DEFAULT, [
        {"id": rid, "priority": i, "when": when, "then": then, "stop": False}
        for i, (rid, when, then) in enumerate(rules)
    ])
    return n


def amount_at_least(n):
    return {"fact": "event.amount", "op": "gte", "value": n}


HOLD = {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False}
FREEZE = {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": True}


def salary(seq, minute, amount):
    return event(seq, "SALARY_CREDIT", minute, account_id="A-1", amount=amount, source="Employer")


def verdict(seq, minute, ref, value):
    return event(seq, "ANALYST_VERDICT", minute, ref_seq=ref, verdict=value)


def test_insufficient_funds_skips_rules() -> None:
    n = night([("R1", amount_at_least(1), HOLD)])
    body = n.process(transfer(2, 1, 1001))
    assert body["decision"] == "DECLINE" and body["reason_codes"] == ["INSUFFICIENT_FUNDS"]
    assert body["matched_rules"] == [] and body["balance_after"] == 1000 and "facts" not in body


def test_freeze_then_frozen_decline_but_credits_still_land() -> None:
    n = night([("R1", amount_at_least(500), FREEZE)])
    body = n.process(transfer(2, 1, 600))
    assert body["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
    assert body["balance_after"] == 1000
    assert n.process(salary(3, 2, 50))["balance_after"] == 1050
    blocked = n.process(transfer(4, 3, 10))
    assert (blocked["decision"], blocked["reason_codes"], blocked["actions"]) == ("DECLINE", ["ACCOUNT_FROZEN"], [])


def test_hold_then_fraud_releases_and_second_verdict_does_nothing() -> None:
    n = night([("R1", amount_at_least(100), HOLD)])
    assert n.process(transfer(2, 1, 300))["balance_after"] == 700
    assert n.process(verdict(3, 2, 2, "FRAUD"))["decision"] == "ACK"
    assert n.available["A-1"] == 1000
    n.process(verdict(4, 3, 2, "LEGIT"))
    assert n.available["A-1"] == 1000


def test_internal_transfer_credit_timing() -> None:
    accounts = [{"account_id": "A-1", "customer_id": "C-1", "balance": 1000},
                {"account_id": "A-2", "customer_id": "C-2", "balance": 0}]
    n = night([("R1", amount_at_least(500), HOLD)], accounts=accounts)
    n.process(transfer(2, 1, 100, payee="A-2", rail="INTERNAL"))
    assert n.available["A-2"] == 100  # approved: credited at once
    n.process(transfer(3, 2, 600, payee="A-2", rail="INTERNAL"))
    assert n.available["A-2"] == 100  # held: not yet
    n.process(verdict(4, 3, 3, "LEGIT"))
    assert n.available == {"A-1": 300, "A-2": 700}


def test_hold_capacity_per_dhaka_hour() -> None:
    n = night([("R1", amount_at_least(1), HOLD)], capacity=1)
    assert n.process(transfer(2, 10, 10))["decision"] == "HOLD"  # 22:10
    over = n.process(transfer(3, 20, 10))  # 22:20, same hour
    assert (over["decision"], over["reason_codes"], over["matched_rules"]) == (
        "APPROVE", ["HOLD_CAPACITY_EXCEEDED"], ["R1"])
    assert over["balance_after"] == 980
    assert n.process(transfer(4, 61, 10))["decision"] == "HOLD"  # 23:01, new hour


def test_fraud_verdict_marks_payee_even_if_approved() -> None:
    fraud = {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": True}
    n = night([("R1", fraud, HOLD)])
    assert n.process(transfer(2, 1, 10))["decision"] == "APPROVE"
    n.process(verdict(3, 2, 2, "FRAUD"))
    body = n.process(transfer(4, 3, 10))
    assert body["decision"] == "HOLD"
    assert body["facts"] == {"counterparty.confirmed_fraud": True}


def test_verdict_about_future_or_non_money_event_has_no_effect() -> None:
    n = night()
    n.process(event(2, "SIM_SWAP", 1))
    n.process(verdict(3, 2, 2, "FRAUD"))
    n.process(verdict(4, 3, 9, "FRAUD"))
    assert n.available["A-1"] == 1000 and n.fraud_payees == set()
