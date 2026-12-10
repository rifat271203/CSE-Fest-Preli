import argparse
import asyncio
import time
from pathlib import Path

from . import attacks  # noqa: F401
from .client import HttpClient
from .runner import ATTACKS, Run
from .report import Report

ROOT = Path(__file__).resolve().parent.parent
DEFAULT = "https://cse-fest-preli-production.up.railway.app"


def main():
    p = argparse.ArgumentParser(prog="venom", description="Adversarial tester for our own Night Watch server.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="show every attack (sends nothing)")
    r = sub.add_parser("run", help="attack the server; without --go it only prints the plan")
    r.add_argument("--target", default=DEFAULT)
    r.add_argument("--only", help="comma-separated attack names")
    r.add_argument("--marks", action="store_true", help="only the correctness attacks")
    r.add_argument("--stress", action="store_true", help="only the stress attacks")
    r.add_argument("--brutal", action="store_true", help="bigger everything")
    r.add_argument("--parallel", type=int, default=4, help="correctness attacks at a time")
    r.add_argument("--seed", type=int, default=1)
    r.add_argument("--max-rule-texts", type=int, default=600, help="stop sending new rules after this many (each may cost an LLM call)")
    r.add_argument("--go", action="store_true", help="really send the requests")
    r.add_argument("--override-evaluation-lock", action="store_true")
    a = p.parse_args()

    if a.cmd == "list":
        for n, x in ATTACKS.items(): print(f"{n:22} {x['dim']:24} {x['desc']}")
        return
    names = [n for n, x in ATTACKS.items() if not (a.marks and x["group"] != "marks") and not (a.stress and x["group"] == "marks")]
    if a.only:
        names = a.only.split(",")
        if bad := [n for n in names if n not in ATTACKS]: p.error(f"unknown attack: {', '.join(bad)}")
    print(f"target {a.target}\nseed {a.seed}\nattacks: {', '.join(names)}")
    if not a.go:
        print("\nplan only, nothing sent. Add --go to start.")
        return
    raise SystemExit(asyncio.run(go(a, names)))


async def go(a, names):
    rep = Report(ROOT / "reports" / time.strftime("%Y%m%d-%H%M%S"))
    async with HttpClient(a.target, a.override_evaluation_lock) as c:
        run = Run(c, rep, a.seed, a.brutal, a.max_rule_texts)
        if why := await run.preflight():
            print(f"\npreflight failed, no attack started: {why}")
            return 2
        try:
            await run.execute(names, a.parallel)
        except (KeyboardInterrupt, asyncio.CancelledError):
            print("interrupted, saving what we have")
        except SystemExit as x:
            print(x)
    path = rep.save()
    rows, got, seen = rep.estimate()
    print(f"\nestimated {got:.1f} / {seen} marks, {len(rep.fails)} failed checks, {len(rep.warns)} warnings\nreport: {path}")
    return 1 if rep.fails else 0


if __name__ == "__main__":
    main()
