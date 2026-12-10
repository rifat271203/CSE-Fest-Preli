"""Facts (18 marks, the biggest dimension): every f.* feature of the keyword table, computed
over the night's history (Rule Language §1.6, §2).  Every expected value here was worked
out by hand from the table, not taken from the reference model.

A `probe` rule never matches but reads the listed facts, so the service must echo them;
missing values are echoed as null.
"""

from __future__ import annotations

import pytest

from support.asserts import check, check_ack
from support.factory import Night, leaf, probe, rule

pytestmark = pytest.mark.fake_rules

OUT = ["f.out_count_10m", "f.out_count_15m", "f.out_count_20m", "f.out_count_25m", "f.out_count_30m",
       "f.out_cnt_60m", "f.out_sum_15m", "f.out_sum_30m", "f.out_sum_60m", "f.out_sum_90m", "f.out_sum_30m_inc",
       "f.tr_max_60m", "f.mins_since_out", "f.last_memo", "f.last_out_memo", "f.out_new_sum_90m",
       "f.cust_amt_60m", "f.mins_since_fail", "f.mins_since_login", "account.balance",
       "txn.amount_pct_of_monthly_avg", "txn.hour", "txn.geo_is_home", "counterparty.is_new",
       "counterparty.first_seen_days"]


async def test_scenario_a_outgoing_windows_and_boundaries(api):
    """Window edges: an event exactly W minutes back counts, one a second older does not."""
    n = Night({"C-1": 1_000_000}, rules=[probe(*OUT)])
    check_ack(await api.post(n.start()))
    for ev in (n.transfer("C-1", "22:40:00", 100, to="X-1", memo="rent"),
               n.card("C-1", "22:49:59", 7, card="K-2"),
               n.card("C-1", "22:50:00", 200),
               n.bill("C-1", "23:00:00", 300),
               n.cashout("C-1", "23:05:00", 400),
               n.transfer("C-1", "23:10:00", 500, to="X-2", first_seen="2026-01-01", memo=None),
               n.login("C-1", "23:10:30", success=False),
               n.salary("C-1", "23:15:00", 1000)):
        await api.post(ev)
    r = await api.post(n.transfer("C-1", "23:20:00", 600, to="X-3", memo="x"))
    check(r, "APPROVE", ["NONE"], [], [], balance=998_893, facts={
        "f.out_count_10m": 1,       # 23:10:00 transfer (on the edge)
        "f.out_count_15m": 2,       # + 23:05 cash-out (edge)
        "f.out_count_20m": 3,       # + 23:00 bill (edge)
        "f.out_count_25m": 3,
        "f.out_count_30m": 4,       # + 22:50:00 card (edge); 22:49:59 is outside
        "f.out_cnt_60m": 6,         # + 22:49:59 card + 22:40 transfer
        "f.out_sum_15m": 900,
        "f.out_sum_30m": 1400,
        "f.out_sum_60m": 1507,
        "f.out_sum_90m": 1507,
        "f.out_sum_30m_inc": 2000,  # 1400 + the current 600
        "f.tr_max_60m": 500,
        "f.mins_since_out": 10,
        "f.last_memo": None,        # the latest transfer has memo null -> missing
        "f.last_out_memo": None,    # same transfer is later than the cash-out
        "f.out_new_sum_90m": 100,   # only the 22:40 transfer had first_seen null
        "f.cust_amt_60m": 600,      # transfers 100 + 500; logins have no amount
        "f.mins_since_fail": 9,     # 9 min 30 s, rounded down
        "f.mins_since_login": None,
        "account.balance": 999_493,  # 1_000_000 - 1507 out + 1000 salary
        "txn.amount_pct_of_monthly_avg": 2,
        "txn.hour": 23,
        "txn.geo_is_home": False,   # Dhaka vs home Rajshahi
        "counterparty.is_new": True,
        "counterparty.first_seen_days": None,
    })


