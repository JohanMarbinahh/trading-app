#!/usr/bin/env python3
"""Where does "quiet beats loud" hold? Older months only, a description and not a new test.   python3 scanner/test_edge_depth.py CACHE

The joined score of test_edge_newer.py (calm price + dried-up volume - biggest up day - loud rises) with the same cleaning.
  horizon   the coming 5, 10 and 20 trading days, bought at the next open
  size      the half of the stocks with most money traded, and the other half (ranked again inside each half)
  market    Wednesdays when the average stock then rose, and when it fell
  setups    your own past setups: what is left if the loudest fifth or third of the day's market is avoided
"""
import bisect, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules, test_edge as e, trainer
dot = e.dot
H = (5, 10, 20)


def ahead(job):
    s, bars, days = job
    at, out = {b[0]: k for k, b in enumerate(bars)}, []
    for d in days:
        i = at[d]
        out.append((s, d, [math.exp(math.log(bars[min(i + h, len(bars) - 1)][4] / bars[i + 1][1])) - 1 if i + h < len(bars) or h == 10 else None for h in H]))
    return out


def score(g):
    Q = []
    def clean(v):
        for u in Q:
            p = dot(u, v)
            v = [a - p * b for a, b in zip(v, u)]
        s = math.sqrt(dot(v, v)) or 1
        return [a / s for a in v]
    for k in e.KNOWN:
        Q.append(clean(e.normal([q[k] for q in g])))
    N = [e.normal([q[k] for q in g]) for k in ("base", "dryup", "tail", "quietfall")]
    return clean(e.normal([a + b - c - d for a, b, c, d in zip(*N)]))


def one_day(g):
    def ask(g, h):
        g = [q for q in g if q["fwd"][h] is not None]
        if len(g) < 100:
            return None
        v, r = score(g), [max(-.3, min(.3, q["fwd"][h])) for q in g]
        o, f, m = sorted(range(len(g)), key=v.__getitem__), len(g) // 5, sum(r) / len(r)
        return dot(v, e.normal([q["fwd"][h] for q in g])), 100 * (sum(r[j] for j in o[-f:]) - sum(r[j] for j in o[:f])) / f, 100 * (sum(r[j] for j in o[-f:]) / f - m), 100 * (sum(r[j] for j in o[:f]) / f - m), m
    big = sorted(g, key=lambda q: -q["money"])
    v = score(g)
    rank = e.two_ranks(v)
    return g[0]["d"], [ask(g, h) for h in range(3)], [ask(big[:len(g) // 2], 1), ask(big[len(g) // 2:], 1)], [(q["s"], q["d"], a / len(g)) for q, a in zip(g, rank)]


def main():
    rows, cut = e.older(sys.argv[1])
    data, _, _ = trainer.prices()
    want, by = {}, {}
    for q in rows:
        want.setdefault(q["s"], []).append(q["d"])
    got = {(s, d): v for part in trainer.pool_map(ahead, [(s, [b for b in data[s] if b[0] < cut], d) for s, d in want.items()]) for s, d, v in part}
    for q in rows:
        q["fwd"] = got[q["s"], q["d"]]
        by.setdefault(q["d"], []).append(q)
    D = sorted(trainer.pool_map(one_day, [g for g in by.values() if len(g) >= 200]), key=lambda t: t[0])
    def show(name, v):
        v = [a for a in v if a]
        c = [e.judge([a[k] for a in v])[:2] for k in range(4)]
        print(f"  {name:<26}{len(v):>3} weeks   link {c[0][0]:+.3f} (z {c[0][1]:+.1f})   quiet minus loud {c[1][0]:+.2f}% (z {c[1][1]:+.1f})   quiet {c[2][0]:+.2f}%   loud {c[3][0]:+.2f}%")
    print("HORIZON")
    for k, h in enumerate(H):
        show(f"{h} days", [d[1][k] for d in D])
    print("SIZE, 10 days")
    show("most money traded", [d[2][0] for d in D])
    show("least money traded", [d[2][1] for d in D])
    print("MARKET, 10 days")
    show("the average stock rose", [d[1][1] for d in D if d[1][1][4] > 0])
    show("the average stock fell", [d[1][1] for d in D if d[1][1][4] <= 0])


if __name__ == "__main__":
    main()
