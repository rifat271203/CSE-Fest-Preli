"""Rule AST -> the desk's English (Rule Language 1.7), in several wordings. Also registers the meaning
of every text it speaks, so the oracle never has to parse English."""
import random

from .engine import TEXTS
from .keywords import FEATURES

# ---------- AST ----------
def L(fact, op, value=None): return {"fact": fact, "op": op, "value": value}
def A(*c): return {"all": list(c)}
def O(*c): return {"any": list(c)}
def N(c): return {"not": c}


# ---------- noun phrases ----------
FOUR = "(transfers, MFS cash-outs, card payments or bill payments)"
OPS = f"outgoing payments {FOUR}"

PHRASES = {
    "event.type": ["the event type"],
    "event.amount": ["the amount", "the amount in Taka", "this payment's amount"],
    "event.account_id": ["the customer's own account"],
    "event.customer.id": ["the customer's identifier"],
    "event.customer.segment": ["the customer's segment", "the segment the customer belongs to"],
    "event.customer.age_band": ["the customer's age band"],
    "event.customer.account_age_days": ["the number of days since the customer's account was opened", "the customer's account age in days"],
    "event.customer.last_active_days": ["the number of days since the customer was last active before tonight"],
    "event.customer.avg_monthly_out": ["the customer's average monthly outgoing amount", "what the customer sends out in an average month, in Taka,"],
    "event.customer.home_geo": ["the customer's usual city or district"],
    "event.geo": ["the place where this event was made", "the city or district this event was made from"],
    "event.device_id": ["the device used for this event"],
    "event.rail": ["the transfer rail", "the rail the transfer was sent over"],
    "event.memo": ["the memo the customer wrote on this payment", "the customer's free-text memo on this event"],
    "event.counterparty.account_id": ["the payee's account"],
    "event.counterparty.bank": ["the payee's bank"],
    "event.counterparty.name": ["the payee's name"],
    "event.counterparty.first_seen": ["the date this customer first paid this payee"],
    "event.agent_id": ["the MFS agent who paid the cash out"],
    "event.card_id": ["the card used"],
    "event.merchant.id": ["the merchant's identifier"],
    "event.merchant.category": ["what the merchant sells", "the merchant's category"],
    "event.merchant.country": ["the merchant's country", "the country the merchant is in"],
    "event.entry_mode": ["how the card was used", "the card's entry mode"],
    "event.biller_category": ["the kind of bill", "the bill's category"],
    "account.balance": ["what the customer could still spend from the account just before this event", "the available balance on the account just before this payment"],
    "txn.hour": ["the hour a clock in Dhaka showed when this event happened", "the Dhaka clock hour of this payment, 0 to 23,"],
    "txn.geo_is_home": ["whether this payment was made exactly in the customer's usual city or district"],
    "txn.amount_pct_of_monthly_avg": ["the amount as a whole percentage of the customer's average monthly outgoing amount", "this payment's size as a percentage of what the customer sends out in an average month"],
    "counterparty.is_new": ["whether this is a transfer to a payee the customer has never paid before"],
    "counterparty.first_seen_days": ["how many days ago, on a Dhaka calendar, the customer first paid this payee", "the number of calendar days in Dhaka since the customer first paid this payee"],
    "counterparty.confirmed_fraud": ["whether the bank's analysts have confirmed this payee as a fraudster"],
    "counterparty.mins_since_beneficiary_add": ["the number of minutes since this customer last added this payee as a beneficiary", "how many full minutes have passed since the customer last saved this payee as a beneficiary"],
    "f.agents_90m": ["the number of different MFS agents that paid cash out of the same account in the 90 minutes before this event, counting this one too"],
    "f.bills_20m": ["the number of bill payments from the same account in the 20 minutes before this one", "how many bill payments this account made in the 20 minutes before this event"],
    "f.card_max_120m": ["the largest card payment on the same card in the 120 minutes before this event, counting this one too"],
    "f.card_max_30m": ["the largest card payment on the same card in the 30 minutes before this event, not counting this one"],
    "f.cash_count_60m": ["the number of MFS cash-outs by the same customer in the 60 minutes before this one", "how many MFS cash-outs this customer made in the 60 minutes before this event"],
    "f.cash_max_45m": ["the largest MFS cash-out from the same account in the 45 minutes before this event"],
    "f.cashouts_10m": ["the number of MFS cash-outs from the same account in the 10 minutes before this one"],
    "f.cp_senders_30m": ["the number of different accounts that sent transfers to the same payee account in the 30 minutes before this event, counting this one too"],
    "f.cust_amt_60m": ["the total amount of the transfers or logins by the same customer in the 60 minutes before this event"],
    "f.dev_big_60m": ["the number of transfers or MFS cash-outs of at least 10000 Taka made from the same device in the 60 minutes before this event"],
    "f.dev_fail_30m": ["the number of failed logins on the same device in the 30 minutes before this event", "how many times a login failed on this same device in the 30 minutes before this event"],
    "f.dev_people_60m": ["the number of different customers who logged in or made transfers on the same device in the 60 minutes before this event"],
    "f.devices_60m": ["the number of different devices the same customer logged in from in the 60 minutes before this event"],
    "f.last_memo": ["the memo on the latest earlier transfer from the same account"],
    "f.last_out_memo": ["the memo on the latest earlier transfer or MFS cash-out from the same account"],
    "f.last_reset_method": ["the method of the customer's latest password reset", "how the customer's password was last reset tonight"],
    "f.mins_since_device_change": ["the number of minutes since the customer's latest device change"],
    "f.mins_since_fail": ["the number of minutes since the customer's latest failed login"],
    "f.mins_since_login": ["the number of minutes since the customer's latest successful login"],
    "f.mins_since_out": [f"the number of minutes since the latest outgoing payment (transfer, MFS cash-out, card payment or bill payment) from the same account"],
    "f.mins_since_reset": ["the number of minutes since the customer's latest password reset"],
    "f.mins_since_sim_swap": ["the number of minutes since the customer's latest SIM swap", "how many minutes ago the customer's SIM was last swapped"],
    "f.new_device": ["the new device from the customer's latest device change"],
    "f.out_new_sum_90m": ["the total amount of transfers from the same account to payees the customer had never paid before, in the 90 minutes before this event, not counting this one"],
    "f.out_sum_30m_inc": [f"the total amount of {OPS} from the same account in the 30 minutes before this event, counting this one too"],
    "f.payers_60m": ["the number of different accounts that sent transfers to the same payee account in the 60 minutes before this event, not counting this one"],
    "f.senders_15m": ["the number of different accounts that sent transfers to the same payee account in the 15 minutes before this event, counting this one too"],
    "f.senders_to_cp_60m": ["the number of different accounts that sent transfers to the same payee account in the 60 minutes before this event, counting this one too"],
    "f.small_card_10m": ["the number of card payments of no more than 100 Taka on the same card in the 10 minutes before this one"],
    "f.tr_max_60m": ["the largest transfer from the same account in the 60 minutes before this event"],
}
for k, w in (("card_30m", 30), ("card_cnt_5m", 5), ("card_count_10m", 10), ("card_txn_15m", 15)):
    PHRASES["f." + k] = [f"the number of card payments on the same card in the {w} minutes before this one",
                         f"how many times this card was used to pay in the {w} minutes before this event"]