async def test_scenario_b_card_features_are_per_card(api):
    feats = ["f.card_cnt_5m", "f.card_count_10m", "f.card_txn_15m", "f.card_30m", "f.card_max_30m",
             "f.card_max_120m", "f.small_card_10m", "f.out_count_10m"]
    n = Night({"C-1": 100_000}, rules=[probe(*feats)])
    check_ack(await api.post(n.start()))
    for ev in (n.card("C-1", "23:00", 50, card="K-1"), n.card("C-1", "23:05", 150, card="K-1"),
               n.card("C-1", "23:06", 99, card="K-2"), n.card("C-1", "23:10", 100, card="K-1")):
        await api.post(ev)
    r = await api.post(n.card("C-1", "23:15", 200, card="K-1"))
    check(r, "APPROVE", balance=100_000 - 599, facts={
        "f.card_cnt_5m": 1, "f.card_count_10m": 2, "f.card_txn_15m": 3, "f.card_30m": 3,
        "f.card_max_30m": 150,
        "f.card_max_120m": 200,     # the current event counts for this one
        "f.small_card_10m": 1,      # 23:10 (100 <= 100); 23:05 is 150
        "f.out_count_10m": 3,       # account key: both cards count
    })


async def test_card_features_are_missing_on_events_without_a_card(api):
    feats = ["f.card_30m", "f.card_max_30m", "f.small_card_10m", "f.dev_big_60m", "f.senders_15m", "f.payers_60m"]
    n = Night({"C-1": 100_000}, rules=[probe(*feats)])
    check_ack(await api.post(n.start()))
    await api.post(n.card("C-1", "23:00", 50))
    r = await api.post(n.bill("C-1", "23:05", 50))
    check(r, "APPROVE", facts={f: None for f in feats})
    # keyed on the account, which a bill payment has: 0, not missing
    n2 = Night({"C-1": 100_000}, rules=[probe("f.agents_90m", "f.cashouts_10m")])
    check_ack(await api.post(n2.start()))
    check(await api.post(n2.bill("C-1", "23:05", 50)), "APPROVE", facts={"f.agents_90m": 0, "f.cashouts_10m": 0})


async def test_scenario_c_payee_features_and_declined_events_are_history(api):
    """C-2 has no money: its transfers are declined but still count (history = every processed event)."""
    feats = ["f.senders_15m", "f.cp_senders_30m", "f.payers_60m", "f.senders_to_cp_60m"]
    n = Night({"C-1": 100_000, "C-2": 0, "C-3": 100_000}, rules=[probe(*feats)])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 10, to="X-9")), "APPROVE")
    check(await api.post(n.transfer("C-2", "23:05", 10, to="X-9")), "DECLINE", ["INSUFFICIENT_FUNDS"])
    check(await api.post(n.transfer("C-1", "23:10", 10, to="X-9")), "APPROVE")
    check(await api.post(n.transfer("C-2", "23:12", 10, to="X-5")), "DECLINE", ["INSUFFICIENT_FUNDS"])
    r = await api.post(n.transfer("C-3", "23:20", 10, to="X-9"))
    check(r, "APPROVE", facts={"f.senders_15m": 3, "f.cp_senders_30m": 3, "f.payers_60m": 2,
                               "f.senders_to_cp_60m": 3})
    r = await api.post(n.transfer("C-1", "23:21", 10, to="X-9"))
    check(r, "APPROVE", facts={"f.senders_15m": 2,  # [23:06, 23:21]: A-1, A-3, and the current A-1 again
                               "f.cp_senders_30m": 3, "f.payers_60m": 3, "f.senders_to_cp_60m": 3})


