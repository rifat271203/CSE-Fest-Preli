# Venom

Adversarial tester for our own Night Watch service. It plays simulated nights against the server, compares every answer
with an independent reading of the spec (the "oracle"), and estimates marks per judging dimension.

## Run

```bash
cd ~/workspace/personal/night-watch-venom
uv sync

uv run python -m venom list                            # every attack; sends nothing
uv run python -m venom run                             # the plan; sends nothing
uv run python -m venom run --go --target http://localhost:8000 --marks     # correctness only, local server
uv run python -m venom run --go                        # everything, live server
uv run python -m venom run --go --only duplicates,lost_events
uv run python -m venom run --go --brutal --seed 2      # bigger, different random nights
```

Reports land in `reports/<time>/report.md`, plus `failures.jsonl` with every failed check.
Each failure shows expected, got, the event, and the rules that were live.

## Safety

- Only talks to hosts in `OWN_HOSTS` (`venom/client.py`). The rulebook forbids disrupting anyone else's service or the grader.
- Refuses the live server from 10 Dec 9:55 PM to 14 Dec 10:00 PM, when the real grader may be using it.
- Nothing is sent without `--go`.
- Every new rule text may cost the server one LLM call. A default correctness run sends about 200; `--max-rule-texts` caps it.
  Load tests use nights without rules, so they cost none.

## Reading the report

- **Failures** are things the spec states outright.
- **Warnings** are where the spec is silent or open to reading. They never count against the estimate.
- The estimate is ours, not the organisers': same dimensions and weights, different nights.

The criteria and the gaps in the spec are in [JUDGING.md](JUDGING.md).

## Tests

`uv run pytest` (about 2 minutes) checks Venom itself, without touching the live server: the oracle against the organisers'
Night 0, a correct in-memory server that must pass everything, and 18 planted bugs that must each be caught.
