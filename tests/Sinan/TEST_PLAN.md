# Night Watch — test plan

625 pytest tests that try to break the service on every graded dimension, plus the hidden-night
behaviour the public Night 0 never shows. Expected answers come from two places: hand-worked values
in the tests, and a reference model of the spec (`tests/Sinan/support/oracle.py` and
`tests/Sinan/support/reference_app.py`) used for randomized nights.

## Running it

Start pytest from this folder so its options (`--target`, `--llm`, ...) exist:

```powershell
uv run pytest tests/Sinan                                  # against ./app, in-process (the default target)
uv run pytest tests/Sinan --target reference               # against the reference model (checks the tests themselves)
uv run pytest tests/Sinan --target live --live-url https://<deployed-url>   # against the deployment
uv run pytest tests/Sinan -m "not slow"                    # fast loop while coding (skips the multi-second tests)
uv run pytest tests/Sinan/test_features.py -x              # one dimension, stop at the first failure
uv run pytest tests/Sinan --llm -k llm_compiler            # the real compiler (spends OpenRouter credit)
uv run pytest tests/Sinan --fuzz-seeds 50 --fuzz-events 200 -k fuzz   # longer fuzzing
uv run --with pytest-timeout pytest tests/Sinan            # adds a 180 s hard timeout per test
```

A plain `uv run pytest` runs the team's tests and these together (target `app`); set `NW_TARGET`
or `NW_BASE_URL` to change the target there.

Markers: `slow`, `perf`, `fuzz`, `llm` (skipped without `--llm`), `fake_rules` (skipped on `live`),
`live_only`, `ambiguous`. Every request has the grader's 8 s limit plus 0.5 s. This folder changes
nothing in `pyproject.toml`: its conftest registers its own markers and runs its `async def` tests
on anyio.

## How the app is hooked in

Most tests inject rules that are already compiled, so they never call the LLM:

* `app/main.py` exposes the FastAPI `app` with `GET /health` and `POST /decide`.
* The tests replace `app.compiler.llm.compile_rule(text) -> {"when", "then", "stop"}` (the LLM
  fallback behind the hand-written parser) with a fake. The app looks it up as a module attribute
  at call time, so this works. Set `NW_COMPILER_HOOK=module:function` to point somewhere else.
* `--llm` tests call the whole real path, `app.compiler.compile_text` (parser first, then the LLM);
  override with `NW_LLM_ENTRY=module:function`.

