# CSE-Fest-Preli: Night Watch

Byte City AI Hackathon, Mission 01 (Night Watch)

RUET CSE Fest 2K27 · Online preliminary · 10 December 2026

Live API: <https://cse-fest-preli-production.up.railway.app>

Official materials: [ruetcsefest2k27.xyz](https://ruetcsefest2k27.xyz)

## About

Night Watch is Byte City Bank's real-time fraud rule engine. During a "night" the bank sends a stream of events (logins, SIM swaps, transfers, cash-outs, analyst verdicts and so on). For every event the service must answer with a decision. The fraud rules arrive as **plain English text** in the session config and can be replaced in the middle of the night.

Our service does three jobs:

1. Turns the English rules into condition trees, using a hand-written parser that an LLM checks and backs up.
2. Puts the delivery stream back in order. Events can arrive late, out of order, duplicated or with gaps.
3. Keeps each night's bank state (balances, holds, freezes, verdicts) and applies the rules to every outgoing payment.

## Endpoints

Every response is JSON. Every error, including an unknown route, a wrong method and an internal crash, has the same body:

```json
{"error": "<CODE>"}
```

### `GET /health`

Liveness check.

```http
200 OK
{"status": "ok"}
```

### `POST /decide`

One event in, one decision out. The body is a single JSON object.

#### Event envelope (all events)

| Field | Type | Rule |
| --- | --- | --- |
| `session_id` | string | Identifies the night |
| `seq` | integer ≥ 1 | Position of the event in the night |
| `type` | string | One of the event types below |
| `ts` | string | `YYYY-MM-DDTHH:MM:SS+06:00` (Dhaka time) |
| `received_at` | string | Same format, and not earlier than `ts` |

#### Event types

| Type | Extra fields | Answer |
| --- | --- | --- |
| `SESSION_START` | `config`: `night_start`, `night_end`, `hold_capacity_per_hour`, `gap_timeout_ms`, `accounts[]` (`account_id`, `customer_id`, `balance`), `rules` | `ACK` once the rules compile, or 422 `COMPILATION_FAILED` |
| `RULES_UPDATE` | `rules`: `version?`, `default` (`decision`, `reason`), `rules[]` (`id`, `priority`, `enabled`, `text`) | `ACK`, or 422 `COMPILATION_FAILED` (the previous ruleset stays in force) |
| `TRANSFER` | `customer`, `account_id`, `amount`, `rail` (`NPSB`/`BEFTN`/`RTGS`/`INTERNAL`), `device_id`, `geo`, `counterparty` (`account_id`, `bank`, `name`, `first_seen` nullable date), `memo?` | Money decision |
| `MFS_CASHOUT` | `customer`, `account_id`, `amount`, `agent_id`, `geo`, `memo?` | Money decision |
| `CARD_TXN` | `customer`, `account_id`, `amount`, `card_id`, `merchant` (`id`, `category`, `country`), `entry_mode` (`ONLINE`/`POS`) | Money decision |
| `BILL_PAY` | `customer`, `account_id`, `amount`, `biller_category` | Money decision |
| `SALARY_CREDIT` | `customer`, `account_id`, `amount`, `source` | Always `APPROVE`; the amount is credited, even to a frozen account |
| `REMITTANCE_IN` | `customer`, `account_id`, `amount`, `source_country` | Always `APPROVE`; the amount is credited |
| `ANALYST_VERDICT` | `ref_seq`, `verdict` (`FRAUD`/`LEGIT`) | `ACK`; closes the referenced hold |
| `LOGIN` | `customer`, `device_id`, `geo`, `success` | `ACK` (recorded for history features) |
| `PASSWORD_RESET` | `customer`, `device_id`, `method` | `ACK` |
| `DEVICE_CHANGE` | `customer`, `old_device_id`, `new_device_id` | `ACK` |
| `SIM_SWAP` | `customer` | `ACK` |
| `BENEFICIARY_ADD` | `customer`, `beneficiary` (`account_id`, `bank`, `name`) | `ACK` |
| `SESSION_END` | none | `ACK` |

`customer` is `{id, segment, age_band, account_age_days, last_active_days, avg_monthly_out, home_geo}`. `amount` must be an integer ≥ 1, and balances and counters must be integers ≥ 0. Types are strict: `"5"`, `5.0` and `true` are not integers.

#### Responses

Non-money events:

```json
{"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}
```

Money events (outgoing and incoming):

```json
{
  "decision": "DECLINE",
  "reason_codes": ["MULE_ACTIVITY"],
  "matched_rules": ["R-07"],
  "actions": [{"type": "FREEZE", "account_id": "ACC-1001"}],
  "balance_after": 12000,
  "facts": {"amount": 50000, "is_new_payee": true},
  "explanation": "DECLINE by R-07 (MULE_ACTIVITY); facts: amount=50000, is_new_payee=true."
}
```

- `facts` lists the built-in facts the active rules read, for outgoing payments only.
- `balance_after` is the account's available balance after this event. Held money is already deducted.

#### Status codes and error codes

| Status | `error` | When |
| --- | --- | --- |
| 400 | `MALFORMED_JSON` | Body is not JSON, or is not a JSON object (an array, `NaN`, empty body) |
| 400 | `MISSING_FIELD` | A required field is absent or `null` |
| 400 | `INVALID_FIELD` | Wrong type, bad enum, bad timestamp or date, number out of range, `received_at` < `ts` |
| 400 | `UNKNOWN_TYPE` | `type` is not a known event type |
| 400 | `UNKNOWN_SESSION` | First event of a session is not `SESSION_START` |
| 400 | `UNKNOWN_ACCOUNT` | Money event (or the `INTERNAL` counterparty) names an account not in the config |
| 409 | `PAYLOAD_MISMATCH` | Same `seq` sent again with a different payload (`received_at` is ignored) |
| 409 | `STALE_SEQ` | `seq` already passed, or given up after the gap timeout |
| 422 | `COMPILATION_FAILED` | An enabled rule could not be compiled |
| 404 | `NOT_FOUND` | Unknown route |
| 405 | `METHOD_NOT_ALLOWED` | Wrong method on a known route |
| 500 | `INTERNAL_ERROR` | Unexpected crash (still JSON) |

Checks run in this order: JSON parse, envelope, type-specific fields, session, duplicate or stale `seq`, then accounts.

A duplicate `seq` with the same payload gets the original answer again and is not processed twice. `/decide/` and `//decide` (a base URL with a trailing slash) are treated as `/decide`.

## Our solution

### Decision pipeline (outgoing payment)

1. Account frozen: `DECLINE` / `ACCOUNT_FROZEN`.
2. Available balance below the amount: `DECLINE` / `INSUFFICIENT_FUNDS`.
3. Evaluate the compiled rules in `(priority, id)` order. A matching rule with `stop` ends the evaluation. No match gives the ruleset's `default`.
4. Several matches without `stop`: the most severe decision wins (DECLINE > HOLD > APPROVE). `reason_codes` lists the matched reasons in evaluation order without duplicates. The spec does not define this case, so this is a team decision.
5. `HOLD` beyond `hold_capacity_per_hour` in the event's Dhaka clock hour becomes `APPROVE` / `HOLD_CAPACITY_EXCEEDED`.
6. A `DECLINE` from a rule with `freeze` freezes the account and adds a `FREEZE` action.
7. `APPROVE` debits the account (and credits the receiver of an `INTERNAL` transfer). `HOLD` debits it and opens a hold. A later `ANALYST_VERDICT` of `FRAUD` returns the money; `LEGIT` sends it to an internal receiver. A `FRAUD` verdict on a transfer also marks that payee as a known fraud payee.

### Ordering messy deliveries

Each night has a sequencer (`app/sequencer.py`). Events are processed strictly one at a time in `seq` order. An early arrival waits in a buffer until the gap before it fills. If the gap is still open after `gap_timeout_ms`, measured from the oldest waiting request, the missing seqs are given up: they answer `STALE_SEQ` later, and the waiting events go ahead. Because one night never processes two events at once, a burst on one account cannot overspend it. Nights are independent of each other.

Rule compilation for `SESSION_START` and `RULES_UPDATE` starts as soon as the event arrives, so LLM latency overlaps the wait for earlier seqs.

### Compiling English rules

`app/compiler/` turns each rule's text into a `{when, then, stop}` tree:

1. **Hand-written parser** (`parser.py`) covers the rule language's keyword table, built-in facts and history features.
2. A tree the parser is sure of is checked by **TypeSafe Jev 1.14** (OpenRouter, 2 s timeout). If Jev fails to answer, the parser's tree is trusted.
3. If the parser declines, doubts its own tree, or Jev rejects it, **Claude Haiku 5.5** compiles the rule (temperature 0, JSON output, 4.5 s budget, one retry with the validation error).
4. Every tree is validated against the keyword table (`validate.py`). If the LLM fails but the parser had a tree, that tree is kept, so one doubtful rule doesn't drop the whole ruleset to its default.
5. Results are cached by rule text, and nights asking for the same text at the same moment share one compile.

### Restart safety

State lives in memory, so the service runs as **one process with one worker**. When a Railway volume is mounted (or `JOURNAL_DIR` is set), every processed event is appended to `journal.jsonl` and replayed on startup with the same compiled rules. A restart in the middle of grading keeps every night. Railway restarts the service on any exit (`railway.toml`).

### Code map

| Module | Role |
| --- | --- |
| `app/main.py` | FastAPI app, path normalising, JSON error handlers |
| `app/validation.py` | Strict request validation and 400 errors |
| `app/sequencer.py` | Per-night ordering, duplicates, gap timeout, journal |
| `app/night.py` | Balances, holds, freezes, verdicts, decision pipeline |
| `app/engine.py` | Condition and ruleset evaluation |
| `app/keywords.py`, `app/features.py` | Keyword table, built-in facts, history features |
| `app/compiler/` | English rules to condition trees (parser, Jev, LLM, validation) |

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/rifat271203/CSE-Fest-Preli.git
cd CSE-Fest-Preli
uv sync
cp .env.example .env   # fill in OPENROUTER_API_KEY
uv run --env-file .env uvicorn app.main:app --reload
```

Tests:

```bash
uv run pytest
```

Replay the practice night against any running service:

```bash
uv run python scripts/replay_night.py problem_set/Night_Watch_Night_0.json --base http://localhost:8000/
```

Attack suites (standard library only). The parser suite runs 274 rule texts and is also part of `uv run pytest`. The API suite replays 24 hidden-style nights:

```bash
python tests/parser_attack/run_parser_tests.py
python tests/api_attack/run_tests.py http://localhost:8000
```

Docker (the same image Railway builds):

```bash
docker build -t night-watch .
docker run --rm -p 8000:8000 --env-file .env night-watch
```

## Tech stack

- Python 3.13, FastAPI, Uvicorn
- Rule compilation: OpenRouter Python SDK. `anthropic/claude-haiku-5.5` (thinking off) compiles, `typesafe/jev-1.14` verifies parser output
- Tests: pytest (async tests via anyio), HTTPX
- Packaging: uv
- Hosting: Railway (Dockerfile, single worker, restart policy ALWAYS, volume for the journal)

## AI tools used

- Cursor (Grok)
- Claude Code (Claude Opus 5.5)
- At runtime: Claude Haiku 5.5 and TypeSafe Jev 1.14, through OpenRouter

## Credits

Open-source libraries: [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/), [OpenRouter Python SDK](https://github.com/OpenRouterTeam/python-sdk), [pytest](https://pytest.org/), [HTTPX](https://www.python-httpx.org/), [uv](https://docs.astral.sh/uv/).