async def test_scenario_d_customer_and_device_features(api):
    feats = ["f.failed_logins_20m", "f.failed_logins_30m", "f.failed_logins_45m", "f.failed_logins_60m",
             "f.failed_25m", "f.mins_since_fail", "f.mins_since_login", "f.devices_60m", "f.dev_fail_30m",
             "f.mins_since_sim_swap", "f.mins_since_device_change", "f.new_device", "f.mins_since_reset",
             "f.last_reset_method", "f.dev_people_60m", "f.dev_big_60m", "f.mins_since_out"]
    n = Night({"C-1": 100_000, "C-2": 50_000}, rules=[probe(*feats)])
    check_ack(await api.post(n.start()))
    for ev in (n.login("C-1", "22:40", success=False, device="D-1"),
               n.transfer("C-1", "22:45", 9999, device="D-1"),
               n.login("C-1", "22:50", success=False, device="D-2"),
               n.login("C-1", "23:00", success=True, device="D-1"),
               n.login("C-1", "23:05", success=False, device="D-3"),
               n.sim_swap("C-1", "23:06"),
               n.device_change("C-1", "23:07", old="D-1", new="D-9"),
               n.password_reset("C-1", "23:08", method="CALL_CENTER", device="D-9"),
               n.login("C-2", "23:10", success=False, device="D-1"),
               n.transfer("C-2", "23:12", 10000, device="D-1"),
               n.cashout("C-2", "23:13", 20000)):  # cash-outs carry no device_id: never in dev_big
        await api.post(ev)
    r = await api.post(n.transfer("C-1", "23:20:30", 100, device="D-1"))
    check(r, "APPROVE", facts={
        "f.failed_logins_20m": 1,   # [23:00:30, 23:20:30]: 23:05
        "f.failed_logins_30m": 1,   # 22:50:00 is before 22:50:30
        "f.failed_logins_45m": 3,
        "f.failed_logins_60m": 3,
        "f.failed_25m": 1,
        "f.mins_since_fail": 15,
        "f.mins_since_login": 20,
        "f.devices_60m": 3,         # D-1, D-2, D-3 (customer key)
        "f.dev_fail_30m": 1,        # C-2's failed login on D-1 (device key)
        "f.mins_since_sim_swap": 14,
        "f.mins_since_device_change": 13,
        "f.new_device": "D-9",
        "f.mins_since_reset": 12,
        "f.last_reset_method": "CALL_CENTER",
        "f.dev_people_60m": 2,      # C-1 and C-2 on D-1
        "f.dev_big_60m": 1,         # C-2's 10000 transfer; 9999 is below, the cash-out has no device
        "f.mins_since_out": 35,     # 22:45 transfer, 35 min 30 s
    })


async def test_scenario_e_cashout_features(api):
    feats = ["f.cashouts_10m", "f.cash_count_60m", "f.cash_max_45m", "f.agents_90m", "f.last_out_memo",
             "f.last_memo", "f.bills_20m", "counterparty.is_new", "txn.geo_is_home"]
    n = Night({"C-1": 100_000}, rules=[probe(*feats)])
    check_ack(await api.post(n.start()))
    for ev in (n.cashout("C-1", "23:00", 500, agent="AG-1", memo="first"),
               n.cashout("C-1", "23:10", 1500, agent="AG-2", memo=""),
               n.cashout("C-1", "23:15", 700, agent="AG-1")):
        await api.post(ev)
    r = await api.post(n.cashout("C-1", "23:20", 300, agent="AG-3", geo="Rajshahi"))
    check(r, "APPROVE", balance=100_000 - 3000, facts={
        "f.cashouts_10m": 2, "f.cash_count_60m": 3, "f.cash_max_45m": 1500,
        "f.agents_90m": 3,          # AG-1, AG-2 + the current AG-3
        "f.last_out_memo": None,    # the 23:15 cash-out has no memo
        "f.last_memo": None,        # no transfers at all
        "f.bills_20m": 0,
        "counterparty.is_new": None,  # transfers only
        "txn.geo_is_home": True,
    })


async def test_empty_string_memo_is_present(api):
    n = Night({"C-1": 100_000}, rules=[probe("f.last_out_memo", "f.last_memo")])
    check_ack(await api.post(n.start()))
    await api.post(n.transfer("C-1", "23:00", 10, memo=""))
    check(await api.post(n.cashout("C-1", "23:01", 10)), "APPROVE", facts={"f.last_out_memo": "", "f.last_memo": ""})