for k, w in [("failed_25m", 25)] + [(f"failed_logins_{w}m", w) for w in (20, 30, 45, 60)]:
    PHRASES["f." + k] = [f"the number of failed logins by the same customer in the {w} minutes before this event",
                         f"how many times the customer failed to log in during the {w} minutes before this event"]
for k, w in [("out_cnt_60m", 60)] + [(f"out_count_{w}m", w) for w in (10, 15, 20, 25, 30)]:
    PHRASES["f." + k] = [f"the number of {OPS} from the same account in the {w} minutes before this one",
                         f"how many {OPS} this account made in the {w} minutes before this event"]
for w in (15, 30, 60, 90):
    PHRASES[f"f.out_sum_{w}m"] = [f"the total amount of {OPS} from the same account in the {w} minutes before this event, not counting this one",
                                  f"the Taka total of earlier {OPS} from this account in the {w} minutes before this one"]
assert not [f for f in FEATURES if f not in PHRASES]

# Things the keyword table does not define: the desk may say them, and they read as missing.
UNKNOWN = {
    "?risk": "the customer's risk score",
    "?out45": f"the number of {OPS} from the same account in the 45 minutes before this one",
    "?fail90": "the number of failed logins by the same customer in the 90 minutes before this event",
    "?sum10": f"the total amount of {OPS} from the same account in the 10 minutes before this event",
    "?ip": "the reputation score of the customer's IP address",
    "?card45": "the number of card payments on the same card in the 45 minutes before this one",
}
PHRASES.update({k: [v] for k, v in UNKNOWN.items()})

