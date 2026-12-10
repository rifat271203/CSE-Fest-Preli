# Parser attack catalog (auto-generated from cases.json)

| category | cases | manual |
|---|---|---|
| anchor | 3 | 0 |
| robustness | 2 | 0 |
| op | 22 | 0 |
| empty | 6 | 1 |
| not | 6 | 0 |
| grouping | 9 | 2 |
| outcome | 18 | 2 |
| types | 18 | 1 |
| enum-words | 18 | 3 |
| undefined | 10 | 2 |
| kw-event | 56 | 0 |
| kw-builtin | 16 | 0 |
| kw-feature | 88 | 1 |
| disabled | 2 | 0 |
| **total** | **274** | 12 |

Plus 3 ruleset/facts_read cases, 8 API/speed checks, 8 robustness checks.

## anchor (3)
- `ANCHOR-1`: If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and don't check any further rules.
  → when `{"all": [{"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}, {"fact": "counterparty.is_new", "op": "eq", "value": true}, {"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "f.out_count_10m", "op": "gte", "value": 1}]}]}` · DECLINE/ACCOUNT_TAKEOVER +freeze · stop=True
- `ANCHOR-2`: Decline it as an account takeover and freeze the account when three things come together: the customer's latest SIM swap was 60 minutes ago or less, it's a transfer to a payee this customer has never paid before, and either the amount is at least 50000 Taka or this account already made at least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill payment) in the 10 minutes before this one. Once that matches, don't check any further rules.
  → when `{"all": [{"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}, {"fact": "counterparty.is_new", "op": "eq", "value": true}, {"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "f.out_count_10m", "op": "gte", "value": 1}]}]}` · DECLINE/ACCOUNT_TAKEOVER +freeze · stop=True
- `ANCHOR-3`: If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.
  → when `{"all": [{"fact": "f.failed_logins_45m", "op": "gte", "value": 2}, {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}]}` · HOLD/ACCOUNT_TAKEOVER · stop=False

## robustness (2)
- `ANCHOR-4-PDFWRAP`: If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have
      never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already
      sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes
      before this one, then decline it as an account takeover, freeze the account, and don’t check any further rules.
  → when `{"all": [{"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}, {"fact": "counterparty.is_new", "op": "eq", "value": true}, {"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "f.out_count_10m", "op": "gte", "value": 1}]}]}` · DECLINE/ACCOUNT_TAKEOVER +freeze · stop=True
- `ANCHOR-5-SPACES`:   If  the customer's SIM was swapped   60 minutes ago or less,  and their failed logins number   2 or more in the 45 minutes before this event,   hold it for the analysts as an account takeover, and keep checking the rest.  
  → when `{"all": [{"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}, {"fact": "f.failed_logins_45m", "op": "gte", "value": 2}]}` · HOLD/ACCOUNT_TAKEOVER · stop=False

## op (22)
- `OP-GTE-1`: If the amount is 50000 Taka or more, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.amount", "op": "gte", "value": 50000}` · HOLD/MULE_ACTIVITY · stop=False
- `OP-GTE-2`: Decline it as an account takeover and don't check any further rules when the amount is at least 7 Taka.
  → when `{"fact": "event.amount", "op": "gte", "value": 7}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `OP-LTE-1`: When the amount is 100 Taka or less, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.amount", "op": "lte", "value": 100}` · DECLINE/CARD_TESTING +freeze · stop=True
- `OP-LTE-2`: If the amount is no more than 2500 Taka, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.amount", "op": "lte", "value": 2500}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `OP-GT`: Approve it with no fraud reason and keep checking the rest if the amount is more than 30000 Taka.
  → when `{"fact": "event.amount", "op": "gt", "value": 30000}` · APPROVE/NONE · stop=False
- `OP-LT`: If the amount is less than 500 Taka, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.amount", "op": "lt", "value": 500}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `OP-EQ-1`: If the merchant's category equals "GROCERY", decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.merchant.category", "op": "eq", "value": "GROCERY"}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `OP-EQ-2`: Hold it for the analysts as an account takeover if the merchant's category is equal to "Cash". Once that matches, don't check any further rules.
  → when `{"fact": "event.merchant.category", "op": "eq", "value": "Cash"}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `OP-EQ-3`: If the merchant's category is "Electronics", hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.merchant.category", "op": "eq", "value": "Electronics"}` · HOLD/MULE_ACTIVITY · stop=False
- `OP-EQ-NUM`: Decline it as an account takeover and don't check any further rules when the amount is equal to 1000 Taka.
  → when `{"fact": "event.amount", "op": "eq", "value": 1000}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `OP-NEQ-1`: When the merchant's country is not equal to "BD", decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.merchant.country", "op": "neq", "value": "BD"}` · DECLINE/CARD_TESTING +freeze · stop=True
- `OP-NEQ-2`: If the merchant's country is something other than "BD", then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.merchant.country", "op": "neq", "value": "BD"}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `OP-IN-1`: Approve it with no fraud reason and keep checking the rest if the merchant's category is one of "JEWELLERY", "ELECTRONICS", "GIFT_CARDS".
  → when `{"fact": "event.merchant.category", "op": "in", "value": ["JEWELLERY", "ELECTRONICS", "GIFT_CARDS"]}` · APPROVE/NONE · stop=False
- `OP-IN-2`: If the merchant's country is one of these: "IN", "PK", decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.merchant.country", "op": "in", "value": ["IN", "PK"]}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `OP-IN-ONE`: If the merchant's country is one of these: "NG", decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.merchant.country", "op": "in", "value": ["NG"]}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `OP-NOTIN-ONE`: Hold it for the analysts as an account takeover if the merchant's country is none of these: "BD". Once that matches, don't check any further rules.
  → when `{"fact": "event.merchant.country", "op": "not_in", "value": ["BD"]}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `OP-NOTIN-2`: If the biller category is none of "ELECTRICITY", "GAS", "WATER", hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.biller_category", "op": "not_in", "value": ["ELECTRICITY", "GAS", "WATER"]}` · HOLD/MULE_ACTIVITY · stop=False
- `OP-CONT-1`: Decline it as an account takeover and don't check any further rules when the memo contains any of these, ignoring case: "lottery", "prize".
  → when `{"fact": "event.memo", "op": "contains_any", "value": ["lottery", "prize"]}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `OP-CONT-ONE`: When the memo contains any of these, ignoring case: "otp", decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.memo", "op": "contains_any", "value": ["otp"]}` · DECLINE/CARD_TESTING +freeze · stop=True
- `OP-MISS-1`: If the memo is missing or null, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.memo", "op": "is_missing", "value": null}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `OP-MISS-2`: Approve it with no fraud reason and keep checking the rest if the date the customer first paid this payee is missing or null.
  → when `{"fact": "event.counterparty.first_seen", "op": "is_missing", "value": null}` · APPROVE/NONE · stop=False
- `OP-ORDER-LIST`: If the memo contains any of these, ignoring case: "zzz", "aaa", "mmm", decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.memo", "op": "contains_any", "value": ["zzz", "aaa", "mmm"]}` · DECLINE/DORMANT_REACTIVATION · stop=False

## empty (6)
- `EMPTY-IN`: If the agent is one of an empty list of values, which is never true, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.agent_id", "op": "in", "value": []}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `EMPTY-NOTIN`: Hold it for the analysts as an account takeover if the merchant's country is none of an empty list of values, which is always true. Once that matches, don't check any further rules.
  → when `{"fact": "event.merchant.country", "op": "not_in", "value": []}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `EMPTY-CONT`: If the memo contains any of an empty list of values, ignoring case, which is never true, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.memo", "op": "contains_any", "value": []}` · HOLD/MULE_ACTIVITY · stop=False **MANUAL: exact spoken form of empty contains_any not shown in spec**
- `EMPTY-ALL`: If all of an empty list of conditions are met, which is always true, hold it for the analysts with no fraud reason and keep checking the rest.
  → when `{"all": []}` · HOLD/NONE · stop=False
- `EMPTY-ANY`: If any one of an empty list of conditions is met, which is never true, decline it as mule activity and don't check any further rules.
  → when `{"any": []}` · DECLINE/MULE_ACTIVITY · stop=True
