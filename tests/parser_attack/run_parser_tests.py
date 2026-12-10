#!/usr/bin/env python3
"""Attack suite runner for Tanjid's rule_parser.py.
Usage: python3 run_parser_tests.py path/to/rule_parser.py [--only FE-,ANCHOR] [--strict-order]
Writes report_parser.txt and report_parser.json next to this file."""
import argparse, copy, importlib.util, json, os, sys, time, traceback
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
UNDEF = "x.undefined"
FEATURES = {"f.agents_90m", "f.bills_20m", "f.card_30m", "f.card_cnt_5m", "f.card_count_10m", "f.card_max_120m", "f.card_max_30m",
            "f.card_txn_15m", "f.cash_count_60m", "f.cash_max_45m", "f.cashouts_10m", "f.cp_senders_30m", "f.cust_amt_60m", "f.dev_big_60m",
            "f.dev_fail_30m", "f.dev_people_60m", "f.devices_60m", "f.failed_25m", "f.last_memo", "f.last_out_memo", "f.last_reset_method",
            "f.mins_since_device_change", "f.mins_since_fail", "f.mins_since_login", "f.mins_since_out", "f.mins_since_reset",
            "f.mins_since_sim_swap", "f.new_device", "f.out_cnt_60m", "f.out_new_sum_90m", "f.out_sum_30m_inc", "f.payers_60m",
            "f.senders_15m", "f.senders_to_cp_60m", "f.small_card_10m", "f.tr_max_60m"}
FEATURES |= {f"f.failed_logins_{n}m" for n in (20, 30, 45, 60)} | {f"f.out_count_{n}m" for n in (10, 15, 20, 25, 30)} | {f"f.out_sum_{n}m" for n in (15, 30, 60, 90)}
BUILTINS = {"account.balance", "txn.hour", "txn.geo_is_home", "txn.amount_pct_of_monthly_avg", "counterparty.is_new",
            "counterparty.first_seen_days", "counterparty.confirmed_fraud", "counterparty.mins_since_beneficiary_add"}
OPS = {"eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing"}
def known(f): return isinstance(f, str) and (f in FEATURES or f in BUILTINS or f.startswith("event."))

def jkey(x): return json.dumps(x, sort_keys=True, ensure_ascii=False)

def canon(c, strict_order=False):
    """Semantic canonical form (RL 1.3): unwrap 1-child all/any, flatten same-kind nesting, children order-insensitive
    (conditions are pure true/false, RL 1.3 'nothing ever raises'), undefined-fact leaves collapse (always false unless is_missing)."""
    if not isinstance(c, dict): return ["BAD", jkey(c)]
    if "fact" in c:
        f, op, v = c.get("fact"), c.get("op"), c.get("value")
        if op == "is_missing": v = None
        if not known(f):
            return ["UNDEF_IS_MISSING"] if op == "is_missing" else ["FALSE"]
        return ["leaf", f, op, jkey(v)]
    if "not" in c and len(c) == 1:
        inner = canon(c["not"], strict_order)
        if inner[0] == "not": return inner[1]
        return ["not", inner]
    for kind in ("all", "any"):
        if kind in c and len(c) == 1 and isinstance(c[kind], list):
            kids = []
            for k in c[kind]:
                ck = canon(k, strict_order)
                if ck[0] == kind: kids.extend(ck[1])
                else: kids.append(ck)
            if len(kids) == 1: return kids[0]
            if not strict_order: kids = sorted(kids, key=jkey)
            return [kind, kids]
    return ["BAD", jkey(c)]

def norm_exact(c):
    if isinstance(c, dict):
        d = {k: norm_exact(v) for k, v in c.items()}
        if d.get("op") == "is_missing": d["value"] = None
        if "fact" in d and not known(d["fact"]): d["fact"] = UNDEF
        return d
    if isinstance(c, list): return [norm_exact(x) for x in c]
    return c

def leaves(cn, out=None):
    out = [] if out is None else out
    if cn[0] in ("leaf", "FALSE", "UNDEF_IS_MISSING", "BAD"): out.append(jkey(cn))
    elif cn[0] == "not": leaves(cn[1], out)
    elif cn[0] in ("all", "any"):
        for k in cn[1]: leaves(k, out)
    return out

