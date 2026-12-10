"""Registry of attacks, and the run that executes them."""
import asyncio
import json
import random
import time
import traceback
import uuid

from .english import ruleset
from .night import NightFailed, NightRun, people
from .report import STRESS, Report

ATTACKS = {}


def attack(dim, desc, group="marks"):
    def deco(fn):
        ATTACKS[fn.__name__] = dict(fn=fn, dim=dim, desc=desc, group=group)
        return fn
    return deco


class Run:
    def __init__(self, client, rep=None, seed=1, brutal=False, max_texts=600):
        self.client, self.rep, self.seed, self.brutal = client, rep or Report(), seed, brutal
        self.rng = random.Random(seed)
        self.id = uuid.uuid4().hex[:6]
        self._sid = 0
        self.texts, self.max_texts, self.requests = set(), max_texts, 0
        self.health_log = []

    def new_sid(self):
        self._sid += 1
        return f"V{self.id}-{self._sid:04d}"

    def count_rules(self, rs):
        """Every new rule text may cost the server one LLM call, so keep count."""
        for r in rs.get("rules", []) if isinstance(rs, dict) else []:
            if isinstance(r, dict): self.texts.add(r.get("text"))

    async def decide(self, data, **kw):
        self.requests += 1
        r = await self.client.decide(data, **kw)
        if r.err is None or r.status: self.rep.lat.append(r.ms)
        return r

    def night(self, attack, who, **kw): return NightRun(self, attack, who, **kw)

    # ---------- is the server still itself? ----------
    async def canary_start(self):
        self.canary = NightRun(self, "canary", people(2))
        await self.canary.start()
        self.c_ev = self.canary.ev("CARD_TXN", self.canary.who[0], amount=777)
        self.c_resp = await self.canary.send(self.c_ev)
        return self.c_resp

    async def canary_check(self, after):
        r = await self.decide(json.dumps(self.c_ev, ensure_ascii=False).encode())
        if r.status == 400 and isinstance(r.body, dict) and r.body.get("error") == "UNKNOWN_SESSION":
            self.rep.crit(f"STATE LOST after {after}: the canary night is gone. The server restarted or evicted a live session.")
            self.rep.check(STRESS, "canary", "state survives", False, {"want": "first response", "got": r.body, "where": after})
            await self.canary_start()
        else:
            ok = r.status == self.c_resp.status and r.body == self.c_resp.body
            if not ok: self.rep.crit(f"CANARY CHANGED after {after}: got {r.status} {r.raw[:120]} {r.err or ''}")
            self.rep.check(STRESS, "canary", "state survives", ok, {"want": self.c_resp.body, "got": r.body or r.err, "where": after})

    async def monitor(self):
        down = 0
        while True:
            r = await self.client.health()
            self.health_log.append((time.time(), r.status, r.ms))
            ok = r.status == 200 and r.body == {"status": "ok"}
            if not ok:
                down += 1
                self.rep.crit(f"/health failed: {r.status} {r.err or r.raw[:80]}")
            elif r.ms > 2500:
                self.rep.check(STRESS, "health", "/health answers quickly under load", False, {"want": "< 2500 ms", "got": f"{r.ms:.0f} ms"})
            else:
                self.rep.check(STRESS, "health", "/health answers quickly under load", True)
            await asyncio.sleep(2)

    async def preflight(self):
        h = await self.client.health()
        if h.status != 200:
            return f"/health returned {h.status} {h.err or h.raw[:100]}"
        r = await self.canary_start_safe()
        if isinstance(r, str): return r
        if r.status != 200:
            return f"a plain card payment got {r.status} {r.err or r.raw[:100]}"

    async def canary_start_safe(self):
        try:
            return await self.canary_start()
        except NightFailed as x:
            return f"the server cannot even start a night: {x}. Is POST /decide deployed?"

    async def one(self, name):
        a = ATTACKS[name]
        t = time.time()
        try:
            await a["fn"](self)
        except NightFailed as x:
            self.rep.check(a["dim"], name, "night could start", False, {"want": "ACK", "got": str(x)})
        except Exception:
            self.rep.note(f"VENOM BUG in {name} (not the server's fault): {traceback.format_exc()[-400:]}")
        p, n = self.rep.attacks.get(name, (0, 0))
        print(f"  {'ok  ' if p == n else 'FAIL'} {name:24} {p}/{n} checks  {time.time() - t:.1f}s", flush=True)

    async def execute(self, names, parallel=4):
        marks = [n for n in names if ATTACKS[n]["group"] == "marks"]
        stress = [n for n in names if ATTACKS[n]["group"] != "marks"]
        mon = asyncio.create_task(self.monitor())
        try:
            if marks: print(f"\ncorrectness attacks ({parallel} at a time)")
            sem = asyncio.Semaphore(parallel)

            async def guarded(n):
                async with sem:
                    if len(self.texts) > self.max_texts:
                        self.rep.note(f"skipped {n}: rule-text budget ({self.max_texts}) used up"); return
                    await self.one(n)
            await asyncio.gather(*[guarded(n) for n in marks])
            if marks: await self.canary_check("the correctness attacks")
            if stress: print("\nstress attacks (one at a time, lightest first)")
            for n in stress:
                await self.one(n)
                await self.canary_check(n)
        finally:
            mon.cancel()
        bad = [h for h in self.health_log if h[1] != 200]
        self.rep.note(f"/health pinged {len(self.health_log)} times during the run, {len(bad)} failures")
        self.rep.note(f"{self.requests} /decide requests, {len(self.texts)} different rule texts sent")


EMPTY = ruleset()
