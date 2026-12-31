#!/usr/bin/env python3
"""Trying to break what passed in test_edge.py, on the older months only.   python3 scanner/test_edge_checks.py CACHE

  calm      quiet stocks move less, and when most stocks fall a stock that stands still ranks high. So three measures of recent
            calm are taken out as well: the last 5 days' range against normal, and how much the price moved in 10 and in 60 days
  money     the same question in percent instead of ranks: coming return, cut at +/-30%, best fifth minus worst fifth
  pinned    stocks bought up in a takeover stand still after a jump. Everything whose last five days moved less than 40% of
            normal is thrown out
  halves    the same in the first and the second half of the weeks
  each other  is it four finds or one? Every measure after the other three are taken out
"""
import math, os, pickle, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_edge as e, trainer
from rules import Chart
dot = e.dot
LOOK = ["tail", "base", "quietfall", "vcp", "dryup", "kinlead"]


def more(job):
    s, bars, days = job
    x, out = Chart(bars), []
    at = {d: k for k, d in enumerate(x.D)}
    for d in days:
        i = at[d]
        r = [math.log(x.C[j] / x.C[j - 1]) for j in range(i - 59, i + 1)]
        tr = [(max(x.H[j], x.C[j - 1]) - min(x.L[j], x.C[j - 1])) / x.C[j - 1] * 100 for j in range(i - 49, i + 1)]
        sd = lambda v: math.sqrt(sum(a * a for a in v) / len(v))
        out.append((s, d, sum(tr[-5:]) / 5 / (sum(tr) / 50), math.log(sd(r[-10:]) + 1e-4), math.log(sd(r) + 1e-4)))
    return out


def clean(v, Q):
    for u in Q:
        p = dot(u, v)
        v = [a - p * b for a, b in zip(v, u)]
    s = math.sqrt(dot(v, v)) or 1
    return [a / s for a in v]


def basis(g, keys):
    Q = []
    for k in keys:
        Q.append(clean(e.normal([q[k] for q in g]), Q))
    return Q


def one_day(g):
    n, out = len(g), {}
    b, u = e.normal([q["base"] for q in g]), e.normal([q["dryup"] for q in g])
    for q, p, r in zip(g, b, u):
        q["vcp"] = p + r
    calm = ["calm5", "sd10", "sd60"]
    r = [max(-.3, min(.3, math.exp(q["y"]) - 1)) for q in g]
    def ask(g, r, Q, k):
        v = clean(e.normal([q[k] for q in g]), Q)
        y = e.normal([q["y"] for q in g])
        o = sorted(range(len(g)), key=v.__getitem__)
        f = len(g) // 5
        return dot(v, y), 100 * (sum(r[j] for j in o[-f:]) - sum(r[j] for j in o[:f])) / f, 100 * (sum(r[j] for j in o[-f:]) / f - sum(r) / len(r)), 100 * (sum(r[j] for j in o[:f]) / f - sum(r) / len(r))
    Q0, Q1 = basis(g, e.KNOWN), basis(g, e.KNOWN + calm)
    h = [j for j in range(n) if g[j]["calm5"] >= .4]
    gh, rh = [g[j] for j in h], [r[j] for j in h]
    Qh = basis(gh, e.KNOWN + calm)
    for k in LOOK:
        rest = [m for m in ("tail", "base", "quietfall", "dryup") if m != k and not (k == "vcp" and m in ("base", "dryup"))]
        out[k] = (ask(g, r, Q0, k), ask(g, r, Q1, k), ask(gh, rh, Qh, k), ask(g, r, basis(g, e.KNOWN + calm + rest), k))
    out["n"] = (n, len(h), sum(r) / n, sorted(r)[n // 2])
    return g[0]["d"], out


def main():
    rows, cut = e.older(sys.argv[1])
    data, _, _ = trainer.prices()
    want = {}
    for q in rows:
        want.setdefault(q["s"], []).append(q["d"])
    got = {(s, d): v for part in trainer.pool_map(more, [(s, [b for b in data[s] if b[0] < cut], d) for s, d in want.items()]) for s, d, *v in part}
    by = {}
    for q in rows:
        q["calm5"], q["sd10"], q["sd60"] = got[q["s"], q["d"]]
        by.setdefault(q["d"], []).append(q)
    D = sorted(trainer.pool_map(one_day, [g for g in by.values() if len(g) >= 200]), key=lambda t: t[0])
    n = len(D)
    print(f"{n} Wednesdays. Average coming return {100 * sum(d[1]['n'][2] for d in D) / n:+.2f}%, the middle stock {100 * sum(d[1]['n'][3] for d in D) / n:+.2f}%. "
          f"Standing still after a jump: {sum(d[1]['n'][0] - d[1]['n'][1] for d in D)} of {sum(d[1]['n'][0] for d in D)}\n")
    z = lambda v: "%+.3f (z %+.1f)" % e.judge(v)[:2]
    p = lambda v: "%+.2f%% (z %+.1f)" % e.judge(v)[:2]
    for k in LOOK:
        g = lambda c, f, part=D: [d[1][k][c][f] for d in part]
        print(f"{k.upper()}\n  link, five known things out      {z(g(0, 0))}     high minus low fifth {p(g(0, 1))}\n"
              f"  recent calm taken out too        {z(g(1, 0))}     {p(g(1, 1))}     high fifth against all {p(g(1, 2))}, low fifth {p(g(1, 3))}\n"
              f"  without stocks standing still    {z(g(2, 0))}     {p(g(2, 1))}\n"
              f"  first half / second half         {z(g(1, 0, D[:n // 2]))} / {z(g(1, 0, D[n // 2:]))}     {p(g(1, 1, D[:n // 2]))} / {p(g(1, 1, D[n // 2:]))}\n"
              f"  after the other finds are out    {z(g(3, 0))}     {p(g(3, 1))}")


if __name__ == "__main__":
    main()
