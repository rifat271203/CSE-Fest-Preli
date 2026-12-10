"""Concurrency, ordering, duplicates, isolation: everything the congested network does."""
import asyncio
import json
from datetime import timedelta

from ..english import A, L, rule, ruleset
from ..gen import random_event, random_ruleset
from ..night import people
from ..report import CONC, IDEM, ISOL, OOO, RULES
from ..runner import attack

BIG = lambda: L("event.amount", "gte", 5000)


# ---------------------------------------------------------------- concurrency
@attack(CONC, "30 payments on one account at the same instant with money for only some of them")
async def rush_same_account(run):
    async def part(mode):
        a, = people(1, balance=20000)
        n = run.night("rush_same_account", [a], dim=CONC)
        await n.start()
        kinds = ["CARD_TXN", "TRANSFER", "BILL_PAY", "MFS_CASHOUT"]
        for wave in range(2):
            evs = [n.ev(kinds[i % 4], a, dt=1, amount=[1000, 7000, 300, 2500, 1][(i + wave) % 5]) for i in range(30)]
            if mode == "reversed": evs.reverse()
            if mode == "shuffled": run.rng.shuffle(evs)
            await n.wave(evs, stagger=0 if mode != "reversed" else .003)
            await n.send(n.ev("SALARY_CREDIT", a, amount=9000))
        await n.finish()
    await asyncio.gather(*[part(m) for m in ("ordered", "reversed", "shuffled")])


@attack(CONC, "a rush of internal transfers bouncing the same money between three accounts")
async def rush_ping_pong(run):
    w = people(3, balance=3000)
    n = run.night("rush_ping_pong", w, dim=CONC)
    await n.start()
    for _ in range(2):
        evs = [n.internal(w[i % 3], w[(i + 1) % 3], 2500 + 100 * (i % 4), dt=1) for i in range(30)]
        run.rng.shuffle(evs)
        await n.wave(evs)
    await n.finish()


@attack(CONC, "a rush where holds run out of capacity, a freeze lands half-way and the rules change mid-rush")
async def rush_rules(run):
    a, b = people(2, balance=400000)
    r1 = [rule("R-f", 5, L("event.amount", "eq", 6666), "DECLINE", "ACCOUNT_TAKEOVER", freeze=True, stop=True),
          rule("R-h", 10, BIG(), "HOLD", "MULE_ACTIVITY", stop=True)]
    r2 = [rule("R-d", 10, L("f.out_count_10m", "gte", 12), "DECLINE", "CARD_TESTING", stop=True), rule("R-h", 20, BIG(), "HOLD", "MULE_ACTIVITY", stop=True)]
    n = run.night("rush_rules", [a, b], rules=ruleset(*r1), cap=4, dim=CONC)
    await n.start()
    evs = [n.ev("CARD_TXN", a, dt=1, amount=5000 if i % 2 else 10) for i in range(14)]
    evs += [n.update(ruleset(*r2), dt=1)]
    evs += [n.ev("TRANSFER", a, dt=1, amount=5001 if i % 3 else 11) for i in range(6)]
    evs += [n.update(ruleset(*r1), dt=1), n.ev("TRANSFER", a, dt=1, amount=6666)]
    evs += [n.ev("CARD_TXN", p, dt=1, amount=20) for p in (a, b, a, b)]
    run.rng.shuffle(evs)
    await n.wave(evs, stagger=.003)
    await n.finish()


@attack(CONC, "five nights rush at the same moment, every request delivered twice")
async def rush_many_nights(run):
    async def part():
        a, b = people(2, balance=15000)
        n = run.night("rush_many_nights", [a, b], dim=CONC)
        await n.start()
        evs = [n.ev("CARD_TXN", (a, b)[i % 2], dt=1, amount=900 + i) for i in range(30)]
        run.rng.shuffle(evs)
        await asyncio.gather(n.wave(evs), *[n.dup(e, dim=CONC, delay=.002 * i) for i, e in enumerate(evs)])
        await n.finish()
    await asyncio.gather(*[part() for _ in range(5)])


# ---------------------------------------------------------------- order
@attack(OOO, "swapped pairs and fully shuffled waves; session end arrives first")
async def shuffled(run):
    async def part(k):
        who = people(2, balance=60000)
        n = run.night("shuffled", who, rules=ruleset(rule("R-s", 1, A(L("f.mins_since_sim_swap", "lte", 30), BIG()), "HOLD", "ACCOUNT_TAKEOVER", stop=True),
                      rule("R-v", 2, L("f.out_count_10m", "gte", 3), "DECLINE", "MULE_ACTIVITY", stop=True)), dim=OOO)
        await n.start()
        for size in (2, 3, 8, 20, 30):
            evs = [random_event(n, run.rng) for _ in range(size)]
            if size == 2: evs.reverse()
            else: run.rng.shuffle(evs)
            await n.wave(evs, stagger=.1 / size)
        tail = [n.ev("CARD_TXN", who[0], amount=5), n.ev("SALARY_CREDIT", who[0]), n.ev("SESSION_END")]
        await n.wave(tail[::-1], stagger=.04)
        await n.finish(end=False)
    await asyncio.gather(*[part(k) for k in range(2)])


