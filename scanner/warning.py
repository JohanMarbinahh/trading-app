#!/usr/bin/env python3
"""A warning made of five simple measures: distance from the high, daily range, money traded, 60-day strength, 5-day move.
python3 scanner/warning.py OLDCACHE NEWCACHE [ROWS]

The weights are learned from the older months only (to 8 April 2026). On the newer months the worst tenth of the market then did
3.5% worse than the average stock in ten days. It says "stay away", never "buy".
  setups   the same warning on your own past setups of the older months: how did the warned ones do?
  today    which stocks on the page are warned on the newest day
"""
import bisect, json, math, os, pickle, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules, test_edge as e, test_edge_model as m, trainer
from rules import Chart
from test_upswings import line, mean, z


def raw(job):
    s, bars, days = job
    x = Chart(bars)
    at = {d: k for k, d in enumerate(x.D)}
    return [dict(s=s, d=d, y=0.0, px=x.C[at[d]], ok=bool(trainer.ok(x, at[d])), e21=x.C[at[d]] > x.e21[at[d]], **e.extra(x, at[d])) for d in days if d in at and at[d] >= 72]


def place(market, some, w):
    """Where each stock would stand in the market: 0 = worst, 1 = best."""
    names = {q["s"] for q in some}
    g = [q for q in market if q["s"] not in names] + some
    X = [e.normal([q[k] for q in g]) for k in e.KNOWN]
    r = e.two_ranks([sum(a * v[j] for a, v in zip(w, X)) for j in range(len(g))])
    return {q["s"]: a / (len(g) - 1) for q, a in zip(g[-len(some):], r[-len(some):])}


def main():
    m.KEYS = e.KNOWN
    old, cut = pickle.load(open(sys.argv[1], "rb"))
    by = {}
    for q in old:
        by.setdefault(q["d"], []).append(dict(q))
    wed = sorted(d for d in by if len(by[d]) >= 200)
    w = m.teach([m.day([dict(q, base=0, dryup=0) for q in by[d]]) for d in wed])
    print("weights: " + ", ".join(f"{k} {v:+.3f}" for k, v in zip(e.KNOWN, w)))
    data, names, days = trainer.prices()
    if len(sys.argv) > 3:
        rows = [q for q in pickle.load(open(sys.argv[3], "rb"))[0] if q["kind"] != "random"]
        want, per = {}, {}
        for q in rows:
            want.setdefault(q["s"], []).append(q["d"])
        got = [q for part in trainer.pool_map(raw, [(s, [b for b in data[s] if b[0] < cut], d) for s, d in want.items()]) for q in part]
        real = {(q["s"], q["d"]) for q in e.really(got, data)}
        for q in got:
            if (q["s"], q["d"]) in real:
                per.setdefault(q["d"], []).append(q)
        pos = {(s, d): v for d, g in per.items() if d >= wed[0] for s, v in place(by[wed[bisect.bisect_right(wed, d) - 1]], g, w).items()}
        print(f"\nYOUR PAST SETUPS: {len(rows)}, of which {len(rows) - len(real)} really cost less than $2")
        rows = [dict(q, pos=pos[q["s"], q["d"]]) for q in rows if (q["s"], q["d"]) in pos]
        a, b = [(q["d"], q["r"]) for q in rows if q["pos"] > .1], [(q["d"], q["r"]) for q in rows if q["pos"] <= .1]
        print(line("not warned", a) + "\n" + line("warned (worst tenth)", b) + f"\n  gap {mean(a) - mean(b):+.2f}R, z {z(a, b):+.1f}")
    last = max(b[-1][0] for b in data.values())
    now = [q for part in trainer.pool_map(raw, [(s, b, [last]) for s, b in data.items() if b[-1][0] == last]) for q in part]
    market = [q for q in now if q["ok"] and q["px"] >= 2]
    page = json.load(open(os.path.join(os.path.dirname(rules.os_dir), "page", "setups.json")))
    syms = set()
    def walk(v):
        if isinstance(v, dict):
            if isinstance(v.get("s"), str):
                syms.add(v["s"])
            for a in v.values():
                walk(a)
        elif isinstance(v, list):
            for a in v:
                walk(a)
    walk(page)
    mine = [q for q in now if q["s"] in syms]
    pos = place(market, mine, w)
    print(f"\nTODAY, {last}: {len(market)} stocks in the market, {len(mine)} American stocks from your page")
    low = sorted((v, s) for s, v in pos.items())
    print("  warned (worst tenth): " + (", ".join(f"{s}" for v, s in low if v <= .1) or "none"))
    print("  next to it (worst fifth): " + (", ".join(f"{s}" for v, s in low if .1 < v <= .2) or "none"))


if __name__ == "__main__":
    main()
