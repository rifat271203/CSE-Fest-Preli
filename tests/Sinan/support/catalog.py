"""English rule texts in the desk's conventions (Rule Language §1.7) and what they compile to.

Used two ways:
* the fake compiler maps these exact texts to their compiled rule (deterministic tests);
* ``pytest --llm`` asks the real compiler for each text and checks the result is
  equivalent (test_llm_compiler.py).

Entries marked `trap` are the ones a translator most often gets wrong.
"""

from __future__ import annotations

from support.factory import ALWAYS, all_, any_, compiled, leaf, not_

OUT4 = "(transfers, MFS cash-outs, card payments or bill payments)"

NIGHT0_R1_ATO02 = (
    "If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never "
    "paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already "
    "sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes "
    "before this one, then decline it as an account takeover, freeze the account, and don't check any further rules."
)
NIGHT0_R2_ATO02 = (
    "Decline it as an account takeover and freeze the account when three things come together: the customer's "
    "latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer has never paid before, "
    "and either the amount is at least 50000 Taka or this account already made at least 1 outgoing payment (a "
    "transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before this one. Once that matches, "
    "don't check any further rules."
)
NIGHT0_R2_ATO03 = (
    "If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was "
    "swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest."
)

_ATO02 = compiled(
    all_(
        leaf("f.mins_since_sim_swap", "lte", 60),
        leaf("counterparty.is_new", "eq", True),
        any_(leaf("event.amount", "gte", 50000), leaf("f.out_count_10m", "gte", 1)),
    ),
    "DECLINE", "ACCOUNT_TAKEOVER", freeze=True, stop=True,
)