@attack(OOO, "a rules update that arrives after the payments it governs, and is slow to compile")
async def late_rules_update(run):
    a, = people(1, balance=900000)
    n = run.night("late_rules_update", [a], dim=OOO)
    await n.start()
    for k in range(2):
        before = [n.ev("TRANSFER", a, dt=5) for _ in range(2)]
        up = n.update(random_ruleset(run.rng, size=6))
        after = [n.ev("TRANSFER", a, dt=5, amount=5000 + i) for i in range(5)]
        await n.wave(after[::-1] + before + [up], stagger=.012)
        # in order, but sent while the update is still compiling: those events are not lost, they must just wait
        up2 = n.update(random_ruleset(run.rng, size=6))
        await n.wave([up2] + [n.ev("CARD_TXN", a, dt=3, amount=5000 + i) for i in range(6)], stagger=.02)
    await n.finish()


@attack(OOO, "lost events: one gap, then six gaps in one burst (waiting 1.5 s for each in turn breaks the 8 s limit)")
async def lost_events(run):
    a, = people(1, balance=900000)
    n = run.night("lost_events", [a], dim=OOO, rules=ruleset(rule("R-c", 1, L("f.out_count_10m", "gte", 4), "HOLD", "MULE_ACTIVITY")))
    await n.start()
    lost = n.ev("CARD_TXN", a, dt=2)
    await n.send(n.ev("CARD_TXN", a, dt=2), min_ms=1100)
    await n.send(n.ev("CARD_TXN", a, dt=2))                       # no more waiting now
    burst, gone = [], []
    for i in range(24):
        e = n.ev("CARD_TXN", a, dt=2, amount=100 + i)
        (gone if i % 4 == 0 else burst).append(e)
    await n.wave(burst[::-1], stagger=.004)
    await n.send(n.verdict(gone[0], "FRAUD"))
    await n.send(n.ev("CARD_TXN", a))
    await asyncio.sleep(4.3)
    for e in [lost] + gone[:3]: await n.late(e)
    await n.late(lost)                                            # still stale the second time
    await n.bad({**lost, "amount": 5}, 409, "STALE_SEQ", OOO, note="late copy with another payload", soft=True)
    await n.send(n.ev("CARD_TXN", a))
    await n.finish()


@attack(OOO, "a straggler that arrives just in time (0.4 s and 1.0 s late) must still be accepted in its place")
async def stragglers(run):
    async def part(delay):
        a, = people(1, balance=7000)
        n = run.night("stragglers", [a], dim=OOO)
        await n.start()
        late = n.ev("SALARY_CREDIT", a, amount=5000)
        evs = [n.ev("CARD_TXN", a, dt=5, amount=4000) for _ in range(3)]
        await asyncio.gather(n.wave(evs), n._late_ok(late, delay))
        await n.finish()
    await asyncio.gather(part(.4), part(1.0))


@attack(OOO, "lost session end neighbours, a lost verdict, a lost rules update, and an invalid event that never becomes valid")
async def lost_specials(run):
    a, b = people(2, balance=50000)
    rs = ruleset(rule("R-h", 10, BIG(), "HOLD", "MULE_ACTIVITY", stop=True))
    n = run.night("lost_specials", [a, b], rules=rs, dim=OOO)
    await n.start()
    h = n.ev("TRANSFER", a, amount=6000); await n.send(h)
    n.verdict(h, "FRAUD")                                                        # lost
    await n.send(n.ev("TRANSFER", a, amount=44001, rail="RTGS"))
    up = n.update(ruleset(rule("R-x", 10, L("event.amount", "gte", 1), "DECLINE", "CARD_TESTING")))    # lost: old rules stay
    await n.send(n.ev("CARD_TXN", b, amount=10))
    e = n.ev("CARD_TXN", b, amount=10)
    broken = {k: v for k, v in e.items() if k != "merchant"}
    await n.bad(broken, 400, "MISSING_FIELD", OOO, note="invalid event takes no turn")
    await asyncio.gather(n.send(n.ev("CARD_TXN", b, amount=11)), n._late_ok(e, .6))   # the valid one arrives while the next waits
    e2 = n.ev("CARD_TXN", b, amount=12)
    await n.bad({**e2, "amount": -1}, 400, "INVALID_FIELD", OOO, note="invalid event takes no turn")
    await n.send(n.ev("CARD_TXN", b, amount=13), min_ms=1100)                     # ... or never does
    n.ev("CARD_TXN", b, amount=14)                                                # lost just before the end
    await asyncio.sleep(2.6)
    await n.finish()
    await asyncio.sleep(4)
    await n.late(up)
    n._grade_tail()