async def test_bills_and_missing_builtins_on_bill_and_card(api):
    feats = ["f.bills_20m", "txn.geo_is_home", "counterparty.confirmed_fraud", "f.devices_60m", "txn.hour"]
    n = Night({"C-1": 100_000}, rules=[probe(*feats)])
    check_ack(await api.post(n.start()))
    await api.post(n.bill("C-1", "23:00", 10))
    await api.post(n.bill("C-1", "23:05", 10))
    await api.post(n.login("C-1", "23:06", device="D-4"))
    check(await api.post(n.bill("C-1", "23:20", 10)), "APPROVE", facts={
        "f.bills_20m": 2, "txn.geo_is_home": None, "counterparty.confirmed_fraud": None, "f.devices_60m": 1,
        "txn.hour": 23})
    check(await api.post(n.card("C-1", "00:15", 10)), "APPROVE", facts={
        "f.bills_20m": 0, "txn.geo_is_home": None, "counterparty.confirmed_fraud": None, "f.devices_60m": 0,
        "txn.hour": 0})


async def test_scenario_g_counterparty_builtins(api):
    feats = ["counterparty.first_seen_days", "counterparty.mins_since_beneficiary_add", "counterparty.is_new"]
    n = Night({"C-1": 100_000, "C-2": 100_000}, rules=[probe(*feats)])
    check_ack(await api.post(n.start()))
    for ev in (n.beneficiary_add("C-1", "23:00:30", account="X-9"), n.beneficiary_add("C-1", "23:05", account="X-9"),
               n.beneficiary_add("C-2", "23:10", account="X-9"), n.beneficiary_add("C-1", "23:15", account="X-8")):
        check_ack(await api.post(ev))
    check(await api.post(n.transfer("C-1", "23:20:59", 10, to="X-9", first_seen="2026-12-10")), "APPROVE", facts={
        "counterparty.first_seen_days": 0, "counterparty.mins_since_beneficiary_add": 15,
        "counterparty.is_new": False})
    check(await api.post(n.transfer("C-1", "00:30", 10, to="X-7", first_seen="2026-12-10")), "APPROVE", facts={
        "counterparty.first_seen_days": 1,  # Dhaka calendar: Dec 11 - Dec 10
        "counterparty.mins_since_beneficiary_add": None, "counterparty.is_new": False})
    check(await api.post(n.transfer("C-1", "00:31", 10, to="X-7", first_seen="2024-02-29")), "APPROVE",
          facts_sub={"counterparty.first_seen_days": 1016})


@pytest.mark.parametrize("avg,amount,pct", [(0, 7, 700), (3, 10, 333), (30000, 29999, 99), (30000, 30000, 100),
                                            (1, 10**15, 10**17), (200, 1, 0)])
async def test_amount_pct_of_monthly_avg_is_floored(api, avg, amount, pct):
    n = Night({"C-1": 10**18}, rules=[probe("txn.amount_pct_of_monthly_avg")], profiles={"C-1": {"avg_monthly_out": avg}})
    check_ack(await api.post(n.start()))
    check(await api.post(n.card("C-1", "23:00", amount)), "APPROVE", facts={"txn.amount_pct_of_monthly_avg": pct})


@pytest.mark.parametrize("geo,home,expected", [("Rajshahi", "Rajshahi", True), ("rajshahi", "Rajshahi", False),
                                               ("Rajshahi ", "Rajshahi", False), ("", "", True)])
async def test_geo_is_home_is_exact(api, geo, home, expected):
    n = Night({"C-1": 10**6}, rules=[probe("txn.geo_is_home")], profiles={"C-1": {"home_geo": home}})
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 10, geo=geo)), "APPROVE", facts={"txn.geo_is_home": expected})


async def test_account_balance_is_available_after_holds(api):
    n = Night({"C-1": 10_000}, rules=[rule("R-H", leaf("event.amount", "eq", 4000), "HOLD", "MULE_ACTIVITY"),
                                      probe("account.balance")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 4000)), "HOLD", facts={"account.balance": 10_000}, balance=6000)
    check(await api.post(n.transfer("C-1", "23:01", 1000)), "APPROVE", facts={"account.balance": 6000}, balance=5000)


async def test_features_see_history_from_before_the_rule_existed(api):
    n = Night({"C-1": 100_000})
    check_ack(await api.post(n.start()))
    for i in range(3):
        check(await api.post(n.cashout("C-1", f"23:0{i}", 10)), "APPROVE", ["NONE"], [], [])
    check_ack(await api.post(n.rules_update("23:04", [rule("R-3", leaf("f.out_count_10m", "gte", 3), "HOLD",
                                                            "MULE_ACTIVITY")])))
    check(await api.post(n.cashout("C-1", "23:05", 10)), "HOLD", ["MULE_ACTIVITY"], ["R-3"],
          facts={"f.out_count_10m": 3})