The fake compiler understands `@json:{...}` (that exact rule), `@fail` (raise, which should give
422), `@sleep:S:<text>` (slow, to stand in for the LLM's ~3 s) and the English texts in
`tests/Sinan/support/catalog.py`. The parser declines `@...` texts, so they reach the fake; the
English catalog texts may be parsed by the team's parser directly, which tests the parser too.

## Map of the suite

| File | Dimension (marks) | What it attacks | Tests |
|---|---|---|---|
| `test_night0.py` | all | public night replayed exactly, in order, twice, reversed, shuffled with duplicates, 6 copies at once | 7 |
| `test_validation.py` | Validation (7) | every required field absent/null per type, 60+ wrong types and formats, bodies that aren't JSON, NaN/Infinity, unknown type/session/account, valid edge cases that must not be rejected, invalid events not changing state or taking a turn, never 422 | 310 |
| `test_idempotency.py` | Idempotency (9) | duplicates after rules/balance/freeze changed, concurrent duplicate storm, PAYLOAD_MISMATCH on every field, duplicate 422s and 400s | 17 |
| `test_ordering.py` | Out-of-order (12) | reversed waves, RULES_UPDATE overtaken, patience, gap give-up and STALE_SEQ, 5 lost in a row inside 8 s, gap from config, one night's gap not blocking another, 422 taking its turn | 18 |
| `test_ledger.py` | Ledger (10) | holds reserve, freezes, credits into frozen accounts, INTERNAL credit rules for approve/hold/decline/capacity, verdict twice, verdict on non-holds, integers past 2^53 | 22 |
| `test_pipeline.py` | Consequences (12) | hold capacity per Dhaka hour across midnight, default HOLD/DECLINE, freeze rules, confirmed-fraud payees | 12 |
| `test_rule_engine.py` | Rule engine (14) | 78 operator/type/missing-value cases, NFC Bangla, casefold trap, priority + code-point id order, stop, disabled, default | 87 |
| `test_features.py` | Facts (18) | every `f.*` keyword with hand-worked values, window edges to the second, keys (account/customer/card/device/payee), current-event rule, declined and frozen events in history | 26 |
| `test_facts_echo.py` | Facts (18) | exactly which facts are echoed: after a stop rule, short-circuited leaves, disabled rules, no `event.*`, `{}` when rules were never reached | 14 |
| `test_rules_lifecycle.py` | Rule engine + Concurrency | failed SESSION_START/RULES_UPDATE, replacement, parallel compile inside 8 s, compiling not blocking other nights, no recompiling for duplicates | 12 |
| `test_concurrency.py` | Concurrency (12) | 30-request rushes, overdraw races, INTERNAL ping-pong, 8 nights at once, 20 simultaneous starts, held-back rush, load under 8 s | 9 |
| `test_isolation.py` | Isolation (6) | same ids across nights: balances, rules, freezes, capacity, fraud payees, seq numbers, history, exact session ids | 9 |
| `test_fuzz_differential.py` | all | random nights (all 15 event types, random nested rules) vs the reference: in order, waves with duplicates, lost events, 4 nights in parallel | 30 |
| `test_performance.py` | — | p99 latency on a 400-event night that reads all ~50 facts | 2 |
| `test_ambiguities.py` | — | the spec gaps below | 12 |
| `test_llm_compiler.py` | Rule engine + Facts | real compiler on 36 texts: same outcome/stop, same echoed facts, conditions agree on 3000 random fact assignments, < 6 s | 38 |

## Predicted hidden cases

The public night shows only the format. Hidden nights use other rulesets and thresholds, so they
will almost certainly include:

* **Rules**: `neq`/`not_in` on a missing fact (false), `not` around them (true), empty `in`/`not_in`/
  `contains_any`, `contains_any` with `""`, mixed case and Bangla with combining marks,
  `bool` vs `1`, string numbers, undefined keywords (`f.risk_score`, `f.failed_logins_50m`,
  `f.out_count_60m` — only `f.out_cnt_60m` exists), nesting up to 5 levels, ties in priority broken
  by code point (`R-10` before `R-9`, `R-B` before `R-b`), stop rules that don't match, disabled
  rules, a whitelist APPROVE with stop.
* **Features**: events exactly on the window's edge, windows across midnight, "current event counts"
  features (`senders_15m`, `cp_senders_30m`, `senders_to_cp_60m`, `agents_90m`, `card_max_120m`,
  `out_sum_30m_inc`), `cust_amt_60m` adding logins (no amount), `dev_big_60m` with cash-outs (no
  device), `last_memo` where the latest memo is null or `""`, history that includes declined,
  frozen and insufficient-funds events and events from before the RULES_UPDATE.
* **Pipeline**: capacity 0, capacity running out within an hour and resetting on the hour,
  verdicts on approved/declined/unknown/future seqs, FRAUD on a declined transfer still marking
  the payee, salary into a frozen account.
* **Delivery**: SESSION_START duplicated mid-night, RULES_UPDATE out of order, several lost events
  in a row, invalid event in a slot followed by a valid copy, mismatching duplicate while the
  original is held back, late copies after SESSION_END.
* **Validation**: one problem per event; `counterparty.first_seen` key absent (400) vs null (valid),
  extra fields (valid), `received_at` without an offset, timestamps with milliseconds or `Z`.

## Ways the project breaks (and the test that catches it)

| Risk | Caught by |
|---|---|
| FastAPI/pydantic answers 422 for invalid input instead of 400 | `test_validation.py::test_errors_are_never_422` |
| `bool` treated as a number (`isinstance(True, int)`) | `test_rule_engine.py` `gt-on-bool-fact`, validation `amount=True` |
| `json.loads` accepts NaN/Infinity | `test_validation.py::test_nan_and_infinity_are_not_json` |
| LLM called synchronously inside an async handler: whole server freezes | `test_rules_lifecycle.py::test_compiling_one_night_does_not_block_another` |
| rules compiled one after another: 5 × 3 s > 8 s | `test_six_slow_rules_compile_in_parallel_within_8s` |
| one gap timeout per missing seq: 5 lost = 7.5 s | `test_ordering.py::test_five_consecutive_lost_events_still_answer_within_8s` |
| gap timeout hard-coded instead of read from config | `test_gap_timeout_comes_from_config`, `test_a_longer_configured_gap_is_not_cut_short` |
| facts computed lazily, so short-circuited leaves are left out | `test_facts_echo.py::test_short_circuit_must_not_skip_facts` |
| floats for money (2^53 + 1 rounds) | `test_ledger.py::test_amounts_beyond_53_bits_are_exact` |
| `casefold()` instead of `lower()`; no NFC | `contains-lower-not-casefold`, `contains-nfc`, `contains-bangla-nukta-nfc` |
| window start exclusive | `test_features.py::test_scenario_a_outgoing_windows_and_boundaries` |
| hold capacity per night / UTC hour | `test_pipeline.py::test_hold_capacity_per_dhaka_hour_and_never_restored` |
| frozen account refusing credits; held INTERNAL credited at once | `test_ledger.py` freeze and INTERNAL tests |
| duplicates processed twice under concurrency | `test_idempotency.py::test_concurrent_duplicate_storm_moves_money_once` |
| several uvicorn workers (state split between processes) | `test_concurrency.py`, live runs (the Dockerfile pins one worker) |
| free-tier cold start: grader times out at 8 s after the first night | not testable here; keep an uptime ping every 5 min |

## Ambiguity decisions

The spec is silent here; `test_ambiguities.py` pins these choices (marked `ambiguous`):

1. Several non-stop rules match: the strictest decision wins (DECLINE > HOLD > APPROVE).
   `reason_codes` = the matched rules' reasons in evaluation order, without repeats, with `NONE`
   dropped when a fraud reason is present. `matched_rules` lists all of them.
2. `received_at` is ignored when comparing a duplicate's payload (it's network metadata).
3. Disabled rules are not compiled, so an uncompilable disabled rule doesn't cause a 422.
4. A mismatching copy that arrives while the original is still held back gets 409 PAYLOAD_MISMATCH.
5. `type` that is not a string gets UNKNOWN_TYPE (`null` gets MISSING_FIELD).
6. A verdict naming a seq that hasn't happened yet has no effect, then or later.
7. A SESSION_START that reuses a live session_id with a different config is a PAYLOAD_MISMATCH,
   not a reset.

