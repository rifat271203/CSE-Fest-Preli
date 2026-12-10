"""Replay a night file (like Night_Watch_Night_0.json) against a service and compare every answer.

    uv run python scripts/replay_night.py problem_set/Night_Watch_Night_0.json --base https://host/
"""

import argparse
import asyncio
import json
import sys

import httpx

STAGGER_S = 0.02  # deliveries inside an out-of-order wave are at most 100 ms apart


async def replay(client: httpx.AsyncClient, night: dict) -> list[dict]:
    """Send every delivery the way the grader does; return one mismatch record per delivery."""
    deliveries = night["deliveries"]
    results = []
    i = 0
    while i < len(deliveries):
        first = deliveries[i]
        if first["wave"] == "seq":
            group, i = [first], i + 1
        else:  # a block of an out-of-order wave: sent together, in the wave's order
            j = i
            while j < len(deliveries) and deliveries[j]["wave"] == first["wave"] and deliveries[j].get("block") == first.get("block"):
                j += 1
            group, i = deliveries[i:j], j
            order = night["waves"][first.get("block", 0)].get("order")
            if order:
                by_seq = {d["event"]["seq"]: d for d in group}
                group = [by_seq[s] for s in order if s in by_seq]
        results += await asyncio.gather(*(_send(client, d, k * STAGGER_S) for k, d in enumerate(group)))
    return results


async def _send(client: httpx.AsyncClient, delivery: dict, delay: float) -> dict:
    await asyncio.sleep(delay)
    response = await client.post("decide", json=delivery["event"])
    got = response.json()
    expected = dict(delivery["body"])
    got.pop("explanation", None)
    expected.pop("explanation", None)
    ok = response.status_code == delivery["status"] and got == expected
    return {"seq": delivery["event"]["seq"], "ok": ok, "status": response.status_code,
            "expected_status": delivery["status"], "got": got, "expected": expected}


async def main() -> int:
    args = argparse.ArgumentParser()
    args.add_argument("night")
    args.add_argument("--base", required=True, help="service base URL")
    opts = args.parse_args()
    night = json.load(open(opts.night))
    base = opts.base if opts.base.endswith("/") else opts.base + "/"
    async with httpx.AsyncClient(base_url=base, timeout=10) as client:
        results = await replay(client, night)
    for r in results:
        print(("OK  " if r["ok"] else "FAIL") + f" seq {r['seq']}")
        if not r["ok"]:
            print(f"     status {r['status']} (expected {r['expected_status']})")
            print(f"     got      {json.dumps(r['got'])}")
            print(f"     expected {json.dumps(r['expected'])}")
    failed = sum(not r["ok"] for r in results)
    print(f"{len(results) - failed}/{len(results)} deliveries match")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