async def test_events_of_a_frozen_account_are_history(api):
    """The ACCOUNT_FROZEN decline never reaches the rules, but it is a processed event."""
    n = Night({"C-1": 100_000, "C-2": 100_000},
              rules=[rule("R-F", leaf("event.amount", "eq", 13), "DECLINE", "ACCOUNT_TAKEOVER", freeze=True),
                     probe("f.senders_15m", "f.payers_60m")])
    check_ack(await api.post(n.start()))
    check(await api.post(n.transfer("C-1", "23:00", 13, to="X-9")), "DECLINE", ["ACCOUNT_TAKEOVER"], ["R-F"],
          [{"type": "FREEZE", "account_id": "A-1"}])
    check(await api.post(n.transfer("C-1", "23:20", 10, to="X-9")), "DECLINE", ["ACCOUNT_FROZEN"], [], [])
    check(await api.post(n.transfer("C-2", "23:30", 10, to="X-9")), "APPROVE",
          facts={"f.senders_15m": 2, "f.payers_60m": 1})  # A-1 at 23:20 + the current A-2; payers: A-1


async def test_history_is_per_night(api):
    n = Night({"C-1": 100_000}, rules=[probe("f.out_count_10m", "f.mins_since_out")])
    check_ack(await api.post(n.start()))
    await api.post(n.transfer("C-1", "23:00", 10))
    m = Night({"C-1": 100_000}, rules=[probe("f.out_count_10m", "f.mins_since_out")])
    check_ack(await api.post(m.start()))
    check(await api.post(m.transfer("C-1", "23:03", 10)), "APPROVE",
          facts={"f.out_count_10m": 0, "f.mins_since_out": None})


async def test_mins_since_rounds_down_and_ignores_other_customers(api):
    feats = ["f.mins_since_sim_swap", "f.mins_since_login", "f.mins_since_reset", "f.mins_since_device_change"]
    n = Night({"C-1": 100_000, "C-2": 100_000}, rules=[probe(*feats)])
    check_ack(await api.post(n.start()))
    for ev in (n.sim_swap("C-1", "23:00:00"), n.login("C-1", "23:00:01", success=True),
               n.password_reset("C-1", "23:00:02"), n.device_change("C-1", "23:00:03"),
               n.sim_swap("C-2", "23:30:00"), n.login("C-2", "23:30:01", success=True)):
        check_ack(await api.post(ev))
    check(await api.post(n.transfer("C-1", "23:59:59", 10)), "APPROVE", facts={
        "f.mins_since_sim_swap": 59, "f.mins_since_login": 59, "f.mins_since_reset": 59,
        "f.mins_since_device_change": 59})
    check(await api.post(n.transfer("C-1", "00:00:00", 10)), "APPROVE", facts={
        "f.mins_since_sim_swap": 60, "f.mins_since_login": 59, "f.mins_since_reset": 59,
        "f.mins_since_device_change": 59})


async def test_failed_logins_count_only_success_false(api):
    n = Night({"C-1": 100_000}, rules=[probe("f.failed_logins_20m", "f.mins_since_fail", "f.mins_since_login")])
    check_ack(await api.post(n.start()))
    for i, ok in enumerate([True, False, True, False, False]):
        check_ack(await api.post(n.login("C-1", f"23:0{i}", success=ok)))
    check(await api.post(n.transfer("C-1", "23:10", 10)), "APPROVE",
          facts={"f.failed_logins_20m": 3, "f.mins_since_fail": 6, "f.mins_since_login": 8})


async def test_window_crosses_midnight(api):
    n = Night({"C-1": 100_000}, rules=[probe("f.out_count_10m", "f.out_sum_15m")])
    check_ack(await api.post(n.start()))
    await api.post(n.card("C-1", "23:52", 5))
    await api.post(n.card("C-1", "23:59:59", 6))
    check(await api.post(n.card("C-1", "00:05", 7)), "APPROVE", facts={"f.out_count_10m": 1, "f.out_sum_15m": 11})
