from factory import FakeNight, event, transfer

from app.features import compute_fact


def fact(name, ev, history=(), **night):
    return compute_fact(name, ev, FakeNight(history, **night))


def test_window_includes_both_ends() -> None:
    history = [transfer(2, 9, 100), transfer(3, 10, 100), transfer(4, 20, 100)]
    now = transfer(5, 20, 100)
    # [t-10, t] = [10, 20]: minutes 10 and 20 count, 9 doesn't.
    assert fact("f.out_count_10m", now, history) == 2


def test_include_current_only_where_defined() -> None:
    history = [transfer(2, 5, 300)]
    now = transfer(3, 10, 700)
    assert fact("f.out_sum_30m", now, history) == 300
    assert fact("f.out_sum_30m_inc", now, history) == 1000


def test_empty_values() -> None:
    now = transfer(2, 10, 700)
    assert fact("f.out_count_10m", now) == 0
    assert fact("f.tr_max_60m", now) is None
    assert fact("f.mins_since_sim_swap", now) is None


def test_missing_key_on_current_event() -> None:
    card = event(2, "CARD_TXN", 1, account_id="A-1", amount=50, card_id="K-1",
                 merchant={"id": "M", "category": "GROCERY", "country": "BD"}, entry_mode="POS")
    assert fact("f.dev_fail_30m", card) is None  # a card payment has no device_id


def test_failed_logins_by_customer_and_device() -> None:
    def login(seq, minute, ok, device="D-1"):
        return event(seq, "LOGIN", minute, device_id=device, geo="Dhaka", success=ok)

    history = [login(2, 0, False), login(3, 5, True), login(4, 8, False, "D-2")]
    now = transfer(5, 30, 100)
    assert fact("f.failed_logins_30m", now, history) == 2
    assert fact("f.dev_fail_30m", now, history) == 1
    assert fact("f.mins_since_fail", now, history) == 22
    assert fact("f.mins_since_login", now, history) == 25
    assert fact("f.devices_60m", now, history) == 2


def test_minutes_round_down() -> None:
    swap = event(2, "SIM_SWAP", 0)
    now = transfer(3, 1.9, 100)
    assert fact("f.mins_since_sim_swap", now, [swap]) == 1


def test_distinct_senders_include_current() -> None:
    history = [transfer(2, 0, 10, account="A-2"), transfer(3, 1, 10, account="A-2"), transfer(4, 2, 10, account="A-3")]
    now = transfer(5, 3, 10)
    assert fact("f.cp_senders_30m", now, history) == 3
    assert fact("f.payers_60m", now, history) == 2


def test_latest_memo_does_not_skip_to_older() -> None:
    history = [transfer(2, 0, 10, memo="rent"), transfer(3, 1, 10)]
    assert fact("f.last_memo", transfer(4, 2, 10), history) is None


def test_builtins() -> None:
    now = transfer(2, 0, 4999, first_seen="2026-12-01", geo="Rajshahi")
    assert fact("txn.amount_pct_of_monthly_avg", now) == 16  # floor(4999*100/30000)
    assert fact("txn.hour", now) == 22
    assert fact("txn.geo_is_home", now) is True
    assert fact("counterparty.is_new", now) is False
    assert fact("counterparty.first_seen_days", now) == 9
    assert fact("account.balance", now, available={"A-1": 1234}) == 1234
    assert fact("counterparty.confirmed_fraud", now, fraud={"X-9"}) is True
    add = event(1, "BENEFICIARY_ADD", -7.5, beneficiary={"account_id": "X-9", "bank": "B", "name": "N"})
    assert fact("counterparty.mins_since_beneficiary_add", now, [add]) == 7


def test_event_fields_and_unknown_names() -> None:
    now = transfer(2, 0, 10, memo="")
    assert fact("event.memo", now) == ""
    assert fact("event.counterparty.first_seen", now) is None
    assert fact("event.customer", now) == now["customer"]  # present object, not missing (§1.5)
    assert fact("f.risk_score", now) is None
