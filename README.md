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

Fill this in once you pick a stack and deploy.

```bash
git clone https://github.com/rifat271203/CSE-Fest-Preli.git
cd CSE-Fest-Preli
# install, configure, run
```

## Tech stack

To be filled in (language, framework, hosting).

## AI tools used

- Cursor (Grok)

List any other models or coding assistants here before you submit.

## Submit

Before 10:00 PM BST, through the official form:

1. Public HTTPS base URL of the deployed API
2. This GitHub repo + commit hash of the deployed version
3. This README (setup, stack, AI tools)
