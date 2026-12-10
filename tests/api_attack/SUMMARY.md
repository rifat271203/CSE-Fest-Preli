# Night Watch: spec summary, test coverage, ambiguities

## What the API must do (plain English)
Build one HTTPS service for a bank's live fraud-rule engine. The grader streams the events of many small "nights" (sessions), and the service answers each one synchronously.
- `GET /health` returns 200 with `{"status":"ok"}`. The grader waits up to 90 s for it.
- `POST /decide` takes one event (login, SIM swap, transfer, cash-out, card payment, bill, salary, remittance, analyst verdict, rules update, session start or end) and returns one JSON decision within 8 s.
- The service keeps each night's state separately: balances, holds, freezes, and the history of events.
- Fraud rules arrive as **plain English** sentences. The service has to turn each one into an exact rule, using the keyword table of facts and features, and run it on every money-out event. The rules can be replaced mid-night.
- Events can arrive out of order, duplicated, late, or not at all. The service must put them back in seq order, replay the stored answer for a duplicate, give up on a missing seq after `gap_timeout_ms` (1500 ms), and answer a late copy of a given-up seq with 409 STALE_SEQ.
- Money must stay exactly right under bursts of about 30 concurrent requests on the same account.

## Endpoints
| Method | Path | Contract |
|---|---|---|
| GET | /health | 200 `{"status":"ok"}` |
| POST | /decide | 200 `{decision, reason_codes, matched_rules, actions, balance_after (money only), facts (if rules ran), explanation (money)}`, or 400/409 `{"error":CODE}`, or 422 `{"error":"COMPILATION_FAILED"}` (SESSION_START/RULES_UPDATE only, never the expected answer) |

## Key rules (with spec refs)
- Non-money event, or SESSION_START/RULES_UPDATE that compiled: exactly `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}` (PS 8.2).
- Pipeline (PS 10.2): 1 money in → APPROVE ["NONE"]; 2 frozen → DECLINE ["ACCOUNT_FROZEN"]; 3 balance < amount → DECLINE ["INSUFFICIENT_FUNDS"]; 4 rules; 5 HOLD over hourly capacity → APPROVE ["HOLD_CAPACITY_EXCEEDED"] (matched_rules kept); 6 DECLINE plus a matched DECLINE rule with freeze → FREEZE action; 7 apply the money effect and store.
- APPROVE debits, HOLD reserves (lowers available balance), DECLINE changes nothing. Money in is always credited, frozen or not. An approved INTERNAL transfer credits the receiver at once; a held one credits it only on LEGIT.
- Verdicts (PS 10.4): on an open HOLD, FRAUD releases and LEGIT captures. Anything else has no money effect. A FRAUD verdict on any processed TRANSFER marks the payee as confirmed fraud for the rest of the night.
- Capacity (PS 10.3) is counted per Dhaka clock hour of the event's ts. Only final HOLDs count, and resolving a hold doesn't give capacity back.
- Rules (RL 1.2): enabled rules only, sorted by priority, ties broken by id in code-point order. A matched rule with stop ends evaluation. With no match, the default decides.
- Operators (RL 1.4): strict types, no bool/number mixing. A missing fact makes every leaf false except is_missing, and `not` flips that to true. contains_any uses NFC normalisation and lower case. An empty `in` is false, an empty `not_in` is true, an empty `all` is true and an empty `any` is false.
- Facts (PS 8.2): every built-in and feature that an **enabled** live rule reads, with null when missing. event.* fields are not echoed.
- Features (RL 1.6): history is every valid, non-duplicate processed event of any decision. The window [t−W, t] includes both ends. "Minutes since" is floored. Each feature has its own key and its own include-current flag. Features first read after an update still see earlier history. Anything the table doesn't define counts as missing, and the service must never compute it itself.
- Errors (PS 8.4): MALFORMED_JSON, MISSING_FIELD (absent or null), INVALID_FIELD, UNKNOWN_TYPE, UNKNOWN_SESSION, UNKNOWN_ACCOUNT → 400. PAYLOAD_MISMATCH and STALE_SEQ → 409. A 400 changes nothing and doesn't use up its seq.
- Timing: 8 s per request, gap timeout 1500 ms, out-of-order stagger ≤100 ms, a late copy arrives ≥4 s after its slot was given up, bursts of about 30.

## Test inventory
- **Public:** night P-03 with 7 deliveries, including one out-of-order wave. The reference engine reproduces every expected body (`verify_public.py`).
- **Hidden-style:** 24 nights with 333 graded deliveries, plus 5 endpoint checks (health, wrong methods, unknown path, wrong content type).

