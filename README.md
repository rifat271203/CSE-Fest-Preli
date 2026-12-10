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
cp .env.example .env   # fill in OPENROUTER_API_KEY and OPENROUTER_MODEL
uv run --env-file .env uvicorn app.main:app --reload
uv run pytest
```

Docker (same image Railway builds):

```bash
docker build -t night-watch .
docker run --rm -p 8000:8000 --env-file .env night-watch
```

The service keeps all night state in memory, so it must run as a single process (one uvicorn worker, one instance).

## Tech stack

- Python 3.13, FastAPI, Uvicorn
- Rule compilation: LLM via OpenRouter (OpenAI SDK)
- Tests: pytest
- Packaging: uv
- Hosting: Railway (Dockerfile)

## AI tools used

- Cursor (Grok)

List any other models or coding assistants here before you submit.

## Submit

Before 10:00 PM BST, through the official form:

1. Public HTTPS base URL of the deployed API
2. This GitHub repo + commit hash of the deployed version
3. This README (setup, stack, AI tools)
