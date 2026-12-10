# Judge checklist: Night Watch preliminary (submission locks 10:00 PM BST, 10 Dec 2026)

## Service (automated, see `python3 run_tests.py <URL> --suite extra`)
- [ ] Base URL is **public HTTPS**. Not localhost and not an expiring tunnel such as ngrok or trycloudflare quick tunnels (Rulebook §3.1).
- [ ] `GET /health` returns **HTTP 200** with exactly `{"status":"ok"}` (PS 5). It answers within 90 s of a cold start.
- [ ] `POST /decide` accepts every one of the 15 event types (PS 7.3).
- [ ] Every response is JSON. Statuses are only 200, 400, 409 or 422, and 422 comes only on SESSION_START/RULES_UPDATE (PS 5.1).
- [ ] Every /decide answer arrives within **8 s**, including events held back while waiting for a gap (PS 12).
- [ ] The service handles bursts of about 30 concurrent requests and several nights at once.
- [ ] The service will stay up and **unchanged** for the whole evaluation window (until 12 Dec 10:00 PM per PS, and the rulebook says until finalists are announced on 14 Dec 10:00 PM). No redeploys after 10:00 PM, because a changed deployment scores zero. Free hosting that sleeps is fine for /health but has to wake within the 8 s request limit, so a keep-alive is wise.
- [ ] State lives per session_id. If the service restarts mid-evaluation and keeps state in memory, the nights in progress are lost. A persistent store or a stable single instance is safer. Watch for several workers each holding their own in-memory state, which breaks sessions.
- [ ] Concurrency: one lock per session (or account). Duplicates of a seq that is still being processed must wait for the first answer.

## Repository / README (Rulebook §3.1, §4.1)
- [ ] A **new** GitHub repo created after 6:00 PM on 10 Dec, with regular commits (no single giant commit). Public, or shared with the organisers.
- [ ] The **commit hash of the deployed version** goes on the submission form.
- [ ] The README covers **setup**, how to run, the **tech stack**, and **every AI tool used** (coding assistants, plus any LLM/API used to parse rules). It also credits the open-source libraries, models and APIs used.
- [ ] No secrets (API keys) committed. Keys live in environment variables.
- [ ] No hard-coded answers from Night 0 (PS 14: "copying its answers scores nothing", and the Rulebook forbids hard-coded or faked outputs).
- [ ] Every team member can explain the code (the organisers may ask for a walkthrough).

## Submission form (PS 13)
- [ ] Base URL
- [ ] GitHub repo URL and commit hash
- [ ] Explanation video (used only to break ties)

## Judge's scoring view (PS 11), where the marks are
Facts & features 18 · Rule engine 14 · Concurrency 12 · Out-of-order 12 · Consequences (Taka) 12 · Ledger 10 · Idempotency 9 · Validation 7 · Isolation 6.
→ Facts and features plus rule translation are 32 marks. A rule mistranslated by the AI costs marks on every event it touches.