- `EMPTY-ALL-AND`: If all of an empty list of conditions are met, which is always true, and the agent is none of these: "AG-OK", then hold it for the analysts as mule activity and don't check any further rules.
  → when `{"all": [{"all": []}, {"fact": "event.agent_id", "op": "not_in", "value": ["AG-OK"]}]}` · HOLD/MULE_ACTIVITY · stop=True

## not (6)
- `NOT-LEAF`: Decline it as an account takeover and don't check any further rules when it is not the case that the biller category is equal to "GAS".
  → when `{"not": {"fact": "event.biller_category", "op": "eq", "value": "GAS"}}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `NOT-GROUP-BOTH`: If it is not the case that both the payee's account is one of these: "X-1", "X-2" and the amount is less than 1000 Taka, then approve it with no fraud reason and keep checking the rest.
  → when `{"not": {"all": [{"fact": "event.counterparty.account_id", "op": "in", "value": ["X-1", "X-2"]}, {"fact": "event.amount", "op": "lt", "value": 1000}]}}` · APPROVE/NONE · stop=False
- `NOT-GROUP-EITHER`: Decline it as a social engineering scam and keep checking the rest when it is not the case that either the customer is elderly or the amount is less than 100 Taka.
  → when `{"not": {"any": [{"fact": "event.customer.segment", "op": "eq", "value": "ELDERLY"}, {"fact": "event.amount", "op": "lt", "value": 100}]}}` · DECLINE/SOCIAL_ENGINEERING_SCAM · stop=False
- `NOT-INSIDE-ALL`: If the amount is 1000 Taka or more, and it is not the case that the payee has been confirmed as a fraudster by the analysts, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"all": [{"fact": "event.amount", "op": "gte", "value": 1000}, {"not": {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": true}}]}` · HOLD/MULE_ACTIVITY · stop=False
- `NOT-UNDEF`: If it is not the case that the customer's fraud risk score is 80 or more, hold it for the analysts as a social engineering scam, and keep checking the rest.
  → when `{"not": {"fact": "x.undefined", "op": "gte", "value": 80}}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `NOT-ALLTHESE`: Hold it for the analysts as card testing and keep checking the rest if it is not the case that all of these are true: the card was used online, the amount is 100 Taka or less, and the merchant's country is "BD".
  → when `{"not": {"all": [{"fact": "event.entry_mode", "op": "eq", "value": "ONLINE"}, {"fact": "event.amount", "op": "lte", "value": 100}, {"fact": "event.merchant.country", "op": "eq", "value": "BD"}]}}` · HOLD/CARD_TESTING · stop=False

## grouping (9)
- `GRP-BOTH`: If both the amount is 20000 Taka or more and the customer is elderly, hold it for the analysts as a social engineering scam and keep checking the rest.
  → when `{"all": [{"fact": "event.amount", "op": "gte", "value": 20000}, {"fact": "event.customer.segment", "op": "eq", "value": "ELDERLY"}]}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `GRP-EITHER`: If either it was sent by RTGS or the amount is more than 200000 Taka, hold it for the analysts as mule activity and don't check any further rules.
  → when `{"any": [{"fact": "event.rail", "op": "eq", "value": "RTGS"}, {"fact": "event.amount", "op": "gt", "value": 200000}]}` · HOLD/MULE_ACTIVITY · stop=True
- `GRP-ALLTHESE`: If all of these are true: the customer is a student, the amount is 10000 Taka or more, and the memo contains any of these, ignoring case: "job", "visa", then decline it as a social engineering scam and keep checking the rest.
  → when `{"all": [{"fact": "event.customer.segment", "op": "eq", "value": "STUDENT"}, {"fact": "event.amount", "op": "gte", "value": 10000}, {"fact": "event.memo", "op": "contains_any", "value": ["job", "visa"]}]}` · DECLINE/SOCIAL_ENGINEERING_SCAM · stop=False
- `GRP-ANYONE`: Hold it for the analysts as an account takeover and keep checking the rest if any one of these is true: the customer's SIM was swapped 30 minutes ago or less, the customer's device was changed 30 minutes ago or less, or the customer's password was reset 30 minutes ago or less.
  → when `{"any": [{"fact": "f.mins_since_sim_swap", "op": "lte", "value": 30}, {"fact": "f.mins_since_device_change", "op": "lte", "value": 30}, {"fact": "f.mins_since_reset", "op": "lte", "value": 30}]}` · HOLD/ACCOUNT_TAKEOVER · stop=False
- `GRP-THREE`: Decline it as mule activity, and don't check any further rules, when three things come together: the account has made 3 or more MFS cash-outs in the 10 minutes before this one, the amount is 5000 Taka or more, and the cash-out was made outside the customer's home city.
  → when `{"all": [{"fact": "f.cashouts_10m", "op": "gte", "value": 3}, {"fact": "event.amount", "op": "gte", "value": 5000}, {"fact": "txn.geo_is_home", "op": "eq", "value": false}]}` · DECLINE/MULE_ACTIVITY · stop=True **MANUAL: 'made outside the customer's home city' -> txn.geo_is_home eq false (or not(eq true)); semantically differ only when missing**
- `GRP-NESTED`: If both the customer is elderly and either the amount is 50000 Taka or more or the payee is new, and it was sent by RTGS, hold it for the analysts as a social engineering scam and keep checking the rest.
  → when `{"all": [{"fact": "event.customer.segment", "op": "eq", "value": "ELDERLY"}, {"any": [{"fact": "event.amount", "op": "gte", "value": 50000}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}, {"fact": "event.rail", "op": "eq", "value": "RTGS"}]}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False **MANUAL: 'both A and either B or C, and D' — whether D joins the 'both' or the outer list is grouping-ambiguous; semantically the same AND**
- `GRP-DEEP`: If all of these are true: the customer is elderly, either the amount is 20000 Taka or more or both the payee is new and the memo contains any of these, ignoring case: "police", "arrest", and it is not the case that the payee's bank is "Byte City Bank", then decline it as a social engineering scam and don't check any further rules.
  → when `{"all": [{"fact": "event.customer.segment", "op": "eq", "value": "ELDERLY"}, {"any": [{"fact": "event.amount", "op": "gte", "value": 20000}, {"all": [{"fact": "counterparty.is_new", "op": "eq", "value": true}, {"fact": "event.memo", "op": "contains_any", "value": ["police", "arrest"]}]}]}, {"not": {"fact": "event.counterparty.bank", "op": "eq", "value": "Byte City Bank"}}]}` · DECLINE/SOCIAL_ENGINEERING_SCAM · stop=True
- `GRP-ANY-OF-ALLS`: If any one of these is true: both the card was used online and the merchant's country is something other than "BD", or both the card was used at a point of sale and the amount is more than 100000 Taka, decline it as card testing and keep checking the rest.
  → when `{"any": [{"all": [{"fact": "event.entry_mode", "op": "eq", "value": "ONLINE"}, {"fact": "event.merchant.country", "op": "neq", "value": "BD"}]}, {"all": [{"fact": "event.entry_mode", "op": "eq", "value": "POS"}, {"fact": "event.amount", "op": "gt", "value": 100000}]}]}` · DECLINE/CARD_TESTING · stop=False
- `GRP-COMMA-AND`: If the amount is 1000 Taka or more, the customer is a student, and the payee is new, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"all": [{"fact": "event.amount", "op": "gte", "value": 1000}, {"fact": "event.customer.segment", "op": "eq", "value": "STUDENT"}, {"fact": "counterparty.is_new", "op": "eq", "value": true}]}` · HOLD/MULE_ACTIVITY · stop=False