## How the tests were checked

* The whole suite passes against the reference model (587 passed, 38 LLM tests skipped).
* 16 known bugs were planted one at a time in a copy of the reference. The suite caught all 16:
  bool as number, exclusive window start, no NFC, casefold, loose equality, facts only from matched
  rules, capacity per night, UTC hour, frozen accounts refusing credits, held INTERNAL credited at
  once, NaN accepted, 422 for validation, sequential compile, blocking compile, hard-coded gap,
  one gap per missing seq.
* Against the team's app at commit `0037a8b`: 586 passed, 1 failed, 38 LLM tests skipped. The one
  failure is `test_rule_engine.py::test_operator_semantics[whole-counterparty-is-present]`: the
  app treats `event.counterparty` (an object that is present) as missing for `is_missing`. The
  spec says only an absent or null path is missing. Low priority: no rule text in the desk's
  conventions names a whole object.
* The app rejects an event whose `received_at` is earlier than its `ts` (400 INVALID_FIELD). The
  spec says that never happens; the reference model accepts it. Neither choice is likely to be graded.

The reference model is a complete in-memory implementation of the spec. It lives under
`tests/Sinan/` only so the suite has something to check itself against.

## End-to-end with the real LLM (`test_e2e_live_llm.py`)

```
uv run pytest tests/Sinan/test_e2e_live_llm.py --llm -v                      # in-process app, real OpenRouter
uv run pytest tests/Sinan/test_e2e_live_llm.py --llm --target live --live-url https://...
```

`--llm` loads OPENROUTER_API_KEY / OPENROUTER_MODEL from the git-ignored `.env`. Nothing is faked: rule texts
are English, every answer is checked against the reference model, every request must answer in < 8 s, and a
latency table (p50 / p95 / max per scenario) prints at the end. Each test runs twice: `deployed` (parser first,
as shipped) and `llm_only` (parser switched off, so every text hits the LLM: the worst case).

Scenarios: Night 0 replay; a 25-event night with 7 rules + a RULES_UPDATE of 4; all 36 catalog rules in one
SESSION_START; shuffled bursts with duplicates; 8 nights starting at once with different rulesets; 12 nights
starting with identical rules (cold cache); /health and another night staying fast while a big ruleset compiles;
6 simultaneous RULES_UPDATEs; a 4-night shuffled rush.

First run (2026-12-10, deepseek-v4.1-flash): 10 passed, 9 failed, all for real reasons:
* the hand-written parser mis-compiles 9 of the 36 catalog texts instead of declining them to the LLM
  (dormant, beneficiary-reset, nested-either, gambling-pos and night-hours lose or invent conditions);
* under 36 concurrent LLM calls the provider's tail latency reaches 8-13 s; llm.py's 5 s per-call timeout then
  fails the whole ruleset with 422. Raw single-call latency: p50 1.4 s / max 3.5 s alone, max 3.5 s at 8
  concurrent, p90 8.6 s / max 13.3 s at 36 concurrent.
Worst answer seen in any scenario: 5.1 s (limit 8 s).
