"""Collects checks, estimates marks, and writes the report."""
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

MARKS = {"Facts & features": 18, "Rule engine": 14, "Concurrency": 12, "Out-of-order handling": 12,
         "Consequences (Taka)": 12, "Ledger": 10, "Idempotency": 9, "Validation": 7, "Isolation": 6}
FACTS, RULES, CONC, OOO, TAKA, LEDGER, IDEM, VALID, ISOL = MARKS
STRESS = "Stress (no marks)"


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, math.ceil(p * len(xs)) - 1)] if xs else 0


class Report:
    def __init__(self, out=None):
        self.out = Path(out) if out else None
        self.tally = defaultdict(lambda: [0, 0])
        self.attacks = defaultdict(lambda: [0, 0])
        self.fails, self.warns, self.notes, self.lat = [], [], [], []
        self.readings = Counter()
        self.critical = []

    def check(self, dim, attack, what, ok, detail=None, soft=False):
        """soft: the spec does not say it outright, so it is reported but costs no marks."""
        if soft:
            if not ok: self.warns.append({"attack": attack, "dim": dim, "what": what, **(detail or {})})
            return ok
        self.tally[dim][0] += bool(ok); self.tally[dim][1] += 1
        self.attacks[attack][0] += bool(ok); self.attacks[attack][1] += 1
        if not ok:
            self.fails.append({"attack": attack, "dim": dim, "what": what, **(detail or {})})
        return ok

    def note(self, s):
        self.notes.append(s); print("   ", s, flush=True)

    def crit(self, s):
        self.critical.append(s); print("  !!", s, flush=True)

    def estimate(self):
        rows, got, seen = [], 0.0, 0
        for d, m in MARKS.items():
            p, n = self.tally[d] if d in self.tally else (0, 0)
            if n:
                rows.append((d, p, n, m * p / n, m)); got += m * p / n; seen += m
            else:
                rows.append((d, 0, 0, None, m))
        return rows, got, seen

    def render(self):
        rows, got, seen = self.estimate()
        o = ["# Venom report", ""]
        if self.critical:
            o += ["## Critical", ""] + [f"- **{c}**" for c in dict.fromkeys(self.critical)] + [""]
        o += ["## Estimated marks", "", "| Dimension | Checks passed | Estimate |", "|---|---|---|"]
        for d, p, n, e, m in rows:
            o.append(f"| {d} | {p}/{n} | {e:.1f} / {m} |" if n else f"| {d} | not tested | - / {m} |")
        o += [f"| **Total of what was tested** | | **{got:.1f} / {seen}** |", ""]
        if STRESS in self.tally:
            o += ["Stress checks passed: %d/%d (no marks, but a crash here costs every mark)" % tuple(self.tally[STRESS]), ""]
        o += ["## Attacks", "", "| Attack | Checks passed |", "|---|---|"]
        o += [f"| {'FAIL' if p < n else 'ok'} {a} | {p}/{n} |" for a, (p, n) in sorted(self.attacks.items(), key=lambda x: x[1][0] / x[1][1])]
        o += ["", "## Failures", ""]
        groups = defaultdict(list)
        for f in self.fails:
            groups[f["attack"], f["what"]].append(f)
        for (a, w), fs in sorted(groups.items(), key=lambda x: -len(x[1])):
            f = fs[0]
            o += [f"### {a}: {w} ({len(fs)}x, {f['dim']})", ""]
            o += [f"- expected `{json.dumps(f.get('want'), ensure_ascii=False)}`, got `{json.dumps(f.get('got'), ensure_ascii=False)[:500]}`"]
            if f.get("where"): o += [f"- first at {f['where']}"]
            if f.get("event"): o += ["", "```json", json.dumps(f["event"], ensure_ascii=False)[:1800], "```"]
            if f.get("rules"): o += ["", "Rules live at the time:", ""] + [f"- `{i}`: {t}" for i, t in f["rules"]]
            o.append("")
        if not groups: o += ["None.", ""]
        if self.warns:
            o += ["## Warnings (the spec is silent or open to reading, so no marks counted)", ""]
            for (a, w), n in Counter((x["attack"], x["what"]) for x in self.warns).most_common():
                ex = next(x for x in self.warns if (x["attack"], x["what"]) == (a, w))
                o.append(f"- {a}: {w} ({n}x), e.g. expected `{json.dumps(ex.get('want'), ensure_ascii=False)}`, got `{json.dumps(ex.get('got'), ensure_ascii=False)[:300]}` {ex.get('where', '')}")
            o.append("")
        if self.readings:
            o += ["## How the server reads the gaps in the spec", ""] + [f"- {k}: {n}x" for k, n in self.readings.most_common()] + [""]
        if self.lat:
            o += ["## Latency", "", f"{len(self.lat)} requests: p50 {pct(self.lat, .5):.0f} ms, p95 {pct(self.lat, .95):.0f} ms, p99 {pct(self.lat, .99):.0f} ms, max {max(self.lat):.0f} ms", ""]
        if self.notes: o += ["## Notes", ""] + [f"- {n}" for n in self.notes] + [""]
        return "\n".join(o)

    def save(self):
        if not self.out: return None
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "report.md").write_text(self.render())
        (self.out / "failures.jsonl").write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in self.fails))
        return self.out / "report.md"