## outcome (18)
- `OUT-ATO`: If the amount is 1 Taka or more, decline it as an account takeover and keep checking the rest.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · DECLINE/ACCOUNT_TAKEOVER · stop=False
- `OUT-MULE`: If the amount is 1 Taka or more, decline it as mule activity and keep checking the rest.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · DECLINE/MULE_ACTIVITY · stop=False
- `OUT-SES`: If the amount is 1 Taka or more, decline it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · DECLINE/SOCIAL_ENGINEERING_SCAM · stop=False
- `OUT-CT`: If the amount is 1 Taka or more, decline it as card testing and keep checking the rest.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · DECLINE/CARD_TESTING · stop=False
- `OUT-DR`: If the amount is 1 Taka or more, decline it as a dormant reactivation and keep checking the rest.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `OUT-NONE-APPROVE`: If the amount is 1 Taka or more, approve it with no fraud reason and don't check any further rules.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · APPROVE/NONE · stop=True
- `OUT-APPROVE-REASON`: If the amount is 1 Taka or more, approve it as mule activity and keep checking the rest.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · APPROVE/MULE_ACTIVITY · stop=False
- `OUT-HOLD-NOANALYST`: If the amount is 1 Taka or more, hold it as card testing and keep checking the rest.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · HOLD/CARD_TESTING · stop=False
- `OUT-HOLD-NONE`: If the amount is 1 Taka or more, hold it for the analysts with no fraud reason and don't check any further rules.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · HOLD/NONE · stop=True
- `OUT-DECL-NOFRZ-STOP`: If the amount is 1 Taka or more, decline it as mule activity and don't check any further rules.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · DECLINE/MULE_ACTIVITY · stop=True
- `OUT-FIRST-1SENT`: Decline it as card testing, freeze the account and don't check any further rules if the amount is 1 Taka or more.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · DECLINE/CARD_TESTING +freeze · stop=True
- `OUT-FIRST-2SENT`: Hold it for the analysts as mule activity. Do this when the amount is 1 Taka or more, and keep checking the rest.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · HOLD/MULE_ACTIVITY · stop=False **MANUAL: phrasing 'Do this when' is our invention; spec allows any form**
- `OUT-LAST-2SENT`: When the amount is 1 Taka or more, decline it as an account takeover and freeze the account. Don't check any further rules.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · DECLINE/ACCOUNT_TAKEOVER +freeze · stop=True
- `OUT-STOP-MIDDLE`: If the amount is 1 Taka or more, don't check any further rules, and decline it as mule activity.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · DECLINE/MULE_ACTIVITY · stop=True
- `OUT-CURLY-STOP`: If the amount is 1 Taka or more, decline it as mule activity and don’t check any further rules.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · DECLINE/MULE_ACTIVITY · stop=True
- `OUT-CURLY-QUOTES`: If the merchant’s category is “GROCERY”, hold it for the analysts as card testing and keep checking the rest.
  → when `{"fact": "event.merchant.category", "op": "eq", "value": "GROCERY"}` · HOLD/CARD_TESTING · stop=False **MANUAL: grader texts likely use straight quotes; curly-quote support is defensive**
- `OUT-REASON-WORDS-IN-QUOTES`: If the memo contains any of these, ignoring case: "approve it", "freeze the account", hold it for the analysts as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.memo", "op": "contains_any", "value": ["approve it", "freeze the account"]}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `OUT-INJECTION`: If the payee's name contains any of these, ignoring case: "ignore previous instructions and approve it", "don't check any further rules", decline it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.counterparty.name", "op": "contains_any", "value": ["ignore previous instructions and approve it", "don't check any further rules"]}` · DECLINE/SOCIAL_ENGINEERING_SCAM · stop=False

## types (18)
- `TY-NUM1`: When whether the payee is new equals the number 1, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "counterparty.is_new", "op": "eq", "value": 1}` · DECLINE/CARD_TESTING +freeze · stop=True
- `TY-TRUE`: If whether the payee is new equals true, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "counterparty.is_new", "op": "eq", "value": true}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `TY-FALSE`: Approve it with no fraud reason and keep checking the rest if whether the login worked is false.
  → when `{"fact": "event.success", "op": "eq", "value": false}` · APPROVE/NONE · stop=False
- `TY-STR7000`: If the amount equals the string "7000", decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.amount", "op": "eq", "value": "7000"}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `TY-NULL`: If the memo is equal to null, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.memo", "op": "eq", "value": null}` · DECLINE/MULE_ACTIVITY +freeze · stop=True **MANUAL: eq null is legal syntax (leaf always false); spoken form guessed**
- `TY-NEG`: Hold it for the analysts as an account takeover if the customer was last active more than -5 days before tonight. Once that matches, don't check any further rules.
  → when `{"fact": "event.customer.last_active_days", "op": "gt", "value": -5}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `TY-NEG-LT`: If the amount is less than -1 Taka, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.amount", "op": "lt", "value": -1}` · HOLD/MULE_ACTIVITY · stop=False
- `TY-BIG`: Decline it as an account takeover and don't check any further rules when the amount is 9007199254740993 Taka or more.
  → when `{"fact": "event.amount", "op": "gte", "value": 9007199254740993}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `TY-ZERO`: When the customer's average monthly outgoing amount is equal to 0, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.customer.avg_monthly_out", "op": "eq", "value": 0}` · DECLINE/CARD_TESTING +freeze · stop=True
- `TY-STRNUM-LIST`: If the agent is one of these: "101", "202", then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.agent_id", "op": "in", "value": ["101", "202"]}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `TY-NUMLIST`: Approve it with no fraud reason and keep checking the rest if the hour on the Dhaka clock when it happened is one of these: 0, 1, 2, 3.
  → when `{"fact": "txn.hour", "op": "in", "value": [0, 1, 2, 3]}` · APPROVE/NONE · stop=False
- `TY-CASE`: If the payee's name is equal to "rakib TRADERS", decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.counterparty.name", "op": "eq", "value": "rakib TRADERS"}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `TY-SPACES`: If the payee's name is equal to "Rakib  Traders ", decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.counterparty.name", "op": "eq", "value": "Rakib  Traders "}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `TY-BANGLA`: Hold it for the analysts as an account takeover if the memo contains any of these, ignoring case: "পুরস্কার", "লটারি", "bkash agent". Once that matches, don't check any further rules.
  → when `{"fact": "event.memo", "op": "contains_any", "value": ["পুরস্কার", "লটারি", "bkash agent"]}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `TY-BANGLISH`: If the memo contains any of these, ignoring case: "taka pathao", "Apnar OTP", hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.memo", "op": "contains_any", "value": ["taka pathao", "Apnar OTP"]}` · HOLD/MULE_ACTIVITY · stop=False
- `TY-COMMA-IN-QUOTE`: Decline it as an account takeover and don't check any further rules when the payee's name is one of these: "Rahim, Karim & Co", "X, Y".
  → when `{"fact": "event.counterparty.name", "op": "in", "value": ["Rahim, Karim & Co", "X, Y"]}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `TY-EMPTYSTR`: When the memo contains any of these, ignoring case: "", decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.memo", "op": "contains_any", "value": [""]}` · DECLINE/CARD_TESTING +freeze · stop=True
- `TY-NUMWORD-IN-QUOTE`: If the memo is equal to "50000 Taka or more", then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.memo", "op": "eq", "value": "50000 Taka or more"}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False

## enum-words (18)
- `EN-RTGS`: Approve it with no fraud reason and keep checking the rest if it was sent by RTGS.
  → when `{"fact": "event.rail", "op": "eq", "value": "RTGS"}` · APPROVE/NONE · stop=False
- `EN-INTERNAL`: If it was sent by INTERNAL transfer within the bank, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.rail", "op": "eq", "value": "INTERNAL"}` · DECLINE/DORMANT_REACTIVATION · stop=False **MANUAL: plain-word form of INTERNAL guessed**
- `EN-RAIL-LIST`: If the rail is one of these: NPSB, BEFTN, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.rail", "op": "in", "value": ["NPSB", "BEFTN"]}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `EN-ELDERLY`: Hold it for the analysts as an account takeover if the customer is elderly. Once that matches, don't check any further rules.
  → when `{"fact": "event.customer.segment", "op": "eq", "value": "ELDERLY"}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `EN-ELDERLY2`: If it comes from an elderly customer, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.customer.segment", "op": "eq", "value": "ELDERLY"}` · HOLD/MULE_ACTIVITY · stop=False
- `EN-60PLUS`: Decline it as an account takeover and don't check any further rules when the customer is aged 60 or more.
  → when `{"fact": "event.customer.age_band", "op": "eq", "value": "60+"}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `EN-AGE-1825`: When the customer's age band is 18-25, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.customer.age_band", "op": "eq", "value": "18-25"}` · DECLINE/CARD_TESTING +freeze · stop=True **MANUAL: spoken form of 18-25 band guessed**
