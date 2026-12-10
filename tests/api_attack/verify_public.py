"""Checks the reference engine (nwref) reproduces every expected body of the public Night 0 file."""
import json, os, sys
import gen_hidden as G, nwref as R
[fn() for fn in G.NIGHTS]  # registers all rule texts
pub = json.load(open(os.path.join(G.HERE, "data", "public_P-03.json"), encoding="utf-8"))
evs = {d["event"]["seq"]: d for d in pub["deliveries"]}
n = None; bad = 0
for s in sorted(evs):
    d = evs[s]
    if s == 1: n = R.Night(d["event"], G.compiler); got = n.responses[1]
    else: got = n.process(d["event"])
    st, body = got
    exp = d["body"]
    keys = [k for k in exp if k != "explanation"]
    diff = {k: (exp[k], body.get(k)) for k in keys if exp[k] != body.get(k)}
    if st != d["status"] or diff: bad += 1; print("MISMATCH seq", s, st, diff)
    else: print("ok seq", s, body.get("decision"), body.get("facts", ""))
print("PUBLIC VERIFIED" if not bad else f"{bad} mismatches"); sys.exit(1 if bad else 0)