# (name, text, compiled rule, trap?)
ENTRIES: list[tuple[str, str, dict, bool]] = [
    ("night0-R1-ATO-02", NIGHT0_R1_ATO02, _ATO02, False),
    ("night0-R2-ATO-02", NIGHT0_R2_ATO02, _ATO02, False),
    ("night0-R2-ATO-03", NIGHT0_R2_ATO03, compiled(
        all_(leaf("f.failed_logins_45m", "gte", 2), leaf("f.mins_since_sim_swap", "lte", 60)),
        "HOLD", "ACCOUNT_TAKEOVER"), False),
    ("card-burst", "If the same card has already been used for 3 or more card payments in the 10 minutes before "
     "this one, and the amount is more than 5000 Taka, hold it for the analysts as card testing, and keep "
     "checking the rest.",
     compiled(all_(leaf("f.card_count_10m", "gte", 3), leaf("event.amount", "gt", 5000)), "HOLD", "CARD_TESTING"),
     True),
    ("card-online-abroad", "Decline it as card testing and don't check any further rules when all of these are "
     "true: it's a card payment, the card was used online, and the merchant's country is none of these: \"BD\".",
     compiled(all_(leaf("event.type", "eq", "CARD_TXN"), leaf("event.entry_mode", "eq", "ONLINE"),
                   leaf("event.merchant.country", "not_in", ["BD"])), "DECLINE", "CARD_TESTING", stop=True), False),
    ("elderly-scam-memo", "If the customer is an elderly customer, and it's a transfer to a payee they have never "
     "paid before, and the memo contains any of these, ignoring case: \"lottery\", \"prize\", \"পুরস্কার\", then "
     "hold it for the analysts as a social engineering scam and keep checking the rest.",
     compiled(all_(leaf("event.customer.segment", "eq", "ELDERLY"), leaf("counterparty.is_new", "eq", True),
                   leaf("event.memo", "contains_any", ["lottery", "prize", "পুরস্কার"])),
              "HOLD", "SOCIAL_ENGINEERING_SCAM"), False),
    ("dormant", "Decline it as a dormant reactivation, freeze the account, and don't check any further rules if "
     "both of these hold: the customer was last active 180 days or more before tonight, and the amount is at "
     "least 90 percent of the customer's average monthly outgoing amount.",
     compiled(all_(leaf("event.customer.last_active_days", "gte", 180),
                   leaf("txn.amount_pct_of_monthly_avg", "gte", 90)),
              "DECLINE", "DORMANT_REACTIVATION", freeze=True, stop=True), False),
    ("mule-incl-current", "If 3 or more different accounts have sent transfers to this payee in the 60 minutes "
     "before this one, counting this transfer too, hold it for the analysts as mule activity and keep checking "
     "the rest.",
     compiled(leaf("f.senders_to_cp_60m", "gte", 3), "HOLD", "MULE_ACTIVITY"), True),
    ("mule-excl-current", "If 3 or more different accounts sent transfers to this payee in the 60 minutes before "
     "this one, not counting this transfer, hold it for the analysts as mule activity and keep checking the rest.",
     compiled(leaf("f.payers_60m", "gte", 3), "HOLD", "MULE_ACTIVITY"), True),
    ("undefined-risk-score", "If the customer's risk score is more than 80, decline it as an account takeover and "
     "don't check any further rules.",
     compiled(leaf("f.risk_score", "gt", 80), "DECLINE", "ACCOUNT_TAKEOVER", stop=True), True),
    ("undefined-window", "If the customer has failed to log in 2 or more times in the 50 minutes before this "
     "event, hold it for the analysts as an account takeover and keep checking the rest.",
     compiled(leaf("f.failed_logins_50m", "gte", 2), "HOLD", "ACCOUNT_TAKEOVER"), True),
    ("not-undefined-window", "If it is not the case that the customer has failed to log in 2 or more times in the "
     "50 minutes before this event, approve it with no fraud reason and keep checking the rest.",
     compiled(not_(leaf("f.failed_logins_50m", "gte", 2)), "APPROVE", "NONE"), True),
    ("bool-vs-number", "If whether the payee is new equals the number 1, decline it as mule activity and don't "
     "check any further rules.",
     compiled(leaf("counterparty.is_new", "eq", 1), "DECLINE", "MULE_ACTIVITY", stop=True), True),
    ("string-number", "If the memo is equal to the string \"7000\", hold it for the analysts as a social "
     "engineering scam and keep checking the rest.",
     compiled(leaf("event.memo", "eq", "7000"), "HOLD", "SOCIAL_ENGINEERING_SCAM"), True),
    ("memo-missing", "If the memo is missing or null and the amount is 20000 Taka or more, hold it for the "
     "analysts with no fraud reason and keep checking the rest.",
     compiled(all_(leaf("event.memo", "is_missing"), leaf("event.amount", "gte", 20000)), "HOLD", "NONE"), False),
    ("rtgs-out-sum", "Decline it as an account takeover and keep checking the rest when both of these hold: it was "
     f"sent by RTGS, and the account's outgoing payments {OUT4} in the 30 minutes before this one add up to "
     "50000 Taka or more.",
     compiled(all_(leaf("event.rail", "eq", "RTGS"), leaf("f.out_sum_30m", "gte", 50000)),
              "DECLINE", "ACCOUNT_TAKEOVER"), True),
    ("aged-new-payee", "If the customer is aged 60 or more and they first paid this payee less than 2 days ago, "
     "hold it for the analysts as a social engineering scam and keep checking the rest.",
     compiled(all_(leaf("event.customer.age_band", "eq", "60+"), leaf("counterparty.first_seen_days", "lt", 2)),
              "HOLD", "SOCIAL_ENGINEERING_SCAM"), False),
    ("empty-in", "If the merchant's category is one of an empty list of values, which is never true, decline it as "
     "card testing and don't check any further rules.",
     compiled(leaf("event.merchant.category", "in", []), "DECLINE", "CARD_TESTING", stop=True), True),
    ("empty-all", "If all of an empty list of conditions are met, which is always true, approve it with no fraud "
     "reason and keep checking the rest.",
     compiled(ALWAYS, "APPROVE", "NONE"), True),
    ("negative-number", "If the customer's average monthly outgoing amount is more than -5 Taka, approve it with "
     "no fraud reason and keep checking the rest.",
     compiled(leaf("event.customer.avg_monthly_out", "gt", -5), "APPROVE", "NONE"), False),
    ("away-from-home", "If whether this payment was made in exactly the customer's usual city or district is "
     "false, and the amount is more than 10000 Taka, hold it for the analysts as an account takeover and keep "
     "checking the rest.",
     compiled(all_(leaf("txn.geo_is_home", "eq", False), leaf("event.amount", "gt", 10000)),
              "HOLD", "ACCOUNT_TAKEOVER"), False),
    ("beneficiary-reset", "Decline it as an account takeover, freeze the account, and don't check any further "
     "rules when both of these hold: this customer last added this payee as a beneficiary 30 minutes ago or "
     "less, and the customer's password was last reset 60 minutes ago or less.",
     compiled(all_(leaf("counterparty.mins_since_beneficiary_add", "lte", 30), leaf("f.mins_since_reset", "lte", 60)),
              "DECLINE", "ACCOUNT_TAKEOVER", freeze=True, stop=True), False),
    ("reset-method-login", "If the customer's latest password reset was done by \"CALL_CENTER\" and the customer's "
     "latest successful login was 10 minutes ago or less, hold it for the analysts as an account takeover and "
     "keep checking the rest.",
     compiled(all_(leaf("f.last_reset_method", "eq", "CALL_CENTER"), leaf("f.mins_since_login", "lte", 10)),
              "HOLD", "ACCOUNT_TAKEOVER"), False),
    ("confirmed-fraud", "Decline it as mule activity and don't check any further rules if the bank's analysts have "
     "confirmed this payee as a fraudster.",
     compiled(leaf("counterparty.confirmed_fraud", "eq", True), "DECLINE", "MULE_ACTIVITY", stop=True), False),
    ("agents", "If this account's MFS cash-outs in the 90 minutes before this one, counting this one, were paid "
     "out by 3 or more different agents, hold it for the analysts as mule activity and keep checking the rest.",
     compiled(leaf("f.agents_90m", "gte", 3), "HOLD", "MULE_ACTIVITY"), False),
    ("device-people", "If 2 or more different customers have used this device for logins or transfers in the 60 "
     "minutes before this event, hold it for the analysts as an account takeover and keep checking the rest.",
     compiled(leaf("f.dev_people_60m", "gte", 2), "HOLD", "ACCOUNT_TAKEOVER"), False),
    ("small-cards", "If the same card made 2 or more card payments of 100 Taka or less in the 10 minutes before "
     "this one, decline it as card testing, freeze the account, and don't check any further rules.",
     compiled(leaf("f.small_card_10m", "gte", 2), "DECLINE", "CARD_TESTING", freeze=True, stop=True), True),
    ("nested-either", "Hold it for the analysts as a social engineering scam and keep checking the rest when "
     "either of these is true: both the customer is an elderly customer and the amount is more than 30000 Taka, "
     "or it is not the case that the transfer was sent by one of these rails: NPSB, INTERNAL.",
     compiled(any_(all_(leaf("event.customer.segment", "eq", "ELDERLY"), leaf("event.amount", "gt", 30000)),
                   not_(leaf("event.rail", "in", ["NPSB", "INTERNAL"]))),
              "HOLD", "SOCIAL_ENGINEERING_SCAM"), False),
    ("night-hours", "If both the hour a clock in Dhaka showed when this payment happened is at least 1 and that "
     "hour is less than 5, hold it for the analysts as a dormant reactivation and keep checking the rest.",
     compiled(all_(leaf("txn.hour", "gte", 1), leaf("txn.hour", "lt", 5)), "HOLD", "DORMANT_REACTIVATION"), False),
    ("student-out-60", f"If the customer is a student and the account made 4 or more outgoing payments {OUT4} in "
     "the 60 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.",
     compiled(all_(leaf("event.customer.segment", "eq", "STUDENT"), leaf("f.out_cnt_60m", "gte", 4)),
              "HOLD", "MULE_ACTIVITY"), True),
    ("undefined-out-45", f"If the account made 2 or more outgoing payments {OUT4} in the 45 minutes before this "
     "one, decline it as an account takeover and don't check any further rules.",
     compiled(leaf("f.out_count_45m", "gte", 2), "DECLINE", "ACCOUNT_TAKEOVER", stop=True), True),
    ("gambling-pos", "If the merchant sells \"GAMBLING\" and the card was used at a point of sale, decline it as "
     "card testing and keep checking the rest.",
     compiled(all_(leaf("event.merchant.category", "eq", "GAMBLING"), leaf("event.entry_mode", "eq", "POS")),
              "DECLINE", "CARD_TESTING"), False),
    ("new-device", "If the device after the customer's latest device change is \"D-ff02\", hold it for the "
     "analysts as an account takeover and keep checking the rest.",
     compiled(leaf("f.new_device", "eq", "D-ff02"), "HOLD", "ACCOUNT_TAKEOVER"), False),
    ("bangla-memo", "If the memo contains any of these, ignoring case: \"বিনিয়োগ\", \"invest\", \"bonus\", hold it "
     "for the analysts as a social engineering scam and keep checking the rest.",
     compiled(leaf("event.memo", "contains_any", ["বিনিয়োগ", "invest", "bonus"]), "HOLD", "SOCIAL_ENGINEERING_SCAM"),
     False),
    ("last-memo-missing", "If the memo of this account's latest earlier transfer is missing or null and the amount "
     "is 10000 Taka or more, hold it for the analysts with no fraud reason and keep checking the rest.",
     compiled(all_(leaf("f.last_memo", "is_missing"), leaf("event.amount", "gte", 10000)), "HOLD", "NONE"), False),
    ("sum-incl-current", f"If the account's outgoing payments {OUT4} in the 30 minutes before this one, counting "
     "this one too, add up to more than 100000 Taka, decline it as mule activity and keep checking the rest.",
     compiled(leaf("f.out_sum_30m_inc", "gt", 100000), "DECLINE", "MULE_ACTIVITY"), True),
]

_BY_TEXT = {text: rule for _, text, rule, _ in ENTRIES}


def lookup(text: str) -> dict | None:
    return _BY_TEXT.get(text)