def describe(cn):
    if cn[0] == "leaf": return f"{cn[1]} {cn[2]} {cn[3]}"
    if cn[0] == "FALSE": return "<undefined fact: always false>"
    if cn[0] == "UNDEF_IS_MISSING": return "<undefined fact is_missing: true>"
    if cn[0] == "not": return f"NOT({describe(cn[1])})"
    if cn[0] in ("all", "any"): return f"{cn[0].upper()}[" + ", ".join(describe(k) for k in cn[1]) + "]"
    return f"BAD {cn[1:]}"

def diff(exp_cn, got_cn):
    e, g = leaves(exp_cn), leaves(got_cn)
    missing = [x for x in e if x not in g]; extra = [x for x in g if x not in e]
    pretty = lambda s: describe(json.loads(s))
    msg = []
    if missing: msg.append("missing: " + "; ".join(pretty(x) for x in missing))
    if extra: msg.append("unexpected: " + "; ".join(pretty(x) for x in extra))
    if not msg: msg.append("same leaves, different grouping/negation")
    msg.append("expected=" + describe(exp_cn)); msg.append("got=" + describe(got_cn))
    return " | ".join(msg)

def load(path):
    spec = importlib.util.spec_from_file_location("rule_parser_under_test", path)
    m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m
    spec.loader.exec_module(m); return m

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("parser", nargs="?", default=os.path.join(os.path.dirname(HERE), "..", "app", "compiler", "parser.py"), help="path to the parser (default: app/compiler/parser.py)"); ap.add_argument("--only", default="")
    ap.add_argument("--strict-order", action="store_true", help="also require child order inside all/any to match")
    a = ap.parse_args()
    data = json.load(open(os.path.join(HERE, "cases.json"), encoding="utf-8"))
    cases = data["cases"]
    if a.only: cases = [c for c in cases if any(c["id"].startswith(p) or c["category"] == p for p in a.only.split(","))]
    res, api = [], []
    t0 = time.perf_counter(); m = load(a.parser); load_ms = (time.perf_counter() - t0) * 1000
    def apic(name, ok, detail=""): api.append({"check": name, "verdict": "PASS" if ok else "FAIL", "detail": detail})
    apic("import time < 1000 ms", load_ms < 1000, f"{load_ms:.1f} ms")
    for n in ("compile_rule", "compile_ruleset", "facts_read"): apic(f"has {n}()", callable(getattr(m, n, None)))
    apic("has CompilationError(Exception)", isinstance(getattr(m, "CompilationError", None), type) and issubclass(m.CompilationError, Exception))
    apic("LOG is a list", isinstance(getattr(m, "LOG", None), list))
    apic("FALLBACK attribute exists (default None)", hasattr(m, "FALLBACK") and m.FALLBACK is None, repr(getattr(m, "FALLBACK", "<absent>")))
    CE = getattr(m, "CompilationError", Exception)
    if not callable(getattr(m, "compile_rule", None)):
        print("compile_rule missing; abort"); sys.exit(2)

    # ---- speed: cold compile of a 10-rule ruleset (texts not seen before)
    speed_rules = [dict(c["rule"]) for c in data["cases"] if c["category"] == "kw-feature"][:10]
    try:
        t0 = time.perf_counter(); m.compile_ruleset({"version": "SPEED", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": speed_rules})
        ms = (time.perf_counter() - t0) * 1000
        apic("cold compile_ruleset of 10 rules < 50 ms", ms < 50, f"{ms:.1f} ms")
    except Exception as e:
        apic("cold compile_ruleset of 10 rules < 50 ms", False, f"raised {type(e).__name__}: {e}")

    # ---- per-rule cases
    for c in cases:
        r = {"id": c["id"], "category": c["category"], "spec": c["spec"], "text": c["rule"]["text"], "manual": c["manual"], "note": c["note"],
             "expected": c["expected"], "got": None, "problems": [], "verdict": "PASS", "exact": False, "ms": None}
        rule_in = copy.deepcopy(c["rule"])
        try:
            t0 = time.perf_counter(); got = m.compile_rule(rule_in); r["ms"] = round((time.perf_counter() - t0) * 1000, 2)
        except Exception as e:
            r["got"] = f"{type(e).__name__}: {e}"; r["problems"].append("EXCEPTION " + traceback.format_exc(limit=3).strip().splitlines()[-1])
            r["verdict"] = "FAIL"; res.append(r); continue
        r["got"] = got
        if rule_in != c["rule"]: r["problems"].append("input rule dict was mutated")
        exp = c["expected"]
        if not isinstance(got, dict): r["problems"].append("result is not a dict")
        else:
            for k in ("id", "priority", "enabled"):
                if got.get(k) != exp[k] or type(got.get(k)) != type(exp[k]): r["problems"].append(f"{k}: expected {exp[k]!r} got {got.get(k)!r} (passthrough)")
            th = got.get("then") if isinstance(got.get("then"), dict) else {}
            for k in ("decision", "reason", "freeze"):
                if th.get(k) != exp["then"][k] or type(th.get(k)) != type(exp["then"][k]):
                    r["problems"].append(f"then.{k}: expected {exp['then'][k]!r} got {th.get(k)!r}")
            if got.get("stop") is not exp["stop"]: r["problems"].append(f"stop: expected {exp['stop']!r} got {got.get('stop')!r}")
            w = got.get("when")
            r["exact"] = norm_exact(w) == norm_exact(exp["when"])
            ec, gc = canon(exp["when"], a.strict_order), canon(w, a.strict_order)
            if ec != gc: r["problems"].append("when: " + diff(ec, gc))
            # structural sanity: ops valid, no event-type padding
            def walk(x):
                if isinstance(x, dict):
                    if "fact" in x and x.get("op") not in OPS: r["problems"].append(f"invalid op {x.get('op')!r}")
                    for v in x.values(): walk(v)
                elif isinstance(x, list):
                    for v in x: walk(v)
            walk(w)
            # determinism: second compile identical
            try:
                again = m.compile_rule(copy.deepcopy(c["rule"]))
                if jkey(again) != jkey(got): r["problems"].append("non-deterministic: second compile differs")
            except Exception as e: r["problems"].append(f"second compile raised {e}")
        if r["problems"]: r["verdict"] = "MANUAL" if c["manual"] else "FAIL"
        res.append(r)

    # ---- ruleset cases
    rs_res = []
    for rc in data["rulesets"]:
        x = {"id": rc["id"], "spec": rc["spec"], "problems": [], "verdict": "PASS"}
        try:
            out = m.compile_ruleset(copy.deepcopy(rc["ruleset"]))
            if out.get("version") != rc["ruleset"]["version"]: x["problems"].append("version not preserved")
            if out.get("default") != rc["ruleset"]["default"]: x["problems"].append("default not preserved")
            if len(out.get("rules", [])) != len(rc["ruleset"]["rules"]): x["problems"].append("rule count differs")
            fr = m.facts_read(out)
            if set(fr) != set(rc["facts_read"]): x["problems"].append(f"facts_read expected {sorted(rc['facts_read'])} got {sorted(fr)}")
            x["facts_read"] = sorted(fr)
        except Exception as e:
            x["problems"].append(f"raised {type(e).__name__}: {e}")
        if x["problems"]: x["verdict"] = "FAIL"
        rs_res.append(x)

    # ---- robustness / contract
    rob = []
    def rb(name, fn, expect):
        try: out = fn(); ok = expect == "no-raise"; detail = "returned " + jkey(out)[:200]
        except CE as e: ok = expect in ("CompilationError", "no-crash"); detail = f"CompilationError: {e}"
        except Exception as e: ok = False; detail = f"{type(e).__name__}: {e} (only CompilationError may escape)"
        if expect == "no-crash" and "returned" in detail: ok = True
        rob.append({"check": name, "verdict": "PASS" if ok else "FAIL", "detail": detail})
    R = lambda t, i="ROB": {"id": i, "priority": 1, "enabled": True, "text": t}
    rb("text with no outcome -> CompilationError", lambda: m.compile_rule(R("The weather in Rajshahi is pleasant tonight.")), "CompilationError")
    rb("empty text -> CompilationError (not crash)", lambda: m.compile_rule(R("")), "CompilationError")
    rb("unknown phrase in ruleset -> compile_ruleset must not raise", lambda: m.compile_ruleset({"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [R("If the moon phase index is 3 or more, hold it for the analysts as mule activity and keep checking the rest.")]}), "no-raise")
    rb("non-breaking spaces / tabs", lambda: m.compile_rule(R("If\u00a0the amount is\t50000 Taka or more, decline it as mule activity and don't check any further rules.")), "no-crash")
    rb("Windows newlines", lambda: m.compile_rule(R("If the amount is 50000 Taka or more,\r\ndecline it as mule activity and\r\ndon't check any further rules.")), "no-crash")
    rb("very long quoted list (200 values)", lambda: m.compile_rule(R("If the memo contains any of these, ignoring case: " + ", ".join(f'"w{i}"' for i in range(200)) + ", hold it for the analysts as mule activity and keep checking the rest.")), "no-raise")
    rb("missing text key", lambda: m.compile_rule({"id": "X", "priority": 1, "enabled": True}), "CompilationError")
    rb("compile_ruleset with no rules key", lambda: m.compile_ruleset({"version": "v", "default": {"decision": "APPROVE", "reason": "NONE"}}), "no-crash")
    log = list(getattr(m, "LOG", []) or [])

    # ---- report
    tot = {"PASS": 0, "FAIL": 0, "MANUAL": 0}; bycat = {}
    for r in res:
        tot[r["verdict"]] += 1; b = bycat.setdefault(r["category"], {"PASS": 0, "FAIL": 0, "MANUAL": 0}); b[r["verdict"]] += 1
    nonexact = sum(1 for r in res if r["verdict"] == "PASS" and not r["exact"])
    slow = [r for r in res if r["ms"] and r["ms"] > 50]
    L = [f"RULE PARSER ATTACK REPORT  parser={a.parser}  child-order={'strict' if a.strict_order else 'ignored (semantic)'}",
         f"rule cases: {len(res)}  PASS={tot['PASS']}  FAIL={tot['FAIL']}  MANUAL={tot['MANUAL']}   (passing but not byte-identical shape: {nonexact})",
         f"ruleset cases: {sum(x['verdict']=='PASS' for x in rs_res)}/{len(rs_res)} pass   api: {sum(x['verdict']=='PASS' for x in api)}/{len(api)}   robustness: {sum(x['verdict']=='PASS' for x in rob)}/{len(rob)}",
         f"slowest single compile: {max((r['ms'] or 0) for r in res):.2f} ms; >50 ms: {len(slow)}", "", "BY CATEGORY:"]
    L += [f"  {k:<14} pass={v['PASS']:<4} fail={v['FAIL']:<4} manual={v['MANUAL']}" for k, v in sorted(bycat.items())]
    L += ["", "API / SPEED:"] + [f"  [{x['verdict']}] {x['check']} {x['detail']}" for x in api]
    L += ["", "RULESETS / facts_read:"] + [f"  [{x['verdict']}] {x['id']} ({x['spec']}) {'; '.join(x['problems'])}" for x in rs_res]
    L += ["", "ROBUSTNESS:"] + [f"  [{x['verdict']}] {x['check']} -> {x['detail']}" for x in rob]
    L += ["", "FAILURES (and MANUAL):"]
    for r in res:
        if r["verdict"] == "PASS": continue
        L.append(f"--- [{r['verdict']}] {r['id']} ({r['category']}; {r['spec']})")
        L.append(f"    text    : {r['text']}")
        for p in r["problems"]: L.append(f"    problem : {p}")
        if r["manual"]: L.append(f"    manual  : {r['manual']}")
        if r["note"]: L.append(f"    note    : {r['note']}")
        e = {k: r["expected"][k] for k in ("when", "then", "stop")}
        L.append(f"    expected: {jkey(e)}")
        L.append(f"    got     : {jkey(r['got'])[:1500]}")
    L += ["", f"PARSER LOG ({len(log)} entries, first 150):"] + [f"  {jkey(list(x) if isinstance(x, tuple) else x)[:300]}" for x in log[:150]]
    open(os.path.join(HERE, "report_parser.txt"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    json.dump({"totals": tot, "by_category": bycat, "api": api, "rulesets": rs_res, "robustness": rob, "cases": res,
               "log": [list(x) if isinstance(x, tuple) else x for x in log]}, open(os.path.join(HERE, "report_parser.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False, default=str)
    print("\n".join(L[:12 + len(bycat)]))
    print(f"\nfull report: {os.path.join(HERE, 'report_parser.txt')}")
    sys.exit(0 if tot["FAIL"] == 0 else 1)

if __name__ == "__main__":
    main()