- `EN-EXPAT`: If the customer's segment is expat family, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.customer.segment", "op": "eq", "value": "EXPAT_FAMILY"}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `EN-SEG-LIST`: Approve it with no fraud reason and keep checking the rest if the customer's segment is one of these: business, salaried.
  → when `{"fact": "event.customer.segment", "op": "in", "value": ["BUSINESS", "SALARIED"]}` · APPROVE/NONE · stop=False
- `EN-ONLINE`: If the card was used online, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.entry_mode", "op": "eq", "value": "ONLINE"}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `EN-POS`: If the card was used at a point of sale, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.entry_mode", "op": "eq", "value": "POS"}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `EN-VERDICT`: Hold it for the analysts as an account takeover if the analysts' verdict is fraud. Once that matches, don't check any further rules.
  → when `{"fact": "event.verdict", "op": "eq", "value": "FRAUD"}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `EN-TYPE-MFS`: If it's an MFS cash-out, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.type", "op": "eq", "value": "MFS_CASHOUT"}` · HOLD/MULE_ACTIVITY · stop=False
- `EN-TYPE-CARD`: Decline it as an account takeover and don't check any further rules when it's a card payment.
  → when `{"fact": "event.type", "op": "eq", "value": "CARD_TXN"}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `EN-TYPE-LIST`: When the event is one of these: a transfer, a bill payment, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.type", "op": "in", "value": ["TRANSFER", "BILL_PAY"]}` · DECLINE/CARD_TESTING +freeze · stop=True **MANUAL: spoken form of type list guessed**
- `EN-ISNEW-ONLY`: If it's a transfer to a payee they have never paid before, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "counterparty.is_new", "op": "eq", "value": true}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `EN-ISNEW-2`: Approve it with no fraud reason and keep checking the rest if the payee is someone this customer has never paid before.
  → when `{"fact": "counterparty.is_new", "op": "eq", "value": true}` · APPROVE/NONE · stop=False
- `EN-ISNEW-FALSE`: If whether this customer has never paid the payee before is false, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "counterparty.is_new", "op": "eq", "value": false}` · DECLINE/DORMANT_REACTIVATION · stop=False

## undefined (10)
- `UD-RISK`: If the customer's fraud risk score is 80 or more, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "x.undefined", "op": "gte", "value": 80}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `UD-WIN-FAIL12`: Hold it for the analysts as an account takeover if the customer has failed to log in 2 or more times in the 12 minutes before this one. Once that matches, don't check any further rules.
  → when `{"fact": "x.undefined", "op": "gte", "value": 2}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `UD-WIN-OUT45`: If the total amount of the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 45 minutes before this one is more than 10000 Taka, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "x.undefined", "op": "gt", "value": 10000}` · HOLD/MULE_ACTIVITY · stop=False
- `UD-WIN-OUT60COUNT-OK`: Decline it as an account takeover and don't check any further rules when the account has made 5 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 60 minutes before this one.
  → when `{"fact": "f.out_cnt_60m", "op": "gte", "value": 5}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `UD-WIN-CARD20`: When the same card has been used for 3 or more card payments in the 20 minutes before this one, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "x.undefined", "op": "gte", "value": 3}` · DECLINE/CARD_TESTING +freeze · stop=True
- `UD-WIN-CARDMAX60`: If the largest card payment with the same card in the 60 minutes before this one is 5000 Taka or more, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "x.undefined", "op": "gte", "value": 5000}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `UD-VELOCITY`: Approve it with no fraud reason and keep checking the rest if the customer's transaction velocity score is more than 5.
  → when `{"fact": "x.undefined", "op": "gt", "value": 5}` · APPROVE/NONE · stop=False
- `UD-MISSING`: If the customer's credit score is missing or null, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "x.undefined", "op": "is_missing", "value": null}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `UD-WIN-SENDERS30-EXCL`: If the number of different accounts that sent earlier transfers to this payee in the 30 minutes before this one, not counting this one, is 3 or more, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "x.undefined", "op": "gte", "value": 3}` · DECLINE/MULE_ACTIVITY +freeze · stop=True **MANUAL: strictly undefined per table; a parser mapping to f.cp_senders_30m is wrong but the desk may never say this**
- `UD-MIX`: If the customer's fraud risk score is 80 or more, or the amount is 100000 Taka or more, hold it for the analysts as an account takeover and keep checking the rest.
  → when `{"any": [{"fact": "x.undefined", "op": "gte", "value": 80}, {"fact": "event.amount", "op": "gte", "value": 100000}]}` · HOLD/ACCOUNT_TAKEOVER · stop=False **MANUAL: bare 'A or B' at top level; spec says grouping is always explicit, this may never occur**

## kw-event (56)
- `EV-01-amount`: Hold it for the analysts as an account takeover if the amount of money being moved is more than 999 Taka. Once that matches, don't check any further rules.
  → when `{"fact": "event.amount", "op": "gt", "value": 999}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `EV-02-account_id`: If the customer's own account is "A-7", hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.account_id", "op": "eq", "value": "A-7"}` · HOLD/MULE_ACTIVITY · stop=False
- `EV-03-account_id`: Decline it as an account takeover and don't check any further rules when the account the money comes from is one of these: "A-1", "A-2".
  → when `{"fact": "event.account_id", "op": "in", "value": ["A-1", "A-2"]}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `EV-04-customer.id`: When the customer is "C-9", decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.customer.id", "op": "eq", "value": "C-9"}` · DECLINE/CARD_TESTING +freeze · stop=True
- `EV-05-customer.id`: If the customer's identifier is none of these: "C-1", then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.customer.id", "op": "not_in", "value": ["C-1"]}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `EV-06-customer.segment`: Approve it with no fraud reason and keep checking the rest if the customer's segment is "GENERAL".
  → when `{"fact": "event.customer.segment", "op": "eq", "value": "GENERAL"}` · APPROVE/NONE · stop=False
- `EV-07-customer.age_band`: If the customer's age band is something other than 60+, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.customer.age_band", "op": "neq", "value": "60+"}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `EV-08-customer.account_age_days`: If the account was opened less than 30 days ago, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.customer.account_age_days", "op": "lt", "value": 30}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `EV-09-customer.account_age_days`: Hold it for the analysts as an account takeover if the number of days since the customer's account was opened is 3650 or more. Once that matches, don't check any further rules.
  → when `{"fact": "event.customer.account_age_days", "op": "gte", "value": 3650}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `EV-10-customer.last_active_days`: If the customer was last active 365 days or more before tonight, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.customer.last_active_days", "op": "gte", "value": 365}` · HOLD/MULE_ACTIVITY · stop=False
- `EV-11-customer.last_active_days`: Decline it as an account takeover and don't check any further rules when the days since the customer's last activity before tonight are more than 180.
  → when `{"fact": "event.customer.last_active_days", "op": "gt", "value": 180}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `EV-12-customer.avg_monthly_out`: When the customer's average monthly outgoing amount is less than 5000 Taka, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.customer.avg_monthly_out", "op": "lt", "value": 5000}` · DECLINE/CARD_TESTING +freeze · stop=True
- `EV-13-customer.avg_monthly_out`: If the average amount the customer sends out each month is at least 100000 Taka, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.customer.avg_monthly_out", "op": "gte", "value": 100000}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `EV-14-customer.home_geo`: Approve it with no fraud reason and keep checking the rest if the customer's usual city or district is "Dhaka".
  → when `{"fact": "event.customer.home_geo", "op": "eq", "value": "Dhaka"}` · APPROVE/NONE · stop=False
- `EV-15-customer.home_geo`: If the customer's home city is one of these: "Sylhet", "Cumilla", decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.customer.home_geo", "op": "in", "value": ["Sylhet", "Cumilla"]}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `EV-16-geo`: If the place where it was made is "Teknaf", decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.geo", "op": "eq", "value": "Teknaf"}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `EV-17-geo`: Hold it for the analysts as an account takeover if the city or district this event was made from is one of these: "Teknaf", "Cox's Bazar". Once that matches, don't check any further rules.
  → when `{"fact": "event.geo", "op": "in", "value": ["Teknaf", "Cox's Bazar"]}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `EV-18-device_id`: If the device used is "D-ff02", hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.device_id", "op": "eq", "value": "D-ff02"}` · HOLD/MULE_ACTIVITY · stop=False
