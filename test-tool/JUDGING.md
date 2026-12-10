# How we are judged, and what attacks it

From the Problem Statement, the Rule Language, Night 0 and the official rulebook.

| Dimension | Marks | What the spec demands | Attacks |
|---|---|---|---|
| Facts & features | 18 | Every fact any enabled rule reads, exact value, `null` if missing; inclusive windows; whole-night history | facts_sweep, window_edges, builtin_traps, retroactive_features |
| Rule engine | 14 | English compiled exactly; strict types; priority, stop, disabled, default | operators, strings, rule_order, wording, multi_match, fuzz |
| Concurrency | 12 | About 30 simultaneous requests, several nights at once | rush_same_account, rush_ping_pong, rush_rules, rush_many_nights |
| Out-of-order | 12 | Process by `seq`; wait 1.5 s for a missing event, then give it up; late copy is 409 `STALE_SEQ` | shuffled, stragglers, lost_events, lost_specials, late_rules_update, chaos |
| Consequences | 12 | Fraud Taka stopped, minus 1.5x the honest Taka stopped | the_crew |
| Ledger | 10 | Balances, holds, hourly hold capacity, verdicts, freezes | ledger, hold_capacity, big_money |
| Idempotency | 9 | Same `seq` gets the same answer; different payload is 409 | duplicates, mismatches |
| Validation | 7 | Exact status and code; an invalid event takes no turn | invalid_events, valid_oddities, malformed_bodies |
| Isolation | 6 | Nights never affect each other | isolation, stuck_neighbour |

Every answer within 8 s, including events held back and rulesets being compiled. No reruns.

## Traps the attacks aim at

- Six lost events in one burst: waiting 1.5 s for each in turn takes 9 s and times out all of them.
- Events that arrive while a rules update is still compiling are not lost; they must wait for it.
- `true` is not `1`, including for `amount`. In Python `isinstance(True, int)` is true.
- `first_seen: null` is valid, but a missing `first_seen` key is `MISSING_FIELD`.
- Converting times to UTC breaks `txn.hour`, calendar days and the hold-capacity hour.
- An MFS cash-out has no `device_id`, so `f.dev_big_60m` never counts one.
- `neq` and `not_in` on a missing fact are false, and a `not` around them is true.
- Bangla ring letters have two encodings that only match after NFC.
- A duplicate of `SESSION_START` must not reset the night, and one of an old rules update must not restore old rules.
- A verdict about a future event does nothing, even once that event happens.

## Gaps in the spec (ask the organisers)

1. **Several rules match.** Nothing says how decisions and reasons combine. Assumed: strictest decision wins
   (DECLINE > HOLD > APPROVE), with that decision's reasons, in evaluation order, no repeats. Venom reports differences as warnings.
2. **Uptime.** The statement says 12 Dec 10 PM; the rulebook says online and unchanged until 14 Dec 10 PM. Plan for the 14th.
3. **Submission.** The rulebook also asks for the commit hash and a README listing the tech stack and AI tools.
