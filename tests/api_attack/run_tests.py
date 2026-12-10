#!/usr/bin/env python3
"""Night Watch test runner.
Usage: python3 run_tests.py https://your-api.example.com [--suite all|public|hidden|extra] [--nights H01,H05] [--parallel 4]
Writes reports/report_<runid>.json and reports/report_<runid>.txt"""
import argparse, json, os, sys, time, threading, uuid, copy, http.client, ssl
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
LIMIT_MS = 8000
SPEC = {"status": "PS 5.1 / 8.4", "decision": "PS 8.2, 10.2", "reason_codes": "PS 8.2, 8.3, 10.2",
        "matched_rules": "PS 8.2, RL 1.2", "actions": "PS 10.2 step 6, 10.5", "balance_after": "PS 8.2, 10.1",
        "facts": "PS 8.2 facts, RL 1.5-1.6, keyword table", "error": "PS 8.4", "latency": "PS 6.2, 12 (8 s limit)",
        "json": "PS 5.1 (body must be JSON)"}
MONEY = {"SALARY_CREDIT", "REMITTANCE_IN", "TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}

class Client:
    def __init__(self, base, timeout):
        u = urlparse(base.rstrip("/"))
        self.scheme, self.host, self.port, self.prefix = u.scheme, u.hostname, u.port, u.path
        self.timeout = timeout
        self.local = threading.local()
    def _conn(self):
        if self.scheme == "https":
            return http.client.HTTPSConnection(self.host, self.port or 443, timeout=self.timeout, context=ssl.create_default_context())
        return http.client.HTTPConnection(self.host, self.port or 80, timeout=self.timeout)
    def request(self, method, path, body=None, headers=None):
        h = {"Content-Type": "application/json"} if body is not None else {}
        h.update(headers or {})
        t0 = time.time()
        conn = self._conn()
        try:
            conn.request(method, self.prefix + path, body=body.encode() if isinstance(body, str) else body, headers=h)
            r = conn.getresponse(); raw = r.read().decode("utf-8", "replace")
            ms = (time.time() - t0) * 1000
            try: js = json.loads(raw); isjson = True
            except Exception: js = None; isjson = False
            return {"status": r.status, "json": js, "is_json": isjson, "raw": raw[:2000], "ms": round(ms, 1),
                    "content_type": r.getheader("Content-Type")}
        except Exception as e:
            return {"status": None, "json": None, "is_json": False, "raw": f"{type(e).__name__}: {e}", "ms": round((time.time() - t0) * 1000, 1)}
        finally:
            conn.close()

def same_json(a, b):
    if type(a) is bool or type(b) is bool: return type(a) is bool and type(b) is bool and a == b
    if isinstance(a, list) and isinstance(b, list): return len(a) == len(b) and all(same_json(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict): return a.keys() == b.keys() and all(same_json(a[k], b[k]) for k in a)
    return a == b and type(a) == type(b) if not (isinstance(a, (int, float)) and isinstance(b, (int, float))) else a == b

def compare(expect, resp, money, manual):
    """returns list of checks: (field, verdict in PASS/FAIL/MANUAL/WARN, expected, got)"""
    checks = []
    def add(f, ok, e, g, sev=None):
        v = "PASS" if ok else ("MANUAL" if (f in manual or f.split(".")[0] in manual) else "FAIL")
        if sev and not ok: v = sev
        checks.append({"field": f, "verdict": v, "expected": e, "got": g, "spec": SPEC.get(f.split(".")[0].split("[")[0], "")})
    if resp["status"] is None:
        add("status", False, expect["status"], resp["raw"]); return checks
    add("status", resp["status"] == expect["status"], expect["status"], resp["status"])
    if not resp["is_json"]:
        add("json", False, "JSON body", resp["raw"][:300]); return checks
    eb, gb = expect["body"], resp["json"]
    if not isinstance(gb, dict):
        add("json", False, "JSON object", gb); return checks
    if expect["status"] != 200:
        add("error", gb.get("error") == eb.get("error"), eb.get("error"), gb.get("error")); return checks
    if resp["status"] != 200: return checks
    for f in ("decision", "reason_codes", "matched_rules", "actions"):
        add(f, same_json(gb.get(f), eb.get(f)), eb.get(f), gb.get(f))
    if money:
        add("balance_after", same_json(gb.get("balance_after"), eb.get("balance_after")), eb.get("balance_after"), gb.get("balance_after"))
        if not isinstance(gb.get("explanation"), str):
            add("explanation", False, "string (required on money events, not scored)", gb.get("explanation"), sev="WARN")
    else:
        if gb.get("balance_after") is not None:
            add("balance_after", False, "absent or null on non-money events", gb.get("balance_after"))
    ef = eb.get("facts")
    if ef is not None:
        gf = gb.get("facts") if isinstance(gb.get("facts"), dict) else {}
        for k, v in ef.items():
            if k not in gf:
                add("facts." + k, v is None, v, "<absent>", sev="WARN" if v is None else None)
            else:
                add("facts." + k, same_json(gf[k], v), v, gf[k])
        for k in gf:
            if k not in ef and k.startswith("event."):
                add("facts." + k, False, "not echoed (PS 8.2: do not echo event.* fields)", gf[k], sev="WARN")
            elif k not in ef and (k.startswith("f.") or k.startswith("account.") or k.startswith("txn.") or k.startswith("counterparty.")):
                add("facts." + k, False, "only facts read by ENABLED live rules (PS 8.2)", gf[k], sev="WARN")
    return checks

def rewrite(ev, suffix):
    ev = copy.deepcopy(ev)
    if isinstance(ev, dict) and isinstance(ev.get("session_id"), str): ev["session_id"] = ev["session_id"] + suffix
    return ev

def public_to_night(pub):
    steps, i, d = [], 0, pub["deliveries"]
    while i < len(d):
        x = d[i]
        exp = {"status": x["status"], "body": x["body"], "money": x["event"]["type"] in MONEY}
        if x.get("wave") == "ooo":
            blk = [x]; j = i + 1
            while j < len(d) and d[j].get("wave") == "ooo" and d[j].get("block") == x.get("block"): blk.append(d[j]); j += 1
            steps.append({"kind": "ooo", "events": [b["event"] for b in blk], "stagger_ms": 50, "note": "public ooo wave",
                          "expects": [{"status": b["status"], "body": b["body"], "money": b["event"]["type"] in MONEY} for b in blk]})
            i = j; continue
        steps.append({"kind": "send", "event": x["event"], "expect": exp, "note": "public"}); i += 1
    sid = d[0]["event"]["session_id"]
    return {"night": "PUBLIC-" + pub["night"], "session_id": sid, "category": "public", "title": "Night 0 public test (" + pub["night"] + ")",
            "spec": "PS 14", "gap_timeout_ms": d[0]["event"]["config"]["gap_timeout_ms"], "steps": steps}

def run_night(cl, night, suffix, log):
    results = []
    def record(step, ev, exp, resp, idx=None, raw=None):
        manual = exp.get("manual_fields", [])
        checks = compare(exp, resp, exp.get("money", False), manual)
        lim = LIMIT_MS
        if resp["ms"] > lim: checks.append({"field": "latency", "verdict": "FAIL", "expected": f"<= {lim} ms", "got": resp["ms"], "spec": SPEC["latency"]})
        fails = [c for c in checks if c["verdict"] == "FAIL"]
        seq = ev.get("seq") if isinstance(ev, dict) else step.get("seq")
        results.append({"night": night["night"], "category": night["category"], "kind": step["kind"], "seq": seq,
                        "type": ev.get("type") if isinstance(ev, dict) else None, "note": exp.get("note") or step.get("note", ""),
                        "request": raw if raw is not None else ev, "expected": {"status": exp["status"], "body": exp["body"]},
                        "manual_fields": manual,
                        "response": {"status": resp["status"], "body": resp["json"] if resp["is_json"] else resp["raw"]},
                        "ms": resp["ms"], "checks": checks,
                        "verdict": "FAIL" if fails else ("MANUAL" if any(c["verdict"] == "MANUAL" for c in checks) else "PASS")})
    def post(ev):
        return cl.request("POST", "/decide", json.dumps(ev, ensure_ascii=False))
    for step in night["steps"]:
        k = step["kind"]
        if k == "drop": continue
        if k == "late": time.sleep(step["wait_ms"] / 1000)
        if k in ("send", "dup", "mismatch", "late"):
            ev = rewrite(step["event"], suffix); record(step, ev, step["expect"], post(ev))
        elif k == "invalid":
            if "raw_body" in step:
                resp = cl.request("POST", "/decide", step["raw_body"]); record(step, {"seq": step.get("seq")}, step["expect"], resp, raw=step["raw_body"])
            else:
                ev = rewrite(step["event"], suffix); record(step, ev, step["expect"], post(ev))
        elif k in ("ooo", "rush"):
            evs = [rewrite(e, suffix) for e in step["events"]]
            out = [None] * len(evs); ths = []
            go = threading.Event()
            def worker(i, e, delay):
                if k == "rush": go.wait()
                else: time.sleep(delay)
                out[i] = post(e)
            for i, e in enumerate(evs):
                t = threading.Thread(target=worker, args=(i, e, i * step.get("stagger_ms", 50) / 1000)); t.start(); ths.append(t)
            go.set()
            for t in ths: t.join()
            for i, e in enumerate(evs): record(step, e, step["expects"][i], out[i])
    log(f"  done {night['night']:<14} {sum(r['verdict']=='PASS' for r in results)}/{len(results)} pass")
    return results

def extra_checks(cl):
    """Endpoint-level checks: /health, wrong methods, unknown path."""
    out = []
    r = cl.request("GET", "/health")
    ok = r["status"] == 200 and r["is_json"] and r["json"] == {"status": "ok"}
    out.append({"night": "ENDPOINTS", "category": "health", "kind": "health", "seq": None, "type": None,
                "note": "GET /health -> 200 {\"status\":\"ok\"}", "request": "GET /health",
                "expected": {"status": 200, "body": {"status": "ok"}}, "response": {"status": r["status"], "body": r["json"] if r["is_json"] else r["raw"]},
                "ms": r["ms"], "checks": [], "manual_fields": [], "verdict": "PASS" if ok else "FAIL"})
    for m, p, note in (("GET", "/decide", "GET on /decide (not defined by spec; must not crash)"),
                       ("POST", "/health", "POST on /health (not defined)"), ("GET", "/nope", "unknown path")):
        r = cl.request(m, p, "{}" if m == "POST" else None)
        out.append({"night": "ENDPOINTS", "category": "wrong-method", "kind": "info", "seq": None, "type": None, "note": note,
                    "request": f"{m} {p}", "expected": "any 4xx; server stays up (spec does not define)", "manual_fields": [],
                    "response": {"status": r["status"], "body": r["raw"][:200]}, "ms": r["ms"], "checks": [],
                    "verdict": "PASS" if (r["status"] or 0) in range(400, 500) else "MANUAL"})
    r = cl.request("POST", "/decide", json.dumps({"session_id": "S-x", "seq": 1}), headers={"Content-Type": "text/plain"})
    out.append({"night": "ENDPOINTS", "category": "validation", "kind": "info", "seq": None, "type": None,
                "note": "missing type/ts with text/plain content type -> expect 400 MISSING_FIELD (grader always sends JSON; check manually)",
                "request": r and '{"session_id":"S-x","seq":1}', "expected": {"status": 400, "body": {"error": "MISSING_FIELD"}}, "manual_fields": [],
                "response": {"status": r["status"], "body": r["json"] if r["is_json"] else r["raw"]}, "ms": r["ms"], "checks": [],
                "verdict": "PASS" if r["status"] == 400 and isinstance(r["json"], dict) and r["json"].get("error") == "MISSING_FIELD" else "MANUAL"})
    return out

def fmt(x, n=1500):
    s = json.dumps(x, ensure_ascii=False) if not isinstance(x, str) else x
    return s if len(s) <= n else s[:n] + " …"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base_url")
    ap.add_argument("--suite", default="all", choices=["all", "public", "hidden", "extra"])
    ap.add_argument("--nights", default="", help="comma list of night ids, e.g. H01,H18")
    ap.add_argument("--parallel", type=int, default=4, help="nights run concurrently (isolation/concurrency)")
    ap.add_argument("--wait-health", type=int, default=90, help="seconds to wait for /health (cold start)")
    ap.add_argument("--timeout", type=float, default=15.0)
    ap.add_argument("--repeat", type=int, default=1, help="replay every night N times in fresh sessions (AI consistency check)")
    args = ap.parse_args()
    cl = Client(args.base_url, args.timeout)
    run_id = time.strftime("%H%M%S") + "-" + uuid.uuid4().hex[:4]
    suffix = "-" + run_id
    print(f"run {run_id} against {args.base_url}")
    t0 = time.time()
    while True:
        r = cl.request("GET", "/health")
        if r["status"] == 200 or time.time() - t0 > args.wait_health: break
        time.sleep(3)
    print(f"health: {r['status']} {r['raw'][:100]} ({r['ms']} ms)")
    nights = []
    if args.suite in ("all", "public"):
        nights.append(public_to_night(json.load(open(os.path.join(HERE, "data", "public_P-03.json"), encoding="utf-8"))))
    if args.suite in ("all", "hidden"):
        nights += json.load(open(os.path.join(HERE, "data", "hidden_nights.json"), encoding="utf-8"))
    if args.nights:
        want = set(args.nights.split(","))
        nights = [n for n in nights if n["night"] in want or n["night"].replace("PUBLIC-", "") in want]
    results = extra_checks(cl) if args.suite in ("all", "extra") else []
    lock = threading.Lock()
    def log(m):
        with lock: print(m, flush=True)
    jobs = [(n, suffix + (f"-r{i}" if args.repeat > 1 else "")) for i in range(args.repeat) for n in nights]
    with ThreadPoolExecutor(max_workers=max(1, args.parallel)) as ex:
        for res in ex.map(lambda j: run_night(cl, j[0], j[1], log), jobs): results += res
    # ---- report
    os.makedirs(os.path.join(HERE, "reports"), exist_ok=True)
    base = os.path.join(HERE, "reports", f"report_{run_id}")
    tot = {"PASS": 0, "FAIL": 0, "MANUAL": 0}
    bycat = {}
    for r in results:
        tot[r["verdict"]] = tot.get(r["verdict"], 0) + 1
        c = bycat.setdefault(r["category"], {"PASS": 0, "FAIL": 0, "MANUAL": 0}); c[r["verdict"]] += 1
    nchecks = sum(len(r["checks"]) for r in results); nfail = sum(1 for r in results for c in r["checks"] if c["verdict"] == "FAIL")
    lat = sorted(r["ms"] for r in results if r["ms"] is not None)
    summary = {"run_id": run_id, "base_url": args.base_url, 
               "requests": len(results), "totals": tot, "by_category": bycat, "field_checks": nchecks, "failed_field_checks": nfail,
               "latency_ms": {"max": lat[-1] if lat else None, "p50": lat[len(lat) // 2] if lat else None, "over_8s": sum(1 for x in lat if x > LIMIT_MS)}}
    json.dump({"summary": summary, "results": results}, open(base + ".json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    L = [f"NIGHT WATCH TEST REPORT  run={run_id}  url={args.base_url}",
         f"requests={len(results)}  PASS={tot['PASS']}  FAIL={tot['FAIL']}  MANUAL={tot['MANUAL']}  field-check failures={nfail}/{nchecks}",
         f"latency: max={summary['latency_ms']['max']} ms  p50={summary['latency_ms']['p50']} ms  over 8s={summary['latency_ms']['over_8s']}", "",
         "BY CATEGORY:"] + [f"  {k:<26} pass={v['PASS']:<4} fail={v['FAIL']:<4} manual={v['MANUAL']}" for k, v in sorted(bycat.items())] + ["", "FAILURES:"]
    for r in results:
        if r["verdict"] == "PASS": continue
        bad = [c for c in r["checks"] if c["verdict"] in ("FAIL", "MANUAL")]
        L.append(f"--- [{r['verdict']}] {r['night']} seq={r['seq']} {r['type'] or ''} ({r['kind']}) :: {r['note']}")
        for c in bad:
            L.append(f"    {c['verdict']:<6} {c['field']}: expected {fmt(c['expected'], 300)}  got {fmt(c['got'], 300)}   [{c['spec']}]")
        if r["manual_fields"]: L.append(f"    (manual fields — spec ambiguous: {r['manual_fields']})")
        L.append(f"    request : {fmt(r['request'])}")
        L.append(f"    expected: {fmt(r['expected'])}")
        L.append(f"    response: {fmt(r['response'])}  ({r['ms']} ms)")
    warns = [(r, c) for r in results for c in r["checks"] if c["verdict"] == "WARN"]
    if warns:
        L += ["", f"WARNINGS (not graded / style): {len(warns)}"]
        for r, c in warns[:60]: L.append(f"  {r['night']} seq={r['seq']} {c['field']}: expected {fmt(c['expected'],120)} got {fmt(c['got'],120)}")
    open(base + ".txt", "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L[:8 + len(bycat)]))
    print(f"\nreport: {base}.txt\n        {base}.json")

if __name__ == "__main__":
    main()