EVENT_PLAIN = {"TRANSFER": "a transfer", "MFS_CASHOUT": "an MFS cash-out", "CARD_TXN": "a card payment", "BILL_PAY": "a bill payment"}
SEG_PLAIN = {"STUDENT": "a student", "SALARIED": "a salaried customer", "BUSINESS": "a business customer",
             "ELDERLY": "an elderly customer", "EXPAT_FAMILY": "from an expat family", "GENERAL": "a general customer"}


def q(v):
    if isinstance(v, bool): return "true" if v else "false"
    if isinstance(v, str): return f'"{v}"'
    return str(v)


def fact_type(f):
    if f.startswith("?") : return "num"
    if f in ("txn.geo_is_home", "counterparty.is_new", "counterparty.confirmed_fraud"): return "bool"
    if f.startswith("event.") and f.rsplit(".", 1)[1] not in ("amount", "account_age_days", "last_active_days", "avg_monthly_out"):
        return "str"
    if f in ("f.last_memo", "f.last_out_memo", "f.last_reset_method", "f.new_device"): return "str"
    return "num"


def val(f, v):
    t = "bool" if isinstance(v, bool) else "str" if isinstance(v, str) else "num"
    if t == fact_type(f):
        return q(v)
    return {"num": "the number ", "str": "the string ", "bool": "the boolean "}[t] + q(v)


IDIOMS = {  # (fact, op) -> natural wordings; {v} is the value
    ("event.amount", "gte"): ["the amount is {v} Taka or more", "the amount is at least {v} Taka", "they are moving {v} Taka or more"],
    ("event.amount", "lte"): ["the amount is {v} Taka or less", "the amount is no more than {v} Taka"],
    ("f.mins_since_sim_swap", "lte"): ["the customer's SIM was swapped {v} minutes ago or less", "the customer's latest SIM swap was no more than {v} minutes ago"],
    ("f.mins_since_device_change", "lte"): ["the customer's latest device change was {v} minutes ago or less"],
    ("f.mins_since_reset", "lte"): ["the customer's password was last reset {v} minutes ago or less"],
    ("f.mins_since_login", "gt"): ["the customer's latest successful login was more than {v} minutes ago"],
    ("f.failed_logins_45m", "gte"): ["the customer has failed to log in {v} or more times in the 45 minutes before this event"],
    ("f.out_count_10m", "gte"): [f"the account has already sent {{v}} or more {OPS} in the 10 minutes before this one",
                                 "this account already made at least {v} outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one"],
    ("event.customer.last_active_days", "gte"): ["the customer was last active {v} or more days before tonight"],
}


def leaf_text(c, r):
    f, op, v = c["fact"], c["op"], c.get("value")
    if (f, op) in IDIOMS and fact_type(f) == "num" and type(v) is int and r.random() < .6:
        return r.choice(IDIOMS[f, op]).format(v=v)
    if op == "eq":
        if f == "event.type" and v in EVENT_PLAIN: return f"it's {EVENT_PLAIN[v]}"
        if f == "event.customer.segment" and v in SEG_PLAIN and r.random() < .6: return f"the customer is {SEG_PLAIN[v]}"
        if f == "event.rail" and r.random() < .6: return f"it was sent by {v}"
        if f == "event.customer.age_band" and v == "60+" and r.random() < .6: return "the customer is aged 60 or more"
        if f == "event.entry_mode" and r.random() < .6: return "the card was used online" if v == "ONLINE" else "the card was used at a point of sale"
        if f == "counterparty.is_new" and v is True: return r.choice(["it's a transfer to a payee the customer has never paid before", "it's a transfer to a payee who is new to this customer"])
        if f == "counterparty.confirmed_fraud" and v is True: return "the bank's analysts have confirmed this payee as a fraudster"
        if f == "txn.geo_is_home" and v is True: return "the payment was made exactly in the customer's usual city or district"
    s = r.choice(PHRASES[f])
    x = None if isinstance(v, list) or v is None else val(f, v)
    if op == "eq": return f"{s} " + r.choice([f"is equal to {x}", f"is exactly {x}", f"equals {x}"])
    if op == "neq": return f"{s} " + r.choice([f"is not equal to {x}", f"is something other than {x}"])
    if op == "gte": return f"{s} is " + (r.choice([f"{x} or more", f"at least {x}"]))
    if op == "lte": return f"{s} is " + (r.choice([f"{x} or less", f"no more than {x}"]))
    if op == "gt": return f"{s} is more than {x}"
    if op == "lt": return f"{s} is less than {x}"
    if op == "is_missing": return f"{s} is missing or null"
    xs = ", ".join(val(f, i) for i in v)
    if op == "in": return f"{s} is one of these: {xs}" if v else f"{s} is one of an empty list of values, which is never true"
    if op == "not_in": return f"{s} is none of these: {xs}" if v else f"{s} is none of an empty list of values, which is always true for a value that is present"
    if op == "contains_any": return f"{s} contains any of these, ignoring case: {xs}" if v else f"{s} contains any of an empty list of words, which is never true"
    raise ValueError(op)


