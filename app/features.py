"""Fact values for one event: event fields, built-in facts and features (Rule Language §1.5–1.6)."""

from datetime import date, datetime
from functools import lru_cache
from typing import Any, Protocol

from app.keywords import BUILTINS, FEATURES, MONEY_OUT, Feature


class NightView(Protocol):
    available: dict[str, int]
    fraud_payees: set
    history: list[dict]


def get_path(obj: Any, path: str) -> Any:
    """Dotted lookup; None when absent. Arrays are not addressable."""
    for part in path.split("."):
        if not isinstance(obj, dict) or part not in obj:
            return None
        obj = obj[part]
    return obj


@lru_cache(maxsize=65536)
def ts_seconds(ts: str) -> int:
    return int(datetime.fromisoformat(ts).timestamp())


def _same(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def compute_fact(name: str, event: dict, night: NightView) -> Any:
    """Value of one fact for `event`; None means missing. `night.history` excludes `event`."""
    if name.startswith("event."):
        value = get_path(event, name[len("event."):])
        return None if isinstance(value, (dict, list)) else value
    if name in BUILTINS:
        return _builtin(name, event, night)
    feature = FEATURES.get(name)
    if feature is None:
        return None  # not in the keyword table: always missing
    return _feature(feature, event, night.history)


def _builtin(name: str, ev: dict, night: NightView) -> Any:
    kind = ev["type"]
    if name.startswith(("account.", "txn.")):
        if kind not in MONEY_OUT:
            return None
        if name == "account.balance":
            return night.available.get(ev["account_id"])
        if name == "txn.hour":
            return int(ev["ts"][11:13])  # ts is always +06:00, the Dhaka clock
        if name == "txn.geo_is_home":
            geo = ev.get("geo")
            return None if geo is None else geo == ev["customer"]["home_geo"]
        return ev["amount"] * 100 // max(1, ev["customer"]["avg_monthly_out"])

    if kind != "TRANSFER":
        return None
    payee = ev["counterparty"]
    first_seen = payee["first_seen"]
    if name == "counterparty.is_new":
        return first_seen is None
    if name == "counterparty.first_seen_days":
        if first_seen is None:
            return None
        return (date.fromisoformat(ev["ts"][:10]) - date.fromisoformat(first_seen)).days
    if name == "counterparty.confirmed_fraud":
        return payee["account_id"] in night.fraud_payees
    # counterparty.mins_since_beneficiary_add
    for past in reversed(night.history):
        if (
            past["type"] == "BENEFICIARY_ADD"
            and _same(get_path(past, "customer.id"), ev["customer"]["id"])
            and _same(get_path(past, "beneficiary.account_id"), payee["account_id"])
        ):
            return (ts_seconds(ev["ts"]) - ts_seconds(past["ts"])) // 60
    return None


def _feature(f: Feature, ev: dict, history: list[dict]) -> Any:
    key = get_path(ev, f.key)
    if key is None:
        return None  # the current event has no value at the feature's key

    def qualifies(e: dict) -> bool:
        return (
            e["type"] in f.types
            and _same(get_path(e, f.key), key)
            and (f.where is None or f.where(e))
        )

    now = ts_seconds(ev["ts"])
    if f.kind in ("latest", "mins_since"):
        for past in reversed(history):
            if qualifies(past):
                if f.kind == "latest":
                    return get_path(past, f.field)
                return (now - ts_seconds(past["ts"])) // 60
        return None

    start = now - f.window * 60
    items = [e for e in history if qualifies(e) and start <= ts_seconds(e["ts"]) <= now]
    if f.include_current and qualifies(ev):
        items.append(ev)

    if f.kind == "count":
        return len(items)
    values = [v for e in items if (v := get_path(e, f.field)) is not None]
    if f.kind == "distinct":
        return len({(type(v), v) for v in values})
    amounts = [v for v in values if type(v) is int]
    if f.kind == "sum":
        return sum(amounts)
    return max(amounts) if amounts else None  # max
