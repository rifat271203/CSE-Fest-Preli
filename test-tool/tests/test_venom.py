import asyncio
import contextlib
import io
import json
from datetime import datetime
from pathlib import Path

import pytest

import venom.attacks  # noqa: F401
from tests.reference import RefServer
from venom.client import BD, Refused, guard
from venom.engine import Night, holds, strict_eq
from venom.english import A, L, N, O
from venom.keywords import FEATURES
from venom.runner import ATTACKS, Run

NIGHT0 = Path(__file__).parent / "night0.json"
MARKS = [n for n, a in ATTACKS.items() if a["group"] == "marks"]


def play(names, *bugs):
    async def go():
        run = Run(RefServer(*bugs))
        await run.canary_start()
        await asyncio.gather(*[run.one(n) for n in names])
        return run
    with contextlib.redirect_stdout(io.StringIO()):
        return asyncio.run(go())


def test_oracle_agrees_with_the_organisers_night_0():
    evs = [(d["event"], d["body"]) for d in json.loads(NIGHT0.read_text())["deliveries"]]
    n = Night(evs[0][0]["config"])
    for e, want in evs:
        got = n.expect(e).body
        for k in got:
            assert strict_eq(got[k], want[k]), (e["seq"], k)
        n.settle(e)


@pytest.mark.parametrize("c,want", [
    (L("x", "neq", 1), False), (L("x", "not_in", [1]), False), (N(L("x", "eq", 1)), True), (L("x", "is_missing"), True),
    (L("t", "eq", 1), False), (L("t", "neq", 1), False), (L("t", "not_in", [1]), True), (L("n", "gte", "1"), False),
    (A(), True), (O(), False), (L("n", "in", []), False), (L("n", "not_in", []), True), (L("s", "contains_any", [""]), True),
    (L("n", "contains_any", ["5"]), False), (L("s", "contains_any", []), False)])
def test_condition_semantics(c, want):
    assert holds(c, {"t": True, "n": 5, "s": ""}.get) is want


def test_a_correct_server_passes_every_attack():
    run = play(MARKS)
    assert not run.rep.fails, run.rep.fails[:3]
    assert not [n for n in run.rep.notes if "VENOM BUG" in n], run.rep.notes
    assert set(run.rep.attacks) >= set(MARKS) - {"multi_match"}
    print(run.requests, len(run.texts), len(FEATURES))


BUGS = {"window_exclusive": "window_edges", "inc_ignored": "facts_sweep", "utc_hour": "builtin_traps", "new_is_false_elsewhere": "builtin_traps",
        "facts_short": "facts_sweep", "ids_unsorted": "rule_order", "hold_not_reserved": "ledger", "cap_forever": "hold_capacity", "extra_decline": "the_crew",
        "dup_reexecutes": "duplicates", "start_resets": "duplicates", "mismatch_as_dup": "mismatches", "no_order": "shuffled", "late_accepted": "lost_events",
        "gap_short": "stragglers", "gap_serial": "lost_events", "gap_forever": "lost_events", "accepts_bool": "invalid_events"}


@pytest.mark.parametrize("bug,name", BUGS.items())
def test_each_planted_bug_is_caught(bug, name):
    run = play([name], bug)
    assert run.rep.fails, f"{name} did not notice {bug}"
    assert not [n for n in run.rep.notes if "VENOM BUG" in n], run.rep.notes


def test_one_accepted_bad_event_does_not_smear_its_neighbours():
    run = play(["invalid_events"], "accepts_bool")
    assert {f["what"].split(" -> ")[0] for f in run.rep.fails} == {f"{t}: amount = True" for t in ("TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY", "SALARY_CREDIT", "REMITTANCE_IN")}


STRESS = [n for n, a in ATTACKS.items() if a["group"] == "stress" and n != "abuse"]


def test_stress_attacks_run_clean():
    run = play(STRESS)
    assert not run.rep.fails, run.rep.fails[:3]
    assert not [n for n in run.rep.notes if "VENOM BUG" in n], run.rep.notes


def test_over_real_http_on_loopback():
    from aiohttp import web
    from venom.client import HttpClient

    async def go():
        ref = RefServer()

        async def decide(req):
            r = await ref.decide(await req.read())
            return web.json_response(r.body, status=r.status)

        async def health(req): return web.json_response({"status": "ok"})
        app = web.Application(client_max_size=10**7)
        app.router.add_post("/decide", decide); app.router.add_get("/health", health)
        runner = web.AppRunner(app); await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0); await site.start()
        port = site._server.sockets[0].getsockname()[1]
        async with HttpClient(f"http://127.0.0.1:{port}") as c:
            run = Run(c)
            assert await run.preflight() is None
            await run.execute(["duplicates", "malformed_bodies", "rush_many_nights", "stragglers", "abuse"])
            r = await c.request("POST", "/nope", b"{}", timeout=3)
            assert r.status == 404
        await runner.cleanup()
        return run
    with contextlib.redirect_stdout(io.StringIO()):
        run = asyncio.run(go())
    assert not run.rep.fails and not run.rep.critical, (run.rep.fails[:3], run.rep.critical)
    assert "Estimated marks" in run.rep.render()


def test_the_guards():
    noon, night = datetime(2026, 12, 10, 20, 0, tzinfo=BD), datetime(2026, 12, 11, 3, 0, tzinfo=BD)
    ours = "https://cse-fest-preli-production.up.railway.app"
    guard(ours, noon); guard("http://localhost:8000", night); guard(ours, night, override=True)
    for url, t in ((ours, night), ("https://example.com", noon), ("https://csefest.ruet.ac.bd", noon)):
        with pytest.raises(Refused): guard(url, t)