def cond_text(c, r):
    if "not" in c:
        return f"it is not the case that {cond_text(c['not'], r)}"
    if "all" in c or "any" in c:
        isall = "all" in c
        kids = c["all"] if isall else c["any"]
        if not kids:
            return "all of an empty list of conditions are met, which is always true" if isall else "any one of an empty list of conditions is met, which is never true"
        t = [cond_text(k, r) for k in kids]
        if len(t) == 1:
            return (f"all of these are true (there is only one): {t[0]}" if isall else f"any one of these is true (there is only one): {t[0]}")
        nested = any(("all" in k or "any" in k or "not" in k) for k in kids)
        if len(t) == 2 and not (nested and r.random() < .5):
            return f"both {t[0]}, and {t[1]}" if isall else f"either {t[0]}, or {t[1]}"
        parts = "; ".join(f"({i}) {x}" for i, x in enumerate(t, 1))
        return (f"all of these are true: [{parts}]" if isall else f"any one of these is true: [{parts}]")
    return leaf_text(c, r)


REASON_TEXT = {"ACCOUNT_TAKEOVER": "as an account takeover", "MULE_ACTIVITY": "as mule activity",
               "SOCIAL_ENGINEERING_SCAM": "as a social engineering scam", "CARD_TESTING": "as card testing",
               "DORMANT_REACTIVATION": "as a dormant reactivation", "NONE": "with no fraud reason"}


def rule(id, priority, cond, decision, reason="NONE", freeze=False, stop=False, enabled=True, rng=None, text=None):
    """Build the JSON rule the server receives, and remember what its text means."""
    r = rng or random.Random(f"{id}{priority}{cond}")
    cond = cond
    if text is None:
        ct = cond_text(cond, r)
        d = {"APPROVE": "approve it", "HOLD": r.choice(["hold it for the analysts", "hold it"]), "DECLINE": "decline it"}[decision]
        out = f"{d} {REASON_TEXT[reason]}"
        fz = "freeze the account" if freeze else ""
        st = "don't check any further rules" if stop else "keep checking the rest"
        form = r.randrange(4)
        cap = lambda s: s[0].upper() + s[1:]
        if form == 0:
            text = f"If {ct}, then {out}{', ' + fz if fz else ''}, and {st}."
        elif form == 1:
            text = f"{cap(out)}{' and ' + fz if fz else ''} when {ct}. Once that matches, {st}."
        elif form == 2:
            text = f"Whenever {ct}: {out}{', ' + fz if fz else ''} and {st}."
        else:
            text = f"Look for this: {ct}. When you find it, {out}{' and ' + fz if fz else ''}, and {st}."
    then = {"decision": decision, "reason": reason, "freeze": freeze}
    meaning = {"when": cond, "then": then, "stop": stop}
    if text in TEXTS and TEXTS[text] != meaning:
        raise AssertionError(f"one text, two meanings: {text}")
    TEXTS[text] = meaning
    return {"id": id, "priority": priority, "enabled": enabled, "text": text}


def ruleset(*rules, default=("APPROVE", "NONE"), version="R-1"):
    return {"version": version, "default": {"decision": default[0], "reason": default[1]}, "rules": list(rules)}


# ---------- the two texts of Night 0, transcribed by hand from Rule Language 1.7 ----------
def register_night0():
    ato2 = A(L("f.mins_since_sim_swap", "lte", 60), L("counterparty.is_new", "eq", True),
             O(L("event.amount", "gte", 50000), L("f.out_count_10m", "gte", 1)))
    for t in ("If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and don't check any further rules.",
              "Decline it as an account takeover and freeze the account when three things come together: the customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer has never paid before, and either the amount is at least 50000 Taka or this account already made at least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before this one. Once that matches, don't check any further rules."):
        rule("R-ATO-02", 10, ato2, "DECLINE", "ACCOUNT_TAKEOVER", True, True, text=t)
    rule("R-ATO-03", 20, A(L("f.failed_logins_45m", "gte", 2), L("f.mins_since_sim_swap", "lte", 60)), "HOLD", "ACCOUNT_TAKEOVER",
         text="If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.")


register_night0()
