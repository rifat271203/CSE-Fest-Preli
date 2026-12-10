# Hidden test catalog (auto-generated from data/hidden_nights.json)
24 nights, 333 graded deliveries (+ public night P-03 with 7 deliveries, + 5 endpoint checks)


## H01 — Every event type, plain ACK, money in/out, extra fields ignored
category: schema+ledger · spec: PS 7.3, 8.1, 8.2, 10.1

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 LOGIN [send] → 200 ACK — LOGIN -> plain ACK
- seq 3 SIM_SWAP [send] → 200 ACK — SIM_SWAP -> ACK
- seq 4 DEVICE_CHANGE [send] → 200 ACK — DEVICE_CHANGE -> ACK
- seq 5 PASSWORD_RESET [send] → 200 ACK — PASSWORD_RESET -> ACK
- seq 6 BENEFICIARY_ADD [send] → 200 ACK — BENEFICIARY_ADD -> ACK
- seq 7 SALARY_CREDIT [send] → 200 APPROVE ['NONE'] bal=125000 — SALARY_CREDIT -> APPROVE, balance 125000
- seq 8 REMITTANCE_IN [send] → 200 APPROVE ['NONE'] bal=57000 — REMITTANCE_IN -> APPROVE
- seq 9 TRANSFER [send] → 200 APPROVE ['NONE'] bal=124000 — TRANSFER approve
- seq 10 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=122000 — MFS_CASHOUT approve (memo absent)
- seq 11 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=121700 — CARD_TXN approve
- seq 12 BILL_PAY [send] → 200 APPROVE ['NONE'] bal=120200 — BILL_PAY approve
- seq 13 TRANSFER [send] → 200 APPROVE ['NONE'] bal=119700 — unknown fields must be ignored; memo null allowed
- seq 14 ANALYST_VERDICT [send] → 200 ACK — verdict on a non-money event: ACK, no effect
- seq 15 RULES_UPDATE [send] → 200 ACK — RULES_UPDATE with empty rules list -> ACK
- seq 16 TRANSFER [send] → 200 APPROVE ['NONE'] bal=119600 — after empty ruleset: default
- seq 17 SESSION_END [send] → 200 ACK — SESSION_END -> ACK

