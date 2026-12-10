import pytest
from factory import event, start, transfer

pytestmark = pytest.mark.anyio


async def post(client, body):
    if isinstance(body, bytes):
        response = await client.post("decide", content=body)
    else:
        response = await client.post("decide", json=body)
    return response.status_code, response.json()


def err(code, status=400):
    return status, {"error": code}


@pytest.mark.parametrize("raw", [b"{", b"", b"[]", b'"text"', b"\xff", b"[" * 100000, b'{"seq": NaN}'])
async def test_malformed_json(client, raw) -> None:
    assert await post(client, raw) == err("MALFORMED_JSON")


def without(d: dict, key: str) -> dict:
    return {k: v for k, v in d.items() if k != key}


@pytest.mark.parametrize("field", ["session_id", "seq", "type", "ts", "received_at"])
async def test_envelope_missing_or_null(client, field) -> None:
    ev = event(2, "SESSION_END", 1)
    assert await post(client, without(ev, field)) == err("MISSING_FIELD")
    assert await post(client, {**ev, field: None}) == err("MISSING_FIELD")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("seq", "2"), ("seq", True), ("seq", 0), ("seq", 2.0), ("session_id", 7), ("type", 3),
        ("ts", "2026-12-10 22:01:00+06:00"), ("ts", "2026-12-10T22:01:00Z"),
        ("ts", "2026-12-10T22:01:00.5+06:00"), ("ts", "2026-02-30T22:01:00+06:00"),
        ("received_at", "2026-12-10T21:00:00+06:00"),  # earlier than ts
    ],
)
async def test_envelope_invalid(client, field, value) -> None:
    assert await post(client, {**event(2, "SESSION_END", 1), field: value}) == err("INVALID_FIELD")


async def test_unknown_type_and_session(client) -> None:
    assert await post(client, {**event(2, "SESSION_END", 1), "type": "REFUND"}) == err("UNKNOWN_TYPE")
    assert await post(client, event(2, "SESSION_END", 1)) == err("UNKNOWN_SESSION")


@pytest.mark.parametrize("amount", [0, -5, 1.5, True, "100"])
async def test_bad_amount(client, amount) -> None:
    await post(client, start())
    assert await post(client, transfer(2, 1, amount)) == err("INVALID_FIELD")


async def test_type_fields(client) -> None:
    assert (await post(client, start()))[0] == 200
    tr = transfer(2, 1, 100)
    assert await post(client, {**tr, "rail": "SWIFT"}) == err("INVALID_FIELD")
    assert await post(client, {**tr, "customer": {**tr["customer"], "segment": "VIP"}}) == err("INVALID_FIELD")
    assert await post(client, {**tr, "customer": without(tr["customer"], "home_geo")}) == err("MISSING_FIELD")
    no_first_seen = {**tr, "counterparty": without(tr["counterparty"], "first_seen")}
    assert await post(client, no_first_seen) == err("MISSING_FIELD")
    bad_date = {**tr, "counterparty": {**tr["counterparty"], "first_seen": "yesterday"}}
    assert await post(client, bad_date) == err("INVALID_FIELD")
    assert await post(client, {**tr, "memo": 5}) == err("INVALID_FIELD")
    assert await post(client, without(tr, "geo")) == err("MISSING_FIELD")
    # memo absent and memo null are both fine, and unknown extra fields are ignored
    status, body = await post(client, {**tr, "memo": None, "extra": {"x": 1}})
    assert (status, body["decision"]) == (200, "APPROVE")


async def test_unknown_accounts(client) -> None:
    await post(client, start())
    assert await post(client, transfer(2, 1, 100, account="A-404")) == err("UNKNOWN_ACCOUNT")
    internal = transfer(2, 1, 100, payee="A-404", rail="INTERNAL")
    assert await post(client, internal) == err("UNKNOWN_ACCOUNT")


async def test_invalid_event_does_not_take_its_turn(client) -> None:
    await post(client, start())
    assert await post(client, transfer(2, 1, -1)) == err("INVALID_FIELD")
    status, body = await post(client, transfer(2, 1, 100))
    assert (status, body["balance_after"]) == (200, 99900)


async def test_session_start_config_checked(client) -> None:
    ev = start()
    ev["config"] = without(ev["config"], "accounts")
    assert await post(client, ev) == err("MISSING_FIELD")
    assert await post(client, event(2, "SESSION_END", 1)) == err("UNKNOWN_SESSION")  # nothing stored
