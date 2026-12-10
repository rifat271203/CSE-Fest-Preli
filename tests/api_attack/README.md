# Night Watch API attack suite

Run from the repo root against your deployed API (or a local server):

    python tests/api_attack/run_tests.py https://YOUR-API-URL
    python tests/api_attack/run_tests.py http://localhost:8000 --suite public
    python tests/api_attack/run_tests.py https://YOUR-API-URL --nights H18,H19
    python tests/api_attack/run_tests.py https://YOUR-API-URL --repeat 3

Standard library only. Contains the public night P-03, 24 hidden-style nights (333 graded deliveries) and endpoint checks.
Reports go to `tests/api_attack/reports/`. Each failure lists the request sent, the response, the expected response, the failing field and the spec section.
Verdicts: PASS, FAIL, MANUAL (spec ambiguous, check by hand), WARN (not graded).
`TEST_CATALOG.md` lists every hidden delivery and its expected answer; `SUMMARY.md` lists coverage and spec ambiguities; `JUDGE_CHECKLIST.md` is the submission checklist.
