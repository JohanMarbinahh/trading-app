#!/usr/bin/env python3
"""The one look at the newer months for what passed in test_edge.py.   python3 scanner/test_edge_newer.py OLDCACHE NEWCACHE

Written down before the look. Four measures passed on the older months, each with its direction:
  tail       biggest up day of the last 20 days: smaller = better
  base       price calmer than a random walk of the same length: calmer = better
  quietfall  rises on heavy and falls on light volume: LESS of it = better (the opposite of what I expected)
  vcp        base and dried-up volume together: more = better
and one score that joins them with equal weight, for use on the page:
  calm       base + dryup - tail - quietfall, each as a bell-curve score among the stocks of that day

  passes     the same cleaning as before (five known things out), same direction, z at least the one-sided limit for five
             questions, the same in blocks of three weeks, and the good fifth ahead of the bad fifth in percent
Every look is written to results/edge_log.txt.
"""
import datetime, math, os, pickle, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math3, rules, test_edge as e, trainer
from test_upswings import bar
dot = e.dot
ASK = dict(tail=-1, base=1, quietfall=-1, vcp=1, calm=1)
LOG = os.path.join(rules.os_dir, "results", "edge_log.txt")


def one_day(g):
    Q, n = [], len(g)
    def clean(v):
        for u in Q:
            p = dot(u, v)
            v = [a - p * b for a, b in zip(v, u)]
        s = math.sqrt(dot(v, v)) or 1
        return [a / s for a in v]
    for k in e.KNOWN:
        Q.append(clean(e.normal([q[k] for q in g])))
    N = {k: e.normal([q[k] for q in g]) for k in ("base", "dryup", "tail", "quietfall")}
    N["vcp"] = e.normal([a + b for a, b in zip(N["base"], N["dryup"])])
    N["calm"] = e.normal([a + b - c - d for a, b, c, d in zip(N["base"], N["dryup"], N["tail"], N["quietfall"])])
    y, r, f, out = e.normal([q["y"] for q in g]), [max(-.3, min(.3, math.exp(q["y"]) - 1)) for q in g], n // 5, {}
    for k, sign in ASK.items():
        v = [sign * a for a in clean(N[k])]
        o = sorted(range(n), key=v.__getitem__)
        hi, lo, al = sum(r[j] for j in o[-f:]) / f, sum(r[j] for j in o[:f]) / f, sum(r) / n
        out[k] = (dot(v, y), 100 * (hi - lo), 100 * (hi - al), 100 * (lo - al))
    return g[0]["d"], n, 100 * sum(r) / n, out


def look(rows, name, need, write=None):
    by = {}
    for q in rows:
        by.setdefault(q["d"], []).append(q)
    D = sorted(trainer.pool_map(one_day, [g for g in by.values() if len(g) >= 200]), key=lambda t: t[0])
    n = len(D)
    needb = math3.student(1 - .05 / len(ASK), (n + 2) // 3 - 1)
    print(f"\n{name}: {n} Wednesdays, {D[0][0]} to {D[-1][0]}, about {sum(d[1] for d in D) // n} stocks each time, average coming return {sum(d[2] for d in D) / n:+.2f}%. "
          f"Needed: z {need:.2f}, blocks {needb:.2f}")
    for k in ASK:
        m, z, b, _ = e.judge([d[3][k][0] for d in D])
        s = [e.judge([d[3][k][c] for d in D])[:2] for c in (1, 2, 3)]
        ok = z >= need and b >= needb and s[0][0] > 0
        print(f"  {k:<10} link {m:+.3f} (z {z:+.1f}, blocks {b:+.1f})   good minus bad fifth {s[0][0]:+.2f}% (z {s[0][1]:+.1f})   "
              f"good against all {s[1][0]:+.2f}% (z {s[1][1]:+.1f})   bad {s[2][0]:+.2f}% (z {s[2][1]:+.1f})   {'PASSED' if ok else 'not passed'}")
        if write:
            write.write(f"{datetime.date.today()} {k}: {D[0][0]} to {D[-1][0]}, link {m:+.3f} z {z:+.2f} blocks {b:+.2f} spread {s[0][0]:+.2f}% {'passed' if ok else 'not passed'}\n")
    return D


def main():
    need = bar(len(ASK))
    old, cut = e.older(sys.argv[1])
    look(old, "OLDER MONTHS", need)
    if len(sys.argv) < 3:
        return
    if os.path.exists(sys.argv[2]):
        new = pickle.load(open(sys.argv[2], "rb"))
    else:
        data, _, days = trainer.prices()
        traded = {b[0] for b in max(data.values(), key=len)}
        days = [d for d in days if d in traded]
        new = e.build(cut, days[-e.AHEAD - 1], {s: b for s, b in data.items() if len(b) > 75}, days)
        pickle.dump(new, open(sys.argv[2], "wb"))
    assert min(q["d"] for q in new) >= cut
    with open(LOG, "a") as f:
        look(new, "NEWER MONTHS", need, f)


if __name__ == "__main__":
    main()