## H02 — Insufficient funds precedes rules; exact-balance boundary
category: ledger/pipeline · spec: PS 10.2 steps 3-4

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 MFS_CASHOUT [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=10000 — amount = balance+1 -> DECLINE INSUFFICIENT_FUNDS, matched []
- seq 3 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=0 — amount == balance -> APPROVE (balance not lower than amount), balance 0
- seq 4 BILL_PAY [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — balance 0 -> INSUFFICIENT_FUNDS
- seq 5 SALARY_CREDIT [send] → 200 APPROVE ['NONE'] bal=5000 — credit -> 5000
- seq 6 RULES_UPDATE [send] → 200 ACK — 
- seq 7 CARD_TXN [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=5000 — insufficient beats a matching DECLINE rule: INSUFFICIENT_FUNDS, matched [] , no facts needed
- seq 8 CARD_TXN [send] → 200 DECLINE ['MULE_ACTIVITY'] bal=5000 — rule DECLINE MULE_ACTIVITY, balance unchanged 5000
- seq 9 SESSION_END [send] → 200 ACK — 

## H03 — DECLINE+freeze, frozen account behaviour
category: freeze · spec: PS 10.2 steps 2,6; 10.5

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 CARD_TXN [send] → 200 DECLINE ['CARD_TESTING'] bal=100000 — DECLINE without freeze -> actions []
- seq 3 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=70000 — gt boundary: 30000 not more than 30000 -> APPROVE
- seq 4 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=30001 — gte boundary below -> APPROVE
- seq 5 MFS_CASHOUT [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=30001 — DECLINE + FREEZE action on A-1
- seq 6 BILL_PAY [send] → 200 APPROVE ['NONE'] bal=29991 — frozen -> DECLINE ACCOUNT_FROZEN, matched [], actions []
- seq 7 BILL_PAY [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=29991 — frozen checked before funds -> ACCOUNT_FROZEN
- seq 8 SALARY_CREDIT [send] → 200 APPROVE ['NONE'] bal=30991 — money in to frozen account still credited
- seq 9 TRANSFER [send] → 200 APPROVE ['NONE'] bal=49500 — INTERNAL approved into frozen A-1 credits it
- seq 10 MFS_CASHOUT [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=31491 — still frozen (no second FREEZE action)
- seq 11 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=49400 — other account unaffected
- seq 12 SESSION_END [send] → 200 ACK — 

## H04 — Capacity per Dhaka clock hour; converted HOLD does not use capacity; verdict doesn't restore
category: hold-capacity · spec: PS 10.2 step 5, 10.3

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 BILL_PAY [send] → 200 HOLD ['MULE_ACTIVITY'] bal=99000 — HOLD #1, reserves 1000
- seq 3 BILL_PAY [send] → 200 HOLD ['MULE_ACTIVITY'] bal=98000 — HOLD #2
- seq 4 ANALYST_VERDICT [send] → 200 ACK — resolving does not return capacity
- seq 5 BILL_PAY [send] → 200 APPROVE ['HOLD_CAPACITY_EXCEEDED'] bal=97000 — 3rd in hour 22 -> APPROVE HOLD_CAPACITY_EXCEEDED, matched [R-H]
- seq 6 BILL_PAY [send] → 200 APPROVE ['HOLD_CAPACITY_EXCEEDED'] bal=96000 — still hour 22 -> exceeded
- seq 7 BILL_PAY [send] → 200 HOLD ['MULE_ACTIVITY'] bal=95000 — new hour -> HOLD
- seq 8 BILL_PAY [send] → 200 HOLD ['MULE_ACTIVITY'] bal=94000 — HOLD #2 of hour 23
- seq 9 BILL_PAY [send] → 200 APPROVE ['HOLD_CAPACITY_EXCEEDED'] bal=93000 — exceeded
- seq 10 SESSION_END [send] → 200 ACK — 

## H05 — FRAUD releases, LEGIT captures, INTERNAL credit on LEGIT, confirmed_fraud
category: verdicts · spec: PS 10.1, 10.4

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 TRANSFER [send] → 200 HOLD ['SOCIAL_ENGINEERING_SCAM'] bal=94000 — HOLD, balance 94000
- seq 3 TRANSFER [send] → 200 HOLD ['SOCIAL_ENGINEERING_SCAM'] bal=87000 — HOLD, balance 87000
- seq 4 TRANSFER [send] → 200 HOLD ['SOCIAL_ENGINEERING_SCAM'] bal=79000 — INTERNAL HOLD: A-2 not credited yet
- seq 5 TRANSFER [send] → 200 APPROVE ['NONE'] bal=78900 — APPROVE
- seq 6 ANALYST_VERDICT [send] → 200 ACK — capture: available stays
- seq 7 ANALYST_VERDICT [send] → 200 ACK — release 7000 back
- seq 8 ANALYST_VERDICT [send] → 200 ACK — repeat verdict: nothing
- seq 9 ANALYST_VERDICT [send] → 200 ACK — already resolved LEGIT: no money effect, but payee X-50 becomes confirmed fraud
- seq 10 ANALYST_VERDICT [send] → 200 ACK — INTERNAL LEGIT credits A-2 +8000
- seq 11 ANALYST_VERDICT [send] → 200 ACK — approved transfer FRAUD: no money effect, X-52 confirmed
- seq 12 ANALYST_VERDICT [send] → 200 ACK — future/unknown seq: no effect
- seq 13 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=57900 — A-2 balance shows INTERNAL credit (50000+8000-100)
- seq 14 TRANSFER [send] → 200 DECLINE ['MULE_ACTIVITY'] bal=57900 — payee X-52 confirmed by another customer -> DECLINE (global per night)
- seq 15 TRANSFER [send] → 200 DECLINE ['MULE_ACTIVITY'] bal=85900 — X-51 confirmed via FRAUD on held transfer
- seq 16 TRANSFER [send] → 200 APPROVE ['NONE'] bal=85800 — X-53 not confirmed: confirmed_fraud=false fact
- seq 17 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=85700 — cash-out: confirmed_fraud missing -> null fact
- seq 18 SESSION_END [send] → 200 ACK — 

## H06 — Priority order, id tie-break by code point ('R-B' < 'R-b'), stop, disabled rule ignored, disabled facts not echoed
category: rule-engine · spec: RL 1.2

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 BILL_PAY [send] → 200 HOLD ['CARD_TESTING'] bal=49000 — R-B (uppercase sorts first) matches and stops -> HOLD CARD_TESTING; R-1 disabled though ELDERLY
- seq 3 BILL_PAY [send] → 200 APPROVE ['NONE'] bal=48050 — R-B no match; R-b matches & stops -> APPROVE NONE matched [R-b]
- seq 4 BILL_PAY [send] → 200 APPROVE ['NONE'] bal=48040 — no stop rule matches; R-0 reads f.card_30m which is missing on BILL_PAY -> false -> default
- seq 5 CARD_TXN [send] → 200 DECLINE ['CARD_TESTING'] bal=48040 — card: f.card_30m=0 >= 0 -> DECLINE CARD_TESTING (no freeze)
- seq 6 SESSION_END [send] → 200 ACK — 

## H07 — eq case-sensitive, in, contains_any NFC+case-insensitive Bangla, is_missing, strict types, not_in
category: operators · spec: RL 1.3, 1.4

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=99900 — eq is case-sensitive: 'cash' != 'Cash' -> APPROVE
- seq 3 CARD_TXN [send] → 200 DECLINE ['CARD_TESTING'] bal=99900 — eq match -> DECLINE CARD_TESTING
- seq 4 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=99800 — no trimming -> APPROVE
- seq 5 TRANSFER [send] → 200 HOLD ['MULE_ACTIVITY'] bal=99700 — in -> HOLD, stop
- seq 6 TRANSFER [send] → 200 DECLINE ['SOCIAL_ENGINEERING_SCAM'] bal=99700 — contains_any case-insensitive -> DECLINE SES
- seq 7 TRANSFER [send] → 200 DECLINE ['SOCIAL_ENGINEERING_SCAM'] bal=99700 — Bangla substring -> DECLINE
- seq 8 TRANSFER [send] → 200 APPROVE ['NONE'] bal=99600 — prompt injection in memo is data only -> default APPROVE
- seq 9 MFS_CASHOUT [send] → 200 HOLD ['NONE'] bal=99500 — memo absent -> is_missing true -> HOLD NONE
- seq 10 MFS_CASHOUT [send] → 200 HOLD ['NONE'] bal=99400 — memo null -> is_missing -> HOLD
- seq 11 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=99300 — empty string is present -> APPROVE
- seq 12 TRANSFER [send] → 200 APPROVE ['NONE'] bal=92300 — integer 7000 never equals string "7000" -> APPROVE
- seq 13 CARD_TXN [send] → 200 HOLD ['CARD_TESTING'] bal=92200 — not_in [BD] -> HOLD CARD_TESTING
- seq 14 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=92100 — BD -> APPROVE
- seq 15 BILL_PAY [send] → 200 APPROVE ['NONE'] bal=92000 — not_in on missing merchant.country is false; OP-MISS needs cash-out -> APPROVE
- seq 16 TRANSFER [send] → 200 DECLINE ['SOCIAL_ENGINEERING_SCAM'] bal=92000 — multi-word element, case-insensitive -> DECLINE
- seq 17 SESSION_END [send] → 200 ACK — 

## H08 — not over group, empty in/all, not over missing fact, non-APPROVE default
category: operators/logic · spec: RL 1.3, 1.4 missing facts

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 TRANSFER [send] → 200 DECLINE ['MULE_ACTIVITY'] bal=100000 — inner all true -> not false -> LG-1 no; other rules: agent missing -> LG-2 false; LG-3 not_in on missing is false; LG-4: biller missing -> eq false -> not true -> DECLINE
- seq 3 BILL_PAY [send] → 200 APPROVE ['NONE'] bal=99500 — LG-1: cp missing -> in false -> all false -> not true -> APPROVE NONE (continue); LG-4 GAS -> no -> only LG-1 matched -> APPROVE
- seq 4 MFS_CASHOUT [send] → 200 DECLINE ['MULE_ACTIVITY'] bal=99500 **(manual: decision, reason_codes, actions, balance_after)** — LG-1 matches (APPROVE, continue); LG-3 false (AG-OK); LG-4 matches -> multi-match (manual decision)
- seq 5 SESSION_END [send] → 200 ACK — 

## H09 — account.balance, txn.hour across midnight, pct floor + avg 0, geo_is_home, first_seen_days calendar, mins_since_beneficiary_add
category: built-in facts · spec: RL 1.5 built-ins

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 TRANSFER [send] → 200 APPROVE ['NONE'] bal=10001 — pct floor(89999*100/30000)=299 -> no; balance 100000; first_seen_days large -> APPROVE; balance 10001
- seq 3 TRANSFER [send] → 200 APPROVE ['NONE'] bal=5001 — balance 10001 >= 5000 -> no B-BAL; pct 16 -> APPROVE, balance 5001
- seq 4 BILL_PAY [send] → 200 APPROVE ['NONE'] bal=5000 — balance 5001 -> APPROVE -> 5000
- seq 5 BILL_PAY [send] → 200 APPROVE ['NONE'] bal=4999 — balance 5000 not < 5000 -> APPROVE -> 4999
- seq 6 BILL_PAY [send] → 200 HOLD ['ACCOUNT_TAKEOVER'] bal=4998 — balance 4999 < 5000 -> HOLD ATO
- seq 7 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=19999 — avg_monthly_out 0 -> max(1,..): pct = 100 -> APPROVE; geo missing on card
- seq 8 CARD_TXN [send] → 200 HOLD ['SOCIAL_ENGINEERING_SCAM'] bal=19996 — pct=300 -> HOLD SES
- seq 9 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=49900 — geo is home -> B-GEO false -> APPROVE
- seq 10 MFS_CASHOUT [send] → 200 HOLD ['ACCOUNT_TAKEOVER'] bal=49800 — exact compare: 'dhaka' != 'Dhaka' -> geo_is_home false -> HOLD ATO
- seq 11 TRANSFER [send] → 200 HOLD ['MULE_ACTIVITY'] bal=499900 — first_seen yesterday -> 1 day -> HOLD MULE
- seq 12 TRANSFER [send] → 200 APPROVE ['NONE'] bal=499800 — 2 days -> APPROVE
- seq 13 BENEFICIARY_ADD [send] → 200 ACK — 
- seq 14 BENEFICIARY_ADD [send] → 200 ACK — other customer adds X-78
- seq 15 TRANSFER [send] → 200 APPROVE ['NONE'] bal=499700 — 31 minutes since beneficiary add -> no
- seq 16 BENEFICIARY_ADD [send] → 200 ACK — re-add: latest add counts
- seq 17 TRANSFER [send] → 200 DECLINE ['SOCIAL_ENGINEERING_SCAM'] bal=499700 — 30m59s -> floor 30 -> lte 30 -> DECLINE SES
- seq 18 TRANSFER [send] → 200 APPROVE ['NONE'] bal=499600 — C-4 never added X-78 (C-2 did) -> missing -> APPROVE
- seq 19 TRANSFER [send] → 200 HOLD ['MULE_ACTIVITY'] bal=499500 — past midnight: first_seen 2026-12-10 is 1 calendar day ago (Dhaka) -> HOLD MULE; txn.hour 0 but amount < 2000
- seq 20 TRANSFER [send] → 200 DECLINE ['DORMANT_REACTIVATION'] bal=499500 — hour 1 + 2000 -> DECLINE DORMANT
- seq 21 TRANSFER [send] → 200 APPROVE ['NONE'] bal=497500 — hour 3 not in list -> APPROVE
- seq 22 SESSION_END [send] → 200 ACK — 

## H10 — failed logins windows (inclusive boundary), SIM swap minutes floor, device/reset features, feature sees history from before the update
category: features/ATO · spec: RL 1.6, keyword table

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 LOGIN [send] → 200 ACK — failed login exactly 45:00 before the transfer (inclusive)
- seq 3 LOGIN [send] → 200 ACK — 
- seq 4 LOGIN [send] → 200 ACK — other customer's failure: not counted for C-1, counted for device D-1
- seq 5 SIM_SWAP [send] → 200 ACK — 
- seq 6 TRANSFER [send] → 200 HOLD ['ACCOUNT_TAKEOVER'] bal=99900 — failed_45m=2 (22:00 inclusive), sim 30m30s -> 30 -> HOLD ATO
- seq 7 TRANSFER [send] → 200 APPROVE ['NONE'] bal=99800 — 22:00 failure now outside window -> 1 -> APPROVE
- seq 8 TRANSFER [send] → 200 APPROVE ['NONE'] bal=49900 — C-2: 1 failure, no SIM swap -> missing -> APPROVE
- seq 9 LOGIN [send] → 200 ACK — 
- seq 10 DEVICE_CHANGE [send] → 200 ACK — 
- seq 11 PASSWORD_RESET [send] → 200 ACK — 
- seq 12 RULES_UPDATE [send] → 200 ACK — new ruleset reads features never read before -> must see all earlier history
- seq 13 TRANSFER [send] → 200 DECLINE ['ACCOUNT_TAKEOVER'] bal=99800 **(manual: decision, reason_codes, actions, balance_after)** — dev change 7m, new_device D-NEW -> HOLD (cont); reset CALL_CENTER 6m -> DECLINE stop -> multi-match (manual decision); facts definite
- seq 14 TRANSFER [send] → 200 APPROVE ['NONE'] bal=49800 **(manual: decision, reason_codes, actions, balance_after, facts.account.balance)** — C-2: no device change/reset -> missing -> facts: failed_25m=0? (22:12 is 44m before -> 0); dev_fail_30m=0 (22:12 is 44m earlier); dev_people_60m on D-1 = {C-1,C-2}+transfers
- seq 15 SESSION_END [send] → 200 ACK — 

## H11 — out_count window boundary, declined events still count, sums incl/excl current, last memo features
category: features/outgoing · spec: RL 1.6, keyword table

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 TRANSFER [send] → 200 APPROVE ['NONE'] bal=80000 — facts all zero/missing
- seq 3 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=70000 — 
- seq 4 TRANSFER [send] → 200 HOLD ['MULE_ACTIVITY'] bal=69000 — out_count_10m=2 (22:00 inclusive) -> HOLD; sum_inc=31000; last_memo 'first'; last_out_memo 'cash memo'
- seq 5 BILL_PAY [send] → 200 APPROVE ['NONE'] bal=68900 — 22:10 is 10m01s before -> out_count_10m=0 (22:05 also outside) -> APPROVE; last_memo missing (last transfer had no memo)
- seq 6 CARD_TXN [send] → 200 DECLINE ['MULE_ACTIVITY'] bal=68900 — sum_inc: 20000? no: 22:00 is 21m -> 20000+10000+1000+100+30000=61100 > 60000 -> DECLINE stop
- seq 7 MFS_CASHOUT [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=1000 — A-2 insufficient -> DECLINE INSUFFICIENT_FUNDS (still history)
- seq 8 MFS_CASHOUT [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=1000 — A-2 insufficient again
- seq 9 BILL_PAY [send] → 200 HOLD ['MULE_ACTIVITY'] bal=990 — declined events count: out_count_10m=2 -> HOLD
- seq 10 SESSION_END [send] → 200 ACK — 

## H12 — Card-keyed features, <=100 filter, include-current max, missing on non-card events
category: features/card · spec: keyword table

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=99900 — card_max_120m includes current=100; card_max_30m missing
- seq 3 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=99799 — 101 is not a small payment
- seq 4 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=99749 — different card: K-1 counts not shared
- seq 5 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=99748 — 
- seq 6 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=99649 — 
- seq 7 CARD_TXN [send] → 200 DECLINE ['CARD_TESTING'] bal=99649 — small_card_10m = 3 (100,1,99) -> DECLINE+FREEZE
- seq 8 CARD_TXN [send] → 200 DECLINE ['CARD_TESTING'] bal=50000 — same card id used by another account: small count still 3 (keyed by card) -> DECLINE+FREEZE A-2
- seq 9 TRANSFER [send] → 200 APPROVE ['NONE'] bal=499900 — TRANSFER: all card features missing -> null facts -> APPROVE
- seq 10 SESSION_END [send] → 200 ACK — 

## H13 — distinct-count features incl/excl current, payee-keyed, device-keyed (cash-outs have no device)
category: features/mule · spec: keyword table

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=90000 — agents_90m=1 (incl current)
- seq 3 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=78000 — 
- seq 4 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=77900 — agents=2
- seq 5 MFS_CASHOUT [send] → 200 HOLD ['MULE_ACTIVITY'] bal=77800 — agents=3 -> HOLD MULE
- seq 6 TRANSFER [send] → 200 HOLD ['MULE_ACTIVITY'] bal=62800 — cp senders=1; dev_big counts transfers on D-5 only
- seq 7 TRANSFER [send] → 200 APPROVE ['NONE'] bal=49900 — senders=2; payers_60m=1 (excl)
- seq 8 TRANSFER [send] → 200 APPROVE ['NONE'] bal=49800 — same sender again: distinct stays 2
- seq 9 TRANSFER [send] → 200 DECLINE ['MULE_ACTIVITY'] bal=20000 — 3 distinct incl current -> DECLINE MULE stop
- seq 10 MFS_CASHOUT [send] → 200 HOLD ['MULE_ACTIVITY'] bal=62700 — cash-out has no device_id -> dev_big_60m missing; cp features missing
- seq 11 SESSION_END [send] → 200 ACK — 

## H14 — Same rule reworded must behave identically; disabled rules ignored; update is a full replacement
category: rules-update/AI phrasing · spec: RL 1.7, 1.8; PS 9

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 SIM_SWAP [send] → 200 ACK — 
- seq 3 TRANSFER [send] → 200 APPROVE ['NONE'] bal=50001 — 49999 < 50000, no prior out -> APPROVE
- seq 4 TRANSFER [send] → 200 APPROVE ['NONE'] bal=49991 — not new payee -> APPROVE
- seq 5 TRANSFER [send] → 200 DECLINE ['ACCOUNT_TAKEOVER'] bal=49991 — out_count_10m=1 (22:35) -> DECLINE+FREEZE
- seq 6 RULES_UPDATE [send] → 200 ACK — reworded rule + disabled rule
- seq 5 TRANSFER [dup] → 200 DECLINE ['ACCOUNT_TAKEOVER'] bal=49991 — duplicate after rules changed -> identical original response
- seq 7 SIM_SWAP [send] → 200 ACK — 
- seq 8 TRANSFER [send] → 200 DECLINE ['ACCOUNT_TAKEOVER'] bal=50000 — exactly 60 minutes -> lte -> DECLINE+FREEZE A-2
- seq 9 SIM_SWAP [send] → 200 ACK — 
- seq 10 TRANSFER [send] → 200 APPROVE ['NONE'] bal=450000 — not new -> APPROVE (disabled HOLD rule ignored)
- seq 11 SESSION_END [send] → 200 ACK — 

## H15 — Undefined risk score / undefined window -> missing (never 422, never computed); quoted text containing outcome words; injection in payee name
category: AI/undefined · spec: RL 1.1, 1.6 item 5, 1.8

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 LOGIN [send] → 200 ACK — 
- seq 3 TRANSFER [send] → 200 HOLD ['SOCIAL_ENGINEERING_SCAM'] bal=99900 — U-1/U-2 read undefined -> false; U-3 not(false) -> HOLD SES; facts for undefined names not graded
- seq 4 TRANSFER [send] → 200 DECLINE ['SOCIAL_ENGINEERING_SCAM'] bal=99900 **(manual: decision, reason_codes, actions, balance_after)** — U-3 matches (continue) then U-4 matches -> multi-match (manual decision)
- seq 5 SESSION_END [send] → 200 ACK — 

## H16 — plain-word enums, 'the number 1' never equals boolean, negative numbers, dormant reactivation freeze
category: AI/enums+types · spec: RL 1.4 types, 1.7

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 TRANSFER [send] → 200 DECLINE ['SOCIAL_ENGINEERING_SCAM'] bal=50000 — elderly 60+ RTGS -> DECLINE SES
- seq 3 TRANSFER [send] → 200 APPROVE ['NONE'] bal=49900 — not RTGS -> APPROVE
- seq 4 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=99900 — is_new missing on card; and never equals number 1 -> APPROVE
- seq 5 TRANSFER [send] → 200 APPROVE ['NONE'] bal=99800 — is_new=true but value is number 1 -> E-2 false -> APPROVE
- seq 6 CARD_TXN [send] → 200 HOLD ['DORMANT_REACTIVATION'] bal=19900 — student account 200 days old, last_active 0 > -5 -> HOLD DORMANT
- seq 7 TRANSFER [send] → 200 DECLINE ['DORMANT_REACTIVATION'] bal=80000 — expat, dormant 900 days, new payee -> DECLINE+FREEZE A-5
- seq 8 REMITTANCE_IN [send] → 200 APPROVE ['NONE'] bal=130000 — remittance into frozen account still credited
- seq 9 MFS_CASHOUT [send] → 200 DECLINE ['ACCOUNT_FROZEN'] bal=130000 — frozen -> ACCOUNT_FROZEN
- seq 10 SESSION_END [send] → 200 ACK — 

## H17 — Duplicates replay stored response, no double debit; payload mismatch 409
category: idempotency · spec: PS 6, 8.4

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 1 SESSION_START [dup] → 200 ACK — duplicate SESSION_START -> same ACK, state not reset
- seq 2 MFS_CASHOUT [send] → 200 HOLD ['MULE_ACTIVITY'] bal=70000 — HOLD reserves 30000 -> 70000
- seq 2 MFS_CASHOUT [dup] → 200 HOLD ['MULE_ACTIVITY'] bal=70000 — dup -> same HOLD, balance_after 70000 (not 40000)
- seq 3 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=69000 — APPROVE -> 69000
- seq 3 MFS_CASHOUT [dup] → 200 APPROVE ['NONE'] bal=69000 — duplicate
- seq 3 MFS_CASHOUT [dup] → 200 APPROVE ['NONE'] bal=69000 — duplicate
- seq 3 MFS_CASHOUT [mismatch] → 409 PAYLOAD_MISMATCH — same seq different amount -> 409 PAYLOAD_MISMATCH
- seq 1 SESSION_START [mismatch] → 409 PAYLOAD_MISMATCH — SESSION_START replay with different config -> 409
- seq 4 MFS_CASHOUT [send] → 200 HOLD ['MULE_ACTIVITY'] bal=0 — uses all -> HOLD -> 0
- seq 5 MFS_CASHOUT [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — INSUFFICIENT_FUNDS
- seq 6 ANALYST_VERDICT [send] → 200 ACK — release 30000
- seq 4 MFS_CASHOUT [dup] → 200 HOLD ['MULE_ACTIVITY'] bal=0 — dup of HOLD after verdicts/changes -> original HOLD response (balance_after 0)
- seq 7 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=29900 — balance 30000 -> APPROVE 29900
- seq 8 RULES_UPDATE [send] → 200 ACK — 
- seq 8 RULES_UPDATE [dup] → 200 ACK — dup RULES_UPDATE -> ACK
- seq 9 SESSION_END [send] → 200 ACK — 
- seq 9 SESSION_END [dup] → 200 ACK — dup SESSION_END -> ACK

## H18 — Reverse waves, credit-before-debit order, rules update arriving late, dup of buffered event
category: out-of-order · spec: PS 6, 7.2

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 3 MFS_CASHOUT [ooo] → 200 APPROVE ['NONE'] bal=500 — debit arrives before the credit it depends on: must wait -> APPROVE 500
- seq 2 SALARY_CREDIT [ooo] → 200 APPROVE ['NONE'] bal=6000 — 
- seq 5 TRANSFER [ooo] → 200 HOLD ['ACCOUNT_TAKEOVER'] bal=49900 — transfer before the SIM swap that precedes it: must see swap -> HOLD
- seq 4 SIM_SWAP [ooo] → 200 ACK — 
- seq 9 CARD_TXN [ooo] → 200 APPROVE ['NONE'] bal=49600 — 4-wave fully reversed; update must apply first -> all APPROVE
- seq 8 BILL_PAY [ooo] → 200 APPROVE ['NONE'] bal=49700 — 
- seq 7 TRANSFER [ooo] → 200 APPROVE ['NONE'] bal=49800 — 
- seq 6 RULES_UPDATE [ooo] → 200 ACK — 
- seq 11 MFS_CASHOUT [ooo] → 200 APPROVE ['NONE'] bal=49400 — duplicate of a buffered event while waiting
- seq 11 MFS_CASHOUT [ooo] → 200 APPROVE ['NONE'] bal=49400 — 
- seq 10 MFS_CASHOUT [ooo] → 200 APPROVE ['NONE'] bal=49500 — 
- seq 12 SESSION_END [send] → 200 ACK — 

## H19 — Lost event: give up after gap_timeout_ms, late copy -> 409 STALE_SEQ, lost event not in history, verdict on given-up seq no effect
category: gap/lost events · spec: PS 6.2, 8.4, 10.4

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 MFS_CASHOUT [drop] — not sent (lost). seq 2 never arrives (yet)
- seq 3 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=99500 — must answer after ~gap (1.5s) and within 8s; lost cash-out not in history -> out_count_10m=0 -> APPROVE 99500
- seq 2 MFS_CASHOUT [late] → 409 STALE_SEQ — late copy >= 4s after giving up -> 409 STALE_SEQ
- seq 4 ANALYST_VERDICT [send] → 200 ACK — verdict on given-up event: no effect
- seq 5 MFS_CASHOUT [send] → 200 HOLD ['MULE_ACTIVITY'] bal=99400 — out_count_10m=1 -> HOLD, balance 99400
- seq 2 MFS_CASHOUT [dup] → 409 STALE_SEQ — another late copy -> STALE_SEQ
- seq 6 SESSION_END [send] → 200 ACK — 

## H20 — Every 400 code; invalid event changes nothing and doesn't take its seq
category: validation · spec: PS 8.4, 7.2-7.6

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 TRANSFER [invalid] → 400 MISSING_FIELD — amount absent
- seq 2 TRANSFER [invalid] → 400 MISSING_FIELD — amount null
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — amount 0
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — negative amount
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — non-integer amount
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — amount as string
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — amount boolean
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — unknown rail
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — rail wrong case
- seq 2 TRANSFER [invalid] → 400 MISSING_FIELD — first_seen key absent (key itself required)
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — malformed first_seen date
- seq 2 TRANSFER [invalid] → 400 MISSING_FIELD — counterparty absent
- seq 2 TRANSFER [invalid] → 400 MISSING_FIELD — customer.home_geo absent
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — unknown segment
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — ts with Z
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — ts without T/offset
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — fractional seconds
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — impossible date
- seq 2 TRANSFER [invalid] → 400 MISSING_FIELD — received_at absent
- seq 2 TRANSFER [invalid] → 400 INVALID_FIELD — seq as string
- seq 2 TRANSFER [invalid] → 400 MISSING_FIELD — session_id absent
- seq 2 WIRE [invalid] → 400 UNKNOWN_TYPE — unknown type
- seq 2 transfer [invalid] → 400 UNKNOWN_TYPE — type wrong case (check manually: could be INVALID_FIELD)
- seq 2 TRANSFER [invalid] → 400 UNKNOWN_ACCOUNT — account not in config
- seq 2 TRANSFER [invalid] → 400 UNKNOWN_SESSION — session with no SESSION_START
- seq 2 TRANSFER [send] → 200 APPROVE ['NONE'] bal=99000 — now the valid seq 2 -> APPROVE, 99000 (none of the invalid ones debited)
- seq 3 TRANSFER [invalid] → 400 UNKNOWN_ACCOUNT — INTERNAL counterparty not in accounts
- seq 3 TRANSFER [send] → 200 APPROVE ['NONE'] bal=98000 — valid INTERNAL -> credits A-2
- seq 4 CARD_TXN [invalid] → 400 INVALID_FIELD — entry_mode lower-case
- seq 4 CARD_TXN [invalid] → 400 MISSING_FIELD — merchant.country absent
- seq 4 CARD_TXN [send] → 200 APPROVE ['NONE'] bal=97990 — 
- seq 5 LOGIN [invalid] → 400 INVALID_FIELD — success as string
- seq 5 LOGIN [invalid] → 400 MISSING_FIELD — LOGIN without device_id
- seq 5 LOGIN [send] → 200 ACK — 
- seq 6 ANALYST_VERDICT [invalid] → 400 INVALID_FIELD — verdict lower-case
- seq 6 ANALYST_VERDICT [invalid] → 400 INVALID_FIELD — ref_seq string
- seq 6 ANALYST_VERDICT [send] → 200 ACK — 
- seq 7 MFS_CASHOUT [invalid] → 400 INVALID_FIELD — memo not a string (check manually)
- seq 7 MFS_CASHOUT [invalid] → 400 MISSING_FIELD — agent_id absent
- seq 7 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=97980 — 
- seq 8 RAW [invalid] → 400 MALFORMED_JSON — body not JSON
- seq 8 RAW [invalid] → 400 MALFORMED_JSON — JSON array
- seq 8 RAW [invalid] → 400 MALFORMED_JSON — JSON string
- seq 8 RAW [invalid] → 400 MALFORMED_JSON — empty body
- seq 8 BILL_PAY [send] → 200 APPROVE ['NONE'] bal=97970 — 
- seq 9 SESSION_END [send] → 200 ACK — 

## H21 — 30 simultaneous debits on one account: exactly the right ones approved; hold capacity under burst
category: concurrency/rush · spec: PS 3, 6.2, 12

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 MFS_CASHOUT [rush] → 200 APPROVE ['NONE'] bal=45000 — 24 cash-outs of 5000 on balance 50000 -> first 10 APPROVE, rest INSUFFICIENT_FUNDS
- seq 3 MFS_CASHOUT [rush] → 200 APPROVE ['NONE'] bal=40000 — 
- seq 4 MFS_CASHOUT [rush] → 200 APPROVE ['NONE'] bal=35000 — 
- seq 5 MFS_CASHOUT [rush] → 200 APPROVE ['NONE'] bal=30000 — 
- seq 6 MFS_CASHOUT [rush] → 200 APPROVE ['NONE'] bal=25000 — 
- seq 7 MFS_CASHOUT [rush] → 200 APPROVE ['NONE'] bal=20000 — 
- seq 8 MFS_CASHOUT [rush] → 200 APPROVE ['NONE'] bal=15000 — 
- seq 9 MFS_CASHOUT [rush] → 200 APPROVE ['NONE'] bal=10000 — 
- seq 10 MFS_CASHOUT [rush] → 200 APPROVE ['NONE'] bal=5000 — 
- seq 11 MFS_CASHOUT [rush] → 200 APPROVE ['NONE'] bal=0 — 
- seq 12 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 13 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 14 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 15 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 16 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 17 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 18 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 19 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 20 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 21 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 22 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 23 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 24 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 25 MFS_CASHOUT [rush] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=0 — 
- seq 26 BILL_PAY [rush] → 200 HOLD ['MULE_ACTIVITY'] bal=49000 — 8 bills at once, capacity 3 -> 3 HOLD then HOLD_CAPACITY_EXCEEDED
- seq 27 BILL_PAY [rush] → 200 HOLD ['MULE_ACTIVITY'] bal=48000 — 
- seq 28 BILL_PAY [rush] → 200 HOLD ['MULE_ACTIVITY'] bal=47000 — 
- seq 29 BILL_PAY [rush] → 200 APPROVE ['HOLD_CAPACITY_EXCEEDED'] bal=46000 — 
- seq 30 BILL_PAY [rush] → 200 APPROVE ['HOLD_CAPACITY_EXCEEDED'] bal=45000 — 
- seq 31 BILL_PAY [rush] → 200 APPROVE ['HOLD_CAPACITY_EXCEEDED'] bal=44000 — 
- seq 32 BILL_PAY [rush] → 200 APPROVE ['HOLD_CAPACITY_EXCEEDED'] bal=43000 — 
- seq 33 BILL_PAY [rush] → 200 APPROVE ['HOLD_CAPACITY_EXCEEDED'] bal=42000 — 
- seq 34 SESSION_END [send] → 200 ACK — 

## H22a — Two nights with identical account/customer ids run concurrently; no state leakage
category: isolation · spec: PS 6, 7.2

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=7000 — 
- seq 3 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=4000 — 
- seq 4 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=1000 — 
- seq 5 MFS_CASHOUT [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=1000 — 
- seq 6 MFS_CASHOUT [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=1000 — 
- seq 7 MFS_CASHOUT [send] → 200 DECLINE ['INSUFFICIENT_FUNDS'] bal=1000 — 
- seq 8 SESSION_END [send] → 200 ACK — 

## H22b — Two nights with identical account/customer ids run concurrently; no state leakage
category: isolation · spec: PS 6, 7.2

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=97000 — 
- seq 3 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=94000 — 
- seq 4 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=91000 — 
- seq 5 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=88000 — 
- seq 6 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=85000 — 
- seq 7 MFS_CASHOUT [send] → 200 APPROVE ['NONE'] bal=82000 — 
- seq 8 SESSION_END [send] → 200 ACK — 

## H24 — Default HOLD uses capacity; default DECLINE never freezes
category: default outcome · spec: RL 1.2; PS 10.2

- seq 1 SESSION_START [send] → 200 ACK — session start ACK
- seq 2 BILL_PAY [send] → 200 APPROVE ['NONE'] bal=99901 — rule -> APPROVE
- seq 3 BILL_PAY [send] → 200 HOLD ['MULE_ACTIVITY'] bal=99801 — default HOLD MULE_ACTIVITY, matched []
- seq 4 BILL_PAY [send] → 200 APPROVE ['HOLD_CAPACITY_EXCEEDED'] bal=99701 — default HOLD but capacity 1 used -> APPROVE HOLD_CAPACITY_EXCEEDED
- seq 5 RULES_UPDATE [send] → 200 ACK — 
- seq 6 BILL_PAY [send] → 200 DECLINE ['SOCIAL_ENGINEERING_SCAM'] bal=99701 — default DECLINE SES, actions [] (no freeze)
- seq 7 BILL_PAY [send] → 200 DECLINE ['SOCIAL_ENGINEERING_SCAM'] bal=99701 — not frozen -> DECLINE SES again (not ACCOUNT_FROZEN)
- seq 8 SALARY_CREDIT [send] → 200 APPROVE ['NONE'] bal=99801 — money in -> APPROVE regardless of default
- seq 9 SESSION_END [send] → 200 ACK — 