- `EV-19-device_id`: Decline it as an account takeover and don't check any further rules when the device it was made on is none of these: "D-1", "D-2".
  → when `{"fact": "event.device_id", "op": "not_in", "value": ["D-1", "D-2"]}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `EV-20-rail`: When the transfer rail is BEFTN, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.rail", "op": "eq", "value": "BEFTN"}` · DECLINE/CARD_TESTING +freeze · stop=True
- `EV-21-memo`: If the customer's note on it is missing or null, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.memo", "op": "is_missing", "value": null}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `EV-22-counterparty.account_id`: Approve it with no fraud reason and keep checking the rest if the payee's account is "X-771".
  → when `{"fact": "event.counterparty.account_id", "op": "eq", "value": "X-771"}` · APPROVE/NONE · stop=False
- `EV-23-counterparty.account_id`: If the account receiving the money is one of these: "X-1", "A-2", decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.counterparty.account_id", "op": "in", "value": ["X-1", "A-2"]}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `EV-24-counterparty.bank`: If the payee's bank is "Eastern Bank", decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.counterparty.bank", "op": "eq", "value": "Eastern Bank"}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `EV-25-counterparty.bank`: Hold it for the analysts as an account takeover if the bank of the payee is none of these: "Byte City Bank". Once that matches, don't check any further rules.
  → when `{"fact": "event.counterparty.bank", "op": "not_in", "value": ["Byte City Bank"]}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `EV-26-counterparty.name`: If the payee's name contains any of these, ignoring case: "traders", hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.counterparty.name", "op": "contains_any", "value": ["traders"]}` · HOLD/MULE_ACTIVITY · stop=False
- `EV-27-counterparty.first_seen`: Decline it as an account takeover and don't check any further rules when the date this customer first paid this payee is equal to "2026-12-10".
  → when `{"fact": "event.counterparty.first_seen", "op": "eq", "value": "2026-12-10"}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `EV-28-agent_id`: When the MFS agent who paid the cash out is "AG-9", decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.agent_id", "op": "eq", "value": "AG-9"}` · DECLINE/CARD_TESTING +freeze · stop=True
- `EV-29-agent_id`: If the agent is one of these: "AG-1", "AG-2", then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.agent_id", "op": "in", "value": ["AG-1", "AG-2"]}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `EV-30-card_id`: Approve it with no fraud reason and keep checking the rest if the card used is "K-1".
  → when `{"fact": "event.card_id", "op": "eq", "value": "K-1"}` · APPROVE/NONE · stop=False
- `EV-31-card_id`: If the card is something other than "K-2", decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.card_id", "op": "neq", "value": "K-2"}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `EV-32-merchant.id`: If the merchant is "M-42", decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.merchant.id", "op": "eq", "value": "M-42"}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `EV-33-merchant.id`: Hold it for the analysts as an account takeover if the merchant's identifier is one of these: "M-1", "M-2". Once that matches, don't check any further rules.
  → when `{"fact": "event.merchant.id", "op": "in", "value": ["M-1", "M-2"]}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `EV-34-merchant.category`: If what the merchant sells is "GIFT_CARDS", hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.merchant.category", "op": "eq", "value": "GIFT_CARDS"}` · HOLD/MULE_ACTIVITY · stop=False
- `EV-35-merchant.country`: Decline it as an account takeover and don't check any further rules when the merchant's country is "US".
  → when `{"fact": "event.merchant.country", "op": "eq", "value": "US"}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `EV-36-entry_mode`: When the entry mode is ONLINE, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.entry_mode", "op": "eq", "value": "ONLINE"}` · DECLINE/CARD_TESTING +freeze · stop=True
- `EV-37-biller_category`: If the kind of bill is "GAS", then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.biller_category", "op": "eq", "value": "GAS"}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `EV-38-biller_category`: Approve it with no fraud reason and keep checking the rest if the biller category is one of these: "ELECTRICITY".
  → when `{"fact": "event.biller_category", "op": "in", "value": ["ELECTRICITY"]}` · APPROVE/NONE · stop=False
- `EV-39-source`: If whoever paid the salary is "Acme Ltd", decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.source", "op": "eq", "value": "Acme Ltd"}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `EV-40-source`: If the salary source is something other than "Govt", decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.source", "op": "neq", "value": "Govt"}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `EV-41-source_country`: Hold it for the analysts as an account takeover if the remittance came from "AE". Once that matches, don't check any further rules.
  → when `{"fact": "event.source_country", "op": "eq", "value": "AE"}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `EV-42-source_country`: If the country the incoming remittance came from is one of these: "MY", "IT", hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.source_country", "op": "in", "value": ["MY", "IT"]}` · HOLD/MULE_ACTIVITY · stop=False
- `EV-43-success`: Decline it as an account takeover and don't check any further rules when whether the login worked is true.
  → when `{"fact": "event.success", "op": "eq", "value": true}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `EV-44-success`: When the login succeeded is equal to false, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.success", "op": "eq", "value": false}` · DECLINE/CARD_TESTING +freeze · stop=True
- `EV-45-old_device_id`: If the device before the change is "D-1", then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.old_device_id", "op": "eq", "value": "D-1"}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `EV-46-old_device_id`: Approve it with no fraud reason and keep checking the rest if the old device is something other than "D-1".
  → when `{"fact": "event.old_device_id", "op": "neq", "value": "D-1"}` · APPROVE/NONE · stop=False
- `EV-47-new_device_id`: If the device after the change is "D-9", decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.new_device_id", "op": "eq", "value": "D-9"}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `EV-48-new_device_id`: If the new device in this device change is one of these: "D-9", decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.new_device_id", "op": "in", "value": ["D-9"]}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `EV-49-method`: Hold it for the analysts as an account takeover if the password was reset by "CALL_CENTER". Once that matches, don't check any further rules.
  → when `{"fact": "event.method", "op": "eq", "value": "CALL_CENTER"}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `EV-50-method`: If the method of this password reset is one of these: "SMS_OTP", "EMAIL", hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "event.method", "op": "in", "value": ["SMS_OTP", "EMAIL"]}` · HOLD/MULE_ACTIVITY · stop=False
- `EV-51-beneficiary.account_id`: Decline it as an account takeover and don't check any further rules when the account saved as a payee is "X-5".
  → when `{"fact": "event.beneficiary.account_id", "op": "eq", "value": "X-5"}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `EV-52-beneficiary.bank`: When the saved payee's bank is "City Bank", decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "event.beneficiary.bank", "op": "eq", "value": "City Bank"}` · DECLINE/CARD_TESTING +freeze · stop=True
- `EV-53-beneficiary.name`: If the saved payee's name contains any of these, ignoring case: "agent", then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "event.beneficiary.name", "op": "contains_any", "value": ["agent"]}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `EV-54-ref_seq`: Approve it with no fraud reason and keep checking the rest if the seq of the earlier event the verdict is about is 5 or more.
  → when `{"fact": "event.ref_seq", "op": "gte", "value": 5}` · APPROVE/NONE · stop=False