# ---------------------------------------------------------------- duplicates
@attack(IDEM, "every kind of duplicate: instant, concurrent, held back, reordered JSON, after rule changes, freezes and verdicts")
async def duplicates(run):
    a, b = people(2, balance=30000)
    r1 = ruleset(rule("R-h", 10, BIG(), "HOLD", "MULE_ACTIVITY", stop=True), rule("R-f", 20, L("event.amount", "eq", 4444), "DECLINE", "ACCOUNT_TAKEOVER", freeze=True, stop=True))
    r2 = ruleset(rule("R-all", 10, L("event.amount", "gte", 1), "DECLINE", "CARD_TESTING", stop=True))
    n = run.night("duplicates", [a, b], rules=r1)
    await n.start()
    await n.dup(n.start_ev, note="session start again")
    e1 = n.ev("CARD_TXN", a, amount=1000, memo="x"); await asyncio.gather(n.send(e1), *[n.dup(e1) for _ in range(9)])
    await n.send(n.ev("CARD_TXN", a, amount=1))
    h = n.ev("TRANSFER", a, amount=6000, memo="বিনিয়োগ"); await n.send(h)
    await n.dup(h, raw=json.dumps(dict(reversed(h.items())), indent=2).encode(), note="keys reordered, escapes, whitespace")
    v = n.verdict(h, "FRAUD"); await n.send(v); await n.dup(v); await n.dup(h)
    await n.send(n.ev("CARD_TXN", a, amount=2))
    s = n.ev("SALARY_CREDIT", a, amount=700); await n.send(s); await n.dup(s); await n.dup(s)
    i = n.internal(a, b, 300); await n.send(i); await n.dup(i)
    await n.send(n.ev("CARD_TXN", b, amount=1))
    u2 = n.update(r2); await n.send(u2); await n.dup(h, note="after a rules update"); await n.dup(n.start_ev, note="must not restore old rules")
    await n.send(n.ev("CARD_TXN", a, amount=3))
    u1 = n.update(r1); await n.send(u1); await n.dup(u2, note="old update must not come back"); await n.send(n.ev("CARD_TXN", a, amount=4))
    f = n.ev("CARD_TXN", a, amount=4444); await n.send(f); await n.dup(e1, note="after a freeze"); await n.dup(f)
    miss = n.ev("CARD_TXN", b, amount=20)                                       # duplicates of an event that is itself held back
    nxt = n.ev("CARD_TXN", b, amount=21)
    await asyncio.gather(n.send(nxt), n.dup(nxt, delay=.05), n.dup(nxt, delay=.3), n._late_ok(miss, .6))
    nxt2 = [n.ev("CARD_TXN", b, amount=22), n.ev("CARD_TXN", b, amount=23)][1]   # 22 is lost
    await asyncio.gather(n.send(nxt2), n.dup(nxt2, delay=.1))
    for d in [d for d in n.log if d.kind == "event"]: await n.dup(d.ev, note="replay of the whole night")
    await n.send(n.ev("CARD_TXN", b, amount=24))
    end = n.ev("SESSION_END"); await n.send(end); await n.dup(end); await n.dup(e1, note="after the night ended")
    await n.finish(end=False)


@attack(IDEM, "same seq, different payload: 409 every time, and the original answer survives")
async def mismatches(run):
    a, b = people(2, balance=30000)
    n = run.night("mismatches", [a, b])
    await n.start()
    e = n.ev("TRANSFER", a, amount=1000); await n.send(e)
    M = lambda x, note, **kw: n.bad(x, 409, "PAYLOAD_MISMATCH", IDEM, note=note, **kw)
    await M({**e, "amount": 1001}, "amount differs")
    await M({**e, "memo": "other"}, "memo differs")
    await M({**e, "memo": None}, "memo gone")
    await M({**e, "counterparty": {**e["counterparty"], "first_seen": None}}, "nested field differs")
    await M({**e, "customer": b.block(), "account_id": b.acct}, "another customer")
    await M({**e, "received_at": e["ts"].replace("+06:00", "+06:00") if e["received_at"] != e["ts"] else n.ts(n.t + timedelta(seconds=9))}, "received_at differs", soft=True)
    l = n.ev("LOGIN", a); await n.send(l); await M({**l, "success": False}, "login result differs")
    await M({**n.start_ev, "config": {**n.cfg, "hold_capacity_per_hour": 1}}, "another session start")
    await n.dup(e, note="after mismatches"); await n.send(n.ev("CARD_TXN", a, amount=5))
    lost = n.ev("CARD_TXN", a, amount=6); held = n.ev("CARD_TXN", a, amount=7)
    await asyncio.gather(n.send(held), n.bad({**held, "amount": 8}, 409, "PAYLOAD_MISMATCH", IDEM, note="mismatch of an event still held back", delay=.3), n._late_ok(lost, .9))
    await n.finish()


