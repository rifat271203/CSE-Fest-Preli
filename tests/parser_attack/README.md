# Parser attack suite

Run from the repo root (defaults to `app/compiler/parser.py`):

    python tests/parser_attack/run_parser_tests.py

Or point at another parser file:

    python tests/parser_attack/run_parser_tests.py path/to/parser.py

Options: `--strict-order` (also require condition order inside all/any), `--only PREFIX` (run a subset by case id prefix or category).

Standard library only. Writes `report_parser.txt` and `report_parser.json` next to this file. Each failure shows the case id, the rule text, the expected tree, the parser's tree, and what differs. Exit code is 1 if anything fails.

`CATALOG.md` lists every case with its expected tree. Cases marked MANUAL depend on a spec point that is not fully clear.
`report_parser.*` is the latest run against `app/compiler/parser.py`. `last_report_parser.*` is the run against the original root `rule_parser.py`, before it moved into `app/compiler/parser.py`.