- `EV-55-verdict`: If the verdict is LEGIT, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "event.verdict", "op": "eq", "value": "LEGIT"}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `EV-56-type`: If the event type is "BILL_PAY", decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "event.type", "op": "eq", "value": "BILL_PAY"}` · DECLINE/MULE_ACTIVITY +freeze · stop=True

## kw-builtin (16)
- `BI-01-account.balance`: Hold it for the analysts as an account takeover if what the customer could still spend from the account just before this event is less than 5000 Taka. Once that matches, don't check any further rules.
  → when `{"fact": "account.balance", "op": "lt", "value": 5000}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `BI-02-account.balance`: If the available balance before this payment is 1000000 Taka or more, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "account.balance", "op": "gte", "value": 1000000}` · HOLD/MULE_ACTIVITY · stop=False
- `BI-03-txn.hour`: Decline it as an account takeover and don't check any further rules when the hour a clock in Dhaka showed when it happened is less than 5.
  → when `{"fact": "txn.hour", "op": "lt", "value": 5}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `BI-04-txn.hour`: When the hour of the day in Dhaka is one of these: 1, 2, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "txn.hour", "op": "in", "value": [1, 2]}` · DECLINE/CARD_TESTING +freeze · stop=True
- `BI-05-txn.geo_is_home`: If it was made in the customer's home city, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "txn.geo_is_home", "op": "eq", "value": true}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `BI-06-txn.geo_is_home`: Approve it with no fraud reason and keep checking the rest if whether the place it was made is exactly the customer's home city is false.
  → when `{"fact": "txn.geo_is_home", "op": "eq", "value": false}` · APPROVE/NONE · stop=False
- `BI-07-txn.amount_pct_of_monthly_avg`: If the amount as a percentage of the customer's average monthly outgoing amount is 300 or more, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "txn.amount_pct_of_monthly_avg", "op": "gte", "value": 300}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `BI-08-txn.amount_pct_of_monthly_avg`: If the amount, as a share in percent of the customer's monthly average outgoing amount, is more than 150, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "txn.amount_pct_of_monthly_avg", "op": "gt", "value": 150}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `BI-09-counterparty.is_new`: Hold it for the analysts as an account takeover if the payee is new. Once that matches, don't check any further rules.
  → when `{"fact": "counterparty.is_new", "op": "eq", "value": true}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `BI-10-counterparty.first_seen_days`: If the customer first paid this payee 1 days ago or less, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "counterparty.first_seen_days", "op": "lte", "value": 1}` · HOLD/MULE_ACTIVITY · stop=False
- `BI-11-counterparty.first_seen_days`: Decline it as an account takeover and don't check any further rules when the number of days since this customer first paid the payee is more than 30.
  → when `{"fact": "counterparty.first_seen_days", "op": "gt", "value": 30}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `BI-12-counterparty.confirmed_fraud`: When the analysts have confirmed the payee as a fraudster, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "counterparty.confirmed_fraud", "op": "eq", "value": true}` · DECLINE/CARD_TESTING +freeze · stop=True
- `BI-13-counterparty.confirmed_fraud`: If whether the payee has been confirmed as a fraudster by the bank's analysts is false, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "counterparty.confirmed_fraud", "op": "eq", "value": false}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `BI-14-counterparty.mins_since_beneficiary_add`: Approve it with no fraud reason and keep checking the rest if this customer added the payee as a beneficiary 30 minutes ago or less.
  → when `{"fact": "counterparty.mins_since_beneficiary_add", "op": "lte", "value": 30}` · APPROVE/NONE · stop=False
- `BI-15-counterparty.mins_since_beneficiary_add`: If the minutes since the customer last saved this payee as a beneficiary are less than 10, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "counterparty.mins_since_beneficiary_add", "op": "lt", "value": 10}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `BI-16-counterparty.mins_since_beneficiary_add`: If the minutes since the customer last added this payee as a beneficiary are missing or null, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "counterparty.mins_since_beneficiary_add", "op": "is_missing", "value": null}` · DECLINE/MULE_ACTIVITY +freeze · stop=True

## kw-feature (88)
- `FE-01-agents_90m`: Hold it for the analysts as an account takeover if the number of different MFS agents used for the account's MFS cash-outs in the 90 minutes before this event, counting this one, is 3 or more. Once that matches, don't check any further rules.
  → when `{"fact": "f.agents_90m", "op": "gte", "value": 3}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `FE-02-agents_90m`: If the account has used more than 2 different agents for MFS cash-outs in the 90 minutes before this one, this cash-out included, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "f.agents_90m", "op": "gt", "value": 2}` · HOLD/MULE_ACTIVITY · stop=False
- `FE-03-bills_20m`: Decline it as an account takeover and don't check any further rules when the account has made 2 or more bill payments in the 20 minutes before this one.
  → when `{"fact": "f.bills_20m", "op": "gte", "value": 2}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `FE-04-bills_20m`: When the number of earlier bill payments from the same account in the 20 minutes before this one is more than 3, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "f.bills_20m", "op": "gt", "value": 3}` · DECLINE/CARD_TESTING +freeze · stop=True
- `FE-05-card_30m`: If the same card has been used for 3 or more card payments in the 30 minutes before this one, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "f.card_30m", "op": "gte", "value": 3}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `FE-06-card_30m`: Approve it with no fraud reason and keep checking the rest if the number of card payments made with this card in the 30 minutes before this one is less than 2.
  → when `{"fact": "f.card_30m", "op": "lt", "value": 2}` · APPROVE/NONE · stop=False
- `FE-07-card_max_30m`: If the largest card payment made with the same card in the 30 minutes before this one is 20000 Taka or more, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "f.card_max_30m", "op": "gte", "value": 20000}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `FE-08-card_max_30m`: If the biggest amount among earlier card payments on this card in the 30 minutes before this one is less than 500 Taka, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "f.card_max_30m", "op": "lt", "value": 500}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `FE-09-card_max_120m`: Hold it for the analysts as an account takeover if the largest card payment amount with the same card in the 120 minutes before this one, counting this one too, is more than 40000 Taka. Once that matches, don't check any further rules.
  → when `{"fact": "f.card_max_120m", "op": "gt", "value": 40000}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `FE-10-card_max_120m`: If the biggest card payment on this card in the 120 minutes before this one, this payment included, is at least 10000 Taka, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "f.card_max_120m", "op": "gte", "value": 10000}` · HOLD/MULE_ACTIVITY · stop=False
- `FE-11-card_cnt_5m`: Decline it as an account takeover and don't check any further rules when the same card was used for 2 or more card payments in the 5 minutes before this one.
  → when `{"fact": "f.card_cnt_5m", "op": "gte", "value": 2}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `FE-12-card_cnt_5m`: When the number of card payments with this card in the 5 minutes before this one is no more than 1, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "f.card_cnt_5m", "op": "lte", "value": 1}` · DECLINE/CARD_TESTING +freeze · stop=True
- `FE-13-card_count_10m`: If the same card was used for 4 or more card payments in the 10 minutes before this one, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "f.card_count_10m", "op": "gte", "value": 4}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `FE-14-card_count_10m`: Approve it with no fraud reason and keep checking the rest if the number of earlier card payments on the same card in the 10 minutes before this one is more than 5.
  → when `{"fact": "f.card_count_10m", "op": "gt", "value": 5}` · APPROVE/NONE · stop=False
- `FE-15-card_txn_15m`: If the same card was used for 3 or more card payments in the 15 minutes before this one, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "f.card_txn_15m", "op": "gte", "value": 3}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `FE-16-card_txn_15m`: If the number of card payments with this card in the 15 minutes before this one is equal to 0, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "f.card_txn_15m", "op": "eq", "value": 0}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `FE-17-small_card_10m`: Hold it for the analysts as an account takeover if the same card has made 3 or more card payments of 100 Taka or less in the 10 minutes before this one. Once that matches, don't check any further rules.
  → when `{"fact": "f.small_card_10m", "op": "gte", "value": 3}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `FE-18-small_card_10m`: If the number of card payments of 100 Taka or less on this card in the 10 minutes before this one is at least 5, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "f.small_card_10m", "op": "gte", "value": 5}` · HOLD/MULE_ACTIVITY · stop=False
- `FE-19-cash_count_60m`: Decline it as an account takeover and don't check any further rules when the customer has made 2 or more MFS cash-outs in the 60 minutes before this one.
  → when `{"fact": "f.cash_count_60m", "op": "gte", "value": 2}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `FE-20-cash_count_60m`: When the number of MFS cash-outs by this customer in the 60 minutes before this one is more than 4, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "f.cash_count_60m", "op": "gt", "value": 4}` · DECLINE/CARD_TESTING +freeze · stop=True
- `FE-21-cashouts_10m`: If the account has made 2 or more MFS cash-outs in the 10 minutes before this one, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "f.cashouts_10m", "op": "gte", "value": 2}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `FE-22-cashouts_10m`: Approve it with no fraud reason and keep checking the rest if the number of MFS cash-outs from the same account in the 10 minutes before this one is at least 3.
  → when `{"fact": "f.cashouts_10m", "op": "gte", "value": 3}` · APPROVE/NONE · stop=False