# ---------------------------------------------------------------- isolation
@attack(ISOL, "eight nights at once with the same customers, accounts and seqs but different money, rules and freezes")
async def isolation(run):
    who0 = lambda k: people(2, balance=1000 * (k + 1))
    ids = [run.new_sid() for _ in range(3)]
    odd = [ids[0] + "x", ids[0] + "X", ids[1] + "/../" + ids[1], ids[1] + " ", "নাইট-" + ids[2], ids[2] + "'\"; DROP", ids[2] + ":1", ids[2] + ":11"]

    async def part(k):
        a, b = who0(k)
        rs = [ruleset(), ruleset(rule("R-1", 1, L("event.amount", "gte", 500), "DECLINE", "MULE_ACTIVITY", freeze=True, stop=True)),
              ruleset(rule("R-1", 1, L("counterparty.confirmed_fraud", "eq", True), "HOLD", "MULE_ACTIVITY", stop=True)),
              ruleset(rule("R-1", 1, L("f.out_count_30m", "gte", 2), "HOLD", "CARD_TESTING", stop=True))][k % 4]
        n = run.night("isolation", [a, b], rules=rs, cap=1 + k % 2, dim=ISOL, sid=odd[k])
        await n.start()
        for i in range(8):
            e = n.ev("TRANSFER", a, amount=100 * (i + 1), cp={"account_id": "X-SAME"}); await n.send(e)
            if i == 2 and k % 2 == 0: await n.send(n.verdict(e, "FRAUD"))
            if i == 4: await n.send(n.ev("SALARY_CREDIT", a, amount=k + 1))
            await n.send(n.ev("CARD_TXN", b, amount=10))
        await n.finish()
    await asyncio.gather(*[part(k) for k in range(8)])


@attack(ISOL, "one night stuck on a lost event must not delay or disturb another")
async def stuck_neighbour(run):
    a, = people(1, balance=90000)
    s, f = run.night("stuck_neighbour", [a], dim=ISOL), run.night("stuck_neighbour", [a], dim=ISOL)
    await s.start(); await f.start()

    async def stuck():
        for i in range(3):
            s.ev("CARD_TXN", a); await s.send(s.ev("CARD_TXN", a))

    async def free():
        for i in range(8):
            r = await f.send(f.ev("CARD_TXN", a, amount=i + 1))
            run.rep.check(ISOL, "stuck_neighbour", "neighbour is not held up", r.ms < 1400, {"want": "< 1400 ms", "got": f"{r.ms:.0f} ms"}, soft=r.status is not None)
    await asyncio.gather(stuck(), free())
    await s.finish(); await f.finish()


@attack(OOO, "everything at once: random rules, shuffles, losses, duplicates, stragglers and late copies in the same night")
async def chaos(run):
    import random

    async def part(k):
        rng = random.Random(run.seed * 7919 + k)
        who = people(3, balance=120000)
        n = run.night("chaos", who, rules=random_ruleset(rng, size=3, depth=1), cap=2)
        await n.start()
        lost = []
        for w in range(5):
            evs = [random_event(n, rng) for _ in range(rng.choice([3, 6, 12, 25]))]
            if w == 2: evs.insert(1, None)
            if None in evs:                                         # keep seq order: rebuild the wave with the update last built
                evs.remove(None); evs.append(n.update(random_ruleset(rng, size=3, depth=1), at=n.t + timedelta(seconds=1)))
            gone = [e for e in evs[:-1] if e["type"] != "RULES_UPDATE" and rng.random() < .12][:2]
            lost += gone
            live = [e for e in evs if e not in gone]
            dups = [e for e in live if rng.random() < .3]
            rng.shuffle(live)
            await asyncio.gather(n.wave(live, stagger=.1 / max(1, len(live))), *[n.dup(e, delay=rng.random() * .4) for e in dups])
        await asyncio.sleep(4.3)
        for e in lost[:4]: await n.late(e)
        await n.finish()
    await asyncio.gather(*[part(k) for k in range(8 if run.brutal else 3)])
