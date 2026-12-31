#!/usr/bin/env python3
"""Does it help to skip the loud ones among your own setups?   python3 scanner/test_edge_setups.py CACHE ROWS

One idea, number 60, written down before the run. Older months only. Every past setup gets its place, 0 to 1, among all stocks
of the latest Wednesday before it, on the joined score "calm" (test_edge_newer.py), with the same cleaning.
  question  do setups from the quiet two thirds of the market earn more than those from the loud third?
  passes    z at least bar(60), the same in blocks of three weeks, and the kept setups earn more than nothing
"""
import bisect, math, os, pickle, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math3, rules, test_edge as e, trainer
from rules import Chart
from test_edge_depth import score
from test_math import shuffled
from test_upswings import bar, line, mean, z
TRIED = e.TRIED + 1


def raw(job):
    s, bars, days = job
    x = Chart(bars)
    at = {d: k for k, d in enumerate(x.D)}
    return [dict(s=s, d=d, base=math3.base(x, at[d]), dryup=math3.dryup(x, at[d]), quietfall=math3.quietfall(x, at[d]), **e.extra(x, at[d])) for d in days]


def place(job):
    market, setups = job
    names = {q["s"] for q in setups}
    g = [q for q in market if q["s"] not in names] + setups
    r = e.two_ranks(score(g))
    return [(q["s"], q["d"], a / (len(g) - 1)) for q, a in zip(g[-len(setups):], r[-len(setups):])]


def main():
    market, cut = e.older(sys.argv[1])
    rows = [q for q in pickle.load(open(sys.argv[2], "rb"))[0] if q["kind"] != "random"]
    data, _, _ = trainer.prices()
    rows = e.really(rows, data)
    want, by, per = {}, {}, {}
    for q in rows:
        want.setdefault(q["s"], []).append(q["d"])
    for q in market:
        by.setdefault(q["d"], []).append(q)
    wed = sorted(d for d, g in by.items() if len(g) >= 200)
    for part in trainer.pool_map(raw, [(s, [b for b in data[s] if b[0] < cut], d) for s, d in want.items()]):
        for q in part:
            per.setdefault(q["d"], []).append(q)
    jobs = [(by[wed[bisect.bisect_right(wed, d) - 1]], g) for d, g in per.items() if d >= wed[0]]
    calm = {(s, d): v for part in trainer.pool_map(place, jobs) for s, d, v in part}
    rows = [dict(q, calm=calm[q["s"], q["d"]]) for q in rows if (q["s"], q["d"]) in calm]
    cutoff = lambda t: ([(q["d"], q["r"]) for q in t if q["calm"] > 1 / 3], [(q["d"], q["r"]) for q in t if q["calm"] <= 1 / 3])
    a, b = cutoff(rows)
    g, (t, n) = z(a, b), math3.blocks(a, b, rules.CAP)
    need, needb = bar(TRIED), math3.student(1 - .05 / TRIED, n - 1)
    print(f"{len(rows)} past setups placed in the market\n{line('quiet two thirds', a)}\n{line('loud third', b)}")
    print(f"  gap {mean(a) - mean(b):+.2f}R, z {g:+.1f} (needed {need:.2f}), blocks {t:+.1f} (needed {needb:.2f}). {'PASSED' if g >= need and t >= needb and mean(a) > 0 else 'NOT PASSED'}")
    for k in ("pullback", "tight", "near"):
        p, q = cutoff([r for r in rows if r["kind"] == k])
        if len(p) > 20 and len(q) > 20:
            print(f"    {k:<9} {len(p)} quiet {mean(p):+.2f}R, {len(q)} loud {mean(q):+.2f}R, z {z(p, q):+.1f}")
    print("  by fifths of the market, from loud to quiet: " + ", ".join(f"{mean(v):+.2f}R ({len(v)})" for k in range(5) for v in [[(q["d"], q["r"]) for q in rows if k / 5 <= q["calm"] < (k + 1) / 5 + (k == 4)]]))
    bad = sum(z(*cutoff(shuffled(rows, s))) >= need for s in range(200))
    print(f"  results dealt out at random: {bad} false passes in 200 rounds")


if __name__ == "__main__":
    main()