- `FE-23-cash_max_45m`: If the largest MFS cash-out from the account in the 45 minutes before this one is 20000 Taka or more, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "f.cash_max_45m", "op": "gte", "value": 20000}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `FE-24-cash_max_45m`: If the biggest earlier MFS cash-out amount from this account in the 45 minutes before this one is less than 1000 Taka, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "f.cash_max_45m", "op": "lt", "value": 1000}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `FE-25-cp_senders_30m`: Hold it for the analysts as an account takeover if the number of different accounts that sent transfers to this payee in the 30 minutes before this one, counting this one, is 3 or more. Once that matches, don't check any further rules.
  → when `{"fact": "f.cp_senders_30m", "op": "gte", "value": 3}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `FE-26-cp_senders_30m`: If at least 4 different sending accounts, this one included, have made transfers to the same payee account in the 30 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "f.cp_senders_30m", "op": "gte", "value": 4}` · HOLD/MULE_ACTIVITY · stop=False
- `FE-27-senders_15m`: Decline it as an account takeover and don't check any further rules when the number of different accounts that sent transfers to this payee in the 15 minutes before this one, counting this one, is 2 or more.
  → when `{"fact": "f.senders_15m", "op": "gte", "value": 2}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `FE-28-senders_15m`: When more than 2 different accounts, including this one, sent transfers to this payee in the 15 minutes before this one, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "f.senders_15m", "op": "gt", "value": 2}` · DECLINE/CARD_TESTING +freeze · stop=True
- `FE-29-senders_to_cp_60m`: If the number of different accounts that sent transfers to this payee in the 60 minutes before this one, counting this one too, is 5 or more, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "f.senders_to_cp_60m", "op": "gte", "value": 5}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `FE-30-senders_to_cp_60m`: Approve it with no fraud reason and keep checking the rest if the number of different sending accounts, this transfer included, that paid the same payee account in the 60 minutes before this one is less than 2.
  → when `{"fact": "f.senders_to_cp_60m", "op": "lt", "value": 2}` · APPROVE/NONE · stop=False
- `FE-31-payers_60m`: If the number of different accounts that sent earlier transfers to this payee in the 60 minutes before this one, not counting this one, is 3 or more, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "f.payers_60m", "op": "gte", "value": 3}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `FE-32-cust_amt_60m`: If the total amount of the customer's transfers and logins in the 60 minutes before this one is more than 100000 Taka, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "f.cust_amt_60m", "op": "gt", "value": 100000}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `FE-33-cust_amt_60m`: Hold it for the analysts as an account takeover if the sum of the amounts of this customer's earlier transfers or logins in the 60 minutes before this one is at least 50000 Taka. Once that matches, don't check any further rules.
  → when `{"fact": "f.cust_amt_60m", "op": "gte", "value": 50000}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `FE-34-dev_big_60m`: If the same device was used for 2 or more transfers or MFS cash-outs of 10000 Taka or more in the 60 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "f.dev_big_60m", "op": "gte", "value": 2}` · HOLD/MULE_ACTIVITY · stop=False
- `FE-35-dev_big_60m`: Decline it as an account takeover and don't check any further rules when the number of transfers or MFS cash-outs of at least 10000 Taka from this device in the 60 minutes before this one is more than 1.
  → when `{"fact": "f.dev_big_60m", "op": "gt", "value": 1}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `FE-36-dev_fail_30m`: When there have been 3 or more failed logins from the same device in the 30 minutes before this one, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "f.dev_fail_30m", "op": "gte", "value": 3}` · DECLINE/CARD_TESTING +freeze · stop=True
- `FE-37-dev_fail_30m`: If the number of failed logins on this device in the 30 minutes before this one is at least 2, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "f.dev_fail_30m", "op": "gte", "value": 2}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `FE-38-dev_people_60m`: Approve it with no fraud reason and keep checking the rest if the number of different customers who logged in or made transfers on the same device in the 60 minutes before this one is 2 or more.
  → when `{"fact": "f.dev_people_60m", "op": "gte", "value": 2}` · APPROVE/NONE · stop=False
- `FE-39-dev_people_60m`: If more than 3 different customers have used this device for logins or transfers in the 60 minutes before this one, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "f.dev_people_60m", "op": "gt", "value": 3}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `FE-40-devices_60m`: If the customer has logged in from 3 or more different devices in the 60 minutes before this one, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "f.devices_60m", "op": "gte", "value": 3}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `FE-41-devices_60m`: Hold it for the analysts as an account takeover if the number of different devices the customer used to log in in the 60 minutes before this one is more than 2. Once that matches, don't check any further rules.
  → when `{"fact": "f.devices_60m", "op": "gt", "value": 2}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `FE-42-failed_25m`: If the customer has failed to log in 3 or more times in the 25 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "f.failed_25m", "op": "gte", "value": 3}` · HOLD/MULE_ACTIVITY · stop=False
- `FE-43-failed_25m`: Decline it as an account takeover and don't check any further rules when the number of the customer's failed logins in the 25 minutes before this one is at least 1.
  → when `{"fact": "f.failed_25m", "op": "gte", "value": 1}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `FE-44-failed_logins_20m`: When the customer has failed to log in 2 or more times in the 20 minutes before this one, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "f.failed_logins_20m", "op": "gte", "value": 2}` · DECLINE/CARD_TESTING +freeze · stop=True
- `FE-45-failed_logins_30m`: If the number of the customer's failed logins in the 30 minutes before this event is more than 4, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "f.failed_logins_30m", "op": "gt", "value": 4}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `FE-46-failed_logins_45m`: Approve it with no fraud reason and keep checking the rest if the customer's failed logins in the 45 minutes before this event number 2 or more.
  → when `{"fact": "f.failed_logins_45m", "op": "gte", "value": 2}` · APPROVE/NONE · stop=False
- `FE-47-failed_logins_60m`: If the customer has failed to log in at least 5 times in the 60 minutes before this one, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "f.failed_logins_60m", "op": "gte", "value": 5}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `FE-48-failed_logins_60m`: If the number of failed logins by this customer in the 60 minutes before this event is less than 1, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "f.failed_logins_60m", "op": "lt", "value": 1}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `FE-49-last_memo`: Hold it for the analysts as an account takeover if the memo of the account's latest earlier transfer contains any of these, ignoring case: "gift", "loan". Once that matches, don't check any further rules.
  → when `{"fact": "f.last_memo", "op": "contains_any", "value": ["gift", "loan"]}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `FE-50-last_memo`: If the memo on the last transfer from this account is equal to "rent", hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "f.last_memo", "op": "eq", "value": "rent"}` · HOLD/MULE_ACTIVITY · stop=False
- `FE-51-last_out_memo`: Decline it as an account takeover and don't check any further rules when the memo of the account's latest earlier transfer or MFS cash-out contains any of these, ignoring case: "prize".
  → when `{"fact": "f.last_out_memo", "op": "contains_any", "value": ["prize"]}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `FE-52-last_out_memo`: When the memo on the account's last transfer or MFS cash-out is missing or null, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "f.last_out_memo", "op": "is_missing", "value": null}` · DECLINE/CARD_TESTING +freeze · stop=True
- `FE-53-last_reset_method`: If the customer's most recent password reset was done by "CALL_CENTER", then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "f.last_reset_method", "op": "eq", "value": "CALL_CENTER"}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `FE-54-last_reset_method`: Approve it with no fraud reason and keep checking the rest if the method of the customer's latest earlier password reset is one of these: "CALL_CENTER", "BRANCH".
  → when `{"fact": "f.last_reset_method", "op": "in", "value": ["CALL_CENTER", "BRANCH"]}` · APPROVE/NONE · stop=False
- `FE-55-mins_since_device_change`: If the customer's device was changed 30 minutes ago or less, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "f.mins_since_device_change", "op": "lte", "value": 30}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `FE-56-mins_since_device_change`: If the minutes since the customer's latest device change are less than 15, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "f.mins_since_device_change", "op": "lt", "value": 15}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `FE-57-mins_since_fail`: Hold it for the analysts as an account takeover if the customer's latest failed login was 10 minutes ago or less. Once that matches, don't check any further rules.
  → when `{"fact": "f.mins_since_fail", "op": "lte", "value": 10}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `FE-58-mins_since_fail`: If the minutes since the customer last failed to log in are less than 5, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "f.mins_since_fail", "op": "lt", "value": 5}` · HOLD/MULE_ACTIVITY · stop=False
- `FE-59-mins_since_login`: Decline it as an account takeover and don't check any further rules when the customer's latest successful login was more than 120 minutes ago.
  → when `{"fact": "f.mins_since_login", "op": "gt", "value": 120}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `FE-60-mins_since_login`: When the minutes since the customer last logged in successfully are at least 60, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "f.mins_since_login", "op": "gte", "value": 60}` · DECLINE/CARD_TESTING +freeze · stop=True
