# CSE-Fest-Preli

Byte City AI Hackathon — Mission 01 (Night Watch)

RUET CSE Fest 2K27 · Online preliminary · 10 December 2026

## About

Night Watch is Byte City Bank’s real-time fraud rule engine. This repo is the team submission for the online preliminary: a public HTTPS service with `GET /health` and `POST /decide`.

Official materials: [ruetcsefest2k27.xyz](https://ruetcsefest2k27.xyz)

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Returns `{"status":"ok"}` with HTTP 200 |
| `POST` | `/decide` | One event in, one decision out (JSON) |

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/rifat271203/CSE-Fest-Preli.git
cd CSE-Fest-Preli
uv sync
cp .env.example .env   # fill in OPENROUTER_API_KEY
uv run --env-file .env uvicorn app.main:app --reload
uv run pytest
```

Replay the practice night against any running service (local or deployed):

```bash
uv run python scripts/replay_night.py problem_set/Night_Watch_Night_0.json --base http://localhost:8000/
```

Attack suites (standard library only): the parser suite runs `app/compiler/parser.py` on 274 rule texts (also part of `uv run pytest`), and the API suite replays 24 hidden-style nights against a running service:

```bash
python tests/parser_attack/run_parser_tests.py
python tests/api_attack/run_tests.py http://localhost:8000
```

Docker (same image Railway builds):

```bash
docker build -t night-watch .
docker run --rm -p 8000:8000 --env-file .env night-watch
```

The service keeps all night state in memory, so it must run as a single process (one uvicorn worker, one instance).

## How it works

| Module | Role |
| --- | --- |
| `app/validation.py` | Request checks and 400 errors |
| `app/sequencer.py` | Per-night ordering: out-of-order buffering, gap timeout, duplicates, `PAYLOAD_MISMATCH`, `STALE_SEQ` |
| `app/night.py` | Balances, holds, freezes, analyst verdicts and the decision pipeline |
| `app/keywords.py`, `app/features.py` | The keyword table, built-in facts and history features |
| `app/engine.py` | Condition and ruleset evaluation |
| `app/compiler/` | English rule text to condition tree: hand-written parser first (`parser.py`); TypeSafe Jev 1.14 (`typesafe/jev-1.14`, OpenRouter decisions API) checks every parser tree; when the parser declines or Jev rejects its tree, the LLM (`llm.py`) compiles the rule; then validation against the keyword table. Jev and the LLM each get 2 s. If Jev fails it trusts the parser; if Jev rejects and the LLM fails, the parser's tree is kept. Results are cached by text. |

Every night processes its events one at a time in `seq` order, so concurrent requests on one account can never overspend.

When several rules match without stopping, the most severe decision wins (DECLINE > HOLD > APPROVE), and `reason_codes` lists the matched reasons in evaluation order without duplicates. The spec does not define this case.

## Tech stack

- Python 3.13, FastAPI, Uvicorn
- Rule compilation: OpenRouter Python SDK (`openrouter`): `deepseek/deepseek-v4.1-flash-1017` (thinking off) compiles, `typesafe/jev-1.14` verifies parser output
- Tests: pytest (async tests via anyio), httpx
- Packaging: uv
- Hosting: Railway (Dockerfile)

## Credits

Open-source libraries: [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/), [OpenRouter Python SDK](https://github.com/OpenRouterTeam/python-sdk), [pytest](https://pytest.org/), [HTTPX](https://www.python-httpx.org/), [uv](https://docs.astral.sh/uv/).

## AI tools used

- Cursor (Grok)
- Claude Code (Claude Opus 5.5)
- Rule compilation at runtime: DeepSeek V4.1 Flash and TypeSafe Jev 1.14, served through OpenRouter

List any other models or coding assistants here before you submit.

## Submit

Before 10:00 PM BST, through the official form:

1. Public HTTPS base URL of the deployed API
2. This GitHub repo + commit hash of the deployed version
3. This README (setup, stack, AI tools)