| Category | Deliveries | What it attacks |
|---|---|---|
| schema+ledger (H01) | 17 | every event type, plain ACK, money in/out, unknown extra fields ignored, memo null/absent, empty ruleset |
| ledger/pipeline (H02) | 9 | amount == balance boundary, INSUFFICIENT_FUNDS before rules |
| freeze (H03) | 12 | freeze vs non-freeze DECLINE, frozen before funds, money in to frozen account, INTERNAL into frozen account |
| hold-capacity (H04) | 10 | capacity per clock hour, 22:59:59/23:00:00 boundary, verdict doesn't restore capacity |
| verdicts (H05) | 18 | LEGIT/FRAUD, repeat, already resolved, verdict on approved transfer, future seq, INTERNAL LEGIT credit, confirmed_fraud across customers |
| rule-engine (H06) | 6 | priority, code-point tie-break ('R-B' < 'R-b'), stop, disabled rules and their facts |
| operators (H07) | 17 | eq case/space-exact, in, not_in, contains_any with Bangla/case, is_missing (absent/null/""), string "7000" vs 7000, prompt injection in memo |
| operators/logic (H08) | 5 | `not` over a group, empty lists/groups, `not` over a missing fact, non-APPROVE default |
| built-in facts (H09) | 22 | account.balance boundary, txn.hour across midnight, pct floor with avg 0, geo exact match, first_seen_days on the calendar, beneficiary-add minutes (latest add, same customer only) |
| features/ATO (H10) | 15 | failed-login windows with inclusive 45:00 edge, SIM-swap floor, device/reset/login features, features first read after an update |
| features/outgoing (H11) | 10 | out_count edge at 10:01, declined events still count, sums incl/excl current, last memos |
| features/card (H12) | 10 | card-keyed counts/max, ≤100 filter, max including current, card features missing on transfers |
| features/mule (H13) | 11 | distinct agents/senders incl/excl current, payee key, device key (cash-outs have no device) |
| rules-update/AI phrasing (H14) | 12 | P-03 rule in two wordings, 60-minute lte edge, duplicate after a rules change, disabled rule |
| AI/undefined (H15) | 5 | undefined "risk score" and undefined window → missing (not 422, not computed), outcome words inside a quoted string, injection in payee name |
| AI/enums+types (H16) | 10 | plain-word enums ("elderly", "aged 60 or more", "by RTGS", "online"), "the number 1" vs a boolean, negative numbers, dormant freeze |
| idempotency (H17) | 18 | duplicates of START/money/UPDATE/END, no double debit, 409 PAYLOAD_MISMATCH |
| out-of-order (H18) | 13 | debit before the credit it needs, transfer before its SIM swap, a fully reversed 4-wave including RULES_UPDATE, a duplicate of a buffered event |
| gap/lost events (H19) | 7 | lost seq given up after the gap, late copy → STALE_SEQ, lost event not in history, verdict on a given-up seq |
| validation (H20) | 47 | every 400 code: amount 0/-5/10.5/"1000"/true, enums, first_seen key absent/malformed, timestamps (Z, no offset, fractional, impossible date), seq type, unknown type/session/account, INTERNAL unknown counterparty, malformed/array/string/empty body; invalid events must not change state |
| concurrency/rush (H21) | 34 | 24 simultaneous debits on one account, 8 simultaneous HOLDs with capacity 3 |
| isolation (H22a/b) | 16 | two concurrent nights with identical account/customer ids and different balances |
| default outcome (H24) | 9 | default HOLD uses capacity, default DECLINE never freezes |
| endpoints | 5 | /health body, GET /decide, POST /health, unknown path, text/plain content type |

The runner also runs nights in parallel (`--parallel`, default 4), which tests isolation and concurrency across sessions. `--repeat N` replays every night N times in fresh sessions to check that the AI rule translation gives the same answers each time.

## Spec ambiguities (tests that touch these are marked "manual" or left out)
1. **More than one rule matches with different outcomes.** The spec never says how the final decision and reason_codes are combined (most severe? first matched? reasons of every matched rule?). PS 10.2 step 6 ("final decision is DECLINE and any matched DECLINE rule has freeze") suggests several rules can match. The reference uses the most severe decision, with the reasons of the rules that have that decision. Tests that hit this (H08 seq 4, H10 seq 13, H15 seq 4) mark decision, reason_codes, actions and balance_after as MANUAL. matched_rules and facts are still checked strictly. Later money events in the same night have their balances marked manual.
2. **Where the gap timeout is measured from.** It could start when the later event arrives or when the slot became the next one awaited. The stub uses the waiting request's arrival time. Only "answered within 8 s, then STALE_SEQ for the late copy" is checked strictly.
3. **Duplicates with a different received_at.** The spec says duplicates have the same payload. Whether received_at should count toward a PAYLOAD_MISMATCH isn't stated, so it isn't tested.
4. **Validation precedence**, for example a wrong-case type ("transfer"): UNKNOWN_TYPE or INVALID_FIELD? The suite expects UNKNOWN_TYPE (it's flagged in the note). memo:123 is expected to be INVALID_FIELD. The grader promises exactly one problem per invalid event.
5. **Events after SESSION_END**, a SESSION_START with seq ≠ 1, and negative account_age_days aren't defined. They aren't tested.
6. **Missing fact keys versus null.** The spec says to send null for a missing value. When a fact is expected to be null and the key is absent, the runner records a WARN, not a FAIL.
7. **Wrong HTTP methods and unknown paths** aren't defined. The runner only reports them (any 4xx passes).
8. **counterparty.confirmed_fraud from a FRAUD verdict on a transfer that was never processed** (lost or future): the payee can't be known, so it's treated as no effect.
9. **The `explanation` text** isn't scored. The runner only warns when it's missing on a money event.
10. **A 422 is never the expected answer.** If the team returns 422 on any SESSION_START or RULES_UPDATE in this suite, that means their parser failed on valid English.