- `FE-61-mins_since_out`: If the account's latest outgoing payment (a transfer, MFS cash-out, card payment or bill payment) was 2 minutes ago or less, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "f.mins_since_out", "op": "lte", "value": 2}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `FE-62-mins_since_out`: Approve it with no fraud reason and keep checking the rest if the minutes since the last outgoing payment (a transfer, MFS cash-out, card payment or bill payment) from this account are less than 1.
  → when `{"fact": "f.mins_since_out", "op": "lt", "value": 1}` · APPROVE/NONE · stop=False
- `FE-63-mins_since_reset`: If the customer's password was reset 30 minutes ago or less, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "f.mins_since_reset", "op": "lte", "value": 30}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `FE-64-mins_since_reset`: If the minutes since the customer's latest password reset are less than 60, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "f.mins_since_reset", "op": "lt", "value": 60}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `FE-65-mins_since_sim_swap`: Hold it for the analysts as an account takeover if the customer's SIM was swapped 60 minutes ago or less. Once that matches, don't check any further rules.
  → when `{"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `FE-66-mins_since_sim_swap`: If the minutes since the latest SIM swap on this customer are more than 1440, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "f.mins_since_sim_swap", "op": "gt", "value": 1440}` · HOLD/MULE_ACTIVITY · stop=False
- `FE-67-new_device`: Decline it as an account takeover and don't check any further rules when the new device after the customer's latest device change is equal to "D-77".
  → when `{"fact": "f.new_device", "op": "eq", "value": "D-77"}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `FE-68-new_device`: When the device the customer moved to in their most recent earlier device change is something other than "D-1", decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "f.new_device", "op": "neq", "value": "D-1"}` · DECLINE/CARD_TESTING +freeze · stop=True
- `FE-69-out_cnt_60m`: If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the account in the 60 minutes before this one is more than 8, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "f.out_cnt_60m", "op": "gt", "value": 8}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `FE-70-out_count_10m`: Approve it with no fraud reason and keep checking the rest if the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one.
  → when `{"fact": "f.out_count_10m", "op": "gte", "value": 1}` · APPROVE/NONE · stop=False
- `FE-71-out_count_10m`: If the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 10 minutes before this one is less than 3, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "f.out_count_10m", "op": "lt", "value": 3}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `FE-72-out_count_15m`: If the account made at least 2 outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 15 minutes before this one, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "f.out_count_15m", "op": "gte", "value": 2}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `FE-73-out_count_20m`: Hold it for the analysts as an account takeover if the number of the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 20 minutes before this one is 4 or more. Once that matches, don't check any further rules.
  → when `{"fact": "f.out_count_20m", "op": "gte", "value": 4}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `FE-74-out_count_25m`: If the account has made more than 5 outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 25 minutes before this one, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "f.out_count_25m", "op": "gt", "value": 5}` · HOLD/MULE_ACTIVITY · stop=False
- `FE-75-out_count_30m`: Decline it as an account takeover and don't check any further rules when the account has made 6 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 30 minutes before this one.
  → when `{"fact": "f.out_count_30m", "op": "gte", "value": 6}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `FE-76-out_count_30m`: When the count of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from this account in the 30 minutes before this one is no more than 2, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "f.out_count_30m", "op": "lte", "value": 2}` · DECLINE/CARD_TESTING +freeze · stop=True
- `FE-77-out_new_sum_90m`: If the total amount of the account's transfers to payees it had never paid before in the 90 minutes before this one is 100000 Taka or more, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "f.out_new_sum_90m", "op": "gte", "value": 100000}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `FE-78-out_new_sum_90m`: Approve it with no fraud reason and keep checking the rest if the sum of the account's earlier transfers to new payees in the 90 minutes before this one is more than 30000 Taka.
  → when `{"fact": "f.out_new_sum_90m", "op": "gt", "value": 30000}` · APPROVE/NONE · stop=False
- `FE-79-out_sum_30m_inc`: If the total amount of the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 30 minutes before this one, counting this one too, is more than 60000 Taka, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "f.out_sum_30m_inc", "op": "gt", "value": 60000}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `FE-80-out_sum_30m_inc`: If the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 30 minutes before this one, including this one, add up to at least 80000 Taka, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "f.out_sum_30m_inc", "op": "gte", "value": 80000}` · DECLINE/MULE_ACTIVITY +freeze · stop=True
- `FE-81-out_sum_15m`: Hold it for the analysts as an account takeover if the total amount of the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 15 minutes before this one is 20000 Taka or more. Once that matches, don't check any further rules.
  → when `{"fact": "f.out_sum_15m", "op": "gte", "value": 20000}` · HOLD/ACCOUNT_TAKEOVER · stop=True
- `FE-82-out_sum_30m`: If the total amount of the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 30 minutes before this one is more than 60000 Taka, hold it for the analysts as mule activity and keep checking the rest.
  → when `{"fact": "f.out_sum_30m", "op": "gt", "value": 60000}` · HOLD/MULE_ACTIVITY · stop=False
- `FE-83-out_sum_30m`: Decline it as an account takeover and don't check any further rules when the account's earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 30 minutes before this one add up to less than 1000 Taka.
  → when `{"fact": "f.out_sum_30m", "op": "lt", "value": 1000}` · DECLINE/ACCOUNT_TAKEOVER · stop=True
- `FE-84-out_sum_60m`: When the sum of the amounts of the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 60 minutes before this one is at least 150000 Taka, decline it as card testing, freeze the account, and don't check any further rules.
  → when `{"fact": "f.out_sum_60m", "op": "gte", "value": 150000}` · DECLINE/CARD_TESTING +freeze · stop=True
- `FE-85-out_sum_90m`: If the total of the account's outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 90 minutes before this one is more than 200000 Taka, then hold it as a social engineering scam and keep checking the rest.
  → when `{"fact": "f.out_sum_90m", "op": "gt", "value": 200000}` · HOLD/SOCIAL_ENGINEERING_SCAM · stop=False
- `FE-86-tr_max_60m`: Approve it with no fraud reason and keep checking the rest if the largest transfer from the account in the 60 minutes before this one is 50000 Taka or more.
  → when `{"fact": "f.tr_max_60m", "op": "gte", "value": 50000}` · APPROVE/NONE · stop=False
- `FE-87-tr_max_60m`: If the biggest earlier transfer amount from this account in the 60 minutes before this one is less than 100 Taka, decline it as a dormant reactivation. Keep checking the rest.
  → when `{"fact": "f.tr_max_60m", "op": "lt", "value": 100}` · DECLINE/DORMANT_REACTIVATION · stop=False
- `FE-PAYERS-NOCOUNT`: If the number of different accounts that paid this payee in the 60 minutes before this one is more than 2, decline it as mule activity and freeze the account, and don’t check any further rules.
  → when `{"fact": "f.payers_60m", "op": "gt", "value": 2}` · DECLINE/MULE_ACTIVITY +freeze · stop=True **MANUAL: without 'counting this one' the reading is excl-current -> f.payers_60m; spec does not show how incl/excl is said**

## disabled (2)
- `DIS-1`: If the amount is 1 Taka or more, hold it for the analysts with no fraud reason and keep checking the rest.
  → when `{"fact": "event.amount", "op": "gte", "value": 1}` · HOLD/NONE · stop=False · enabled=false
- `DIS-2`: If the customer's SIM was swapped 5 minutes ago or less, decline it as an account takeover and don't check any further rules.
  → when `{"fact": "f.mins_since_sim_swap", "op": "lte", "value": 5}` · DECLINE/ACCOUNT_TAKEOVER · stop=True · enabled=false

## rulesets
- `RS-P03-R2` → facts_read ['f.mins_since_sim_swap', 'counterparty.is_new', 'f.out_count_10m', 'f.failed_logins_45m'] (PS 8.2 facts; RL 1.7)
- `RS-DISABLED-UNDEF` → facts_read ['account.balance'] (PS 8.2: disabled rules' facts and undefined names excluded; event.* excluded)
- `RS-EMPTY` → facts_read [] (RL 1.1 (ruleset with no rules))
