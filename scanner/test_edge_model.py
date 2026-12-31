#!/usr/bin/env python3
"""Are the measures stronger together?   python3 scanner/test_edge_model.py OLDCACHE NEWCACHE

One idea, number 61, written down before the run. All 26 measures and the five known things vote together, with weights from
ridge regression on the coming ten days (ranks turned into bell-curve scores, day by day).
  learning  only from Wednesdays whose ten days were over before the Wednesday being judged. The first 16 weeks only teach.
            The brake on the weights is fixed: 5% of the number of measurements
  passes    on the older weeks it had not seen: z at least bar(61) and the same in blocks of three weeks, and the best tenth
            ahead of the average stock by more than the cost of a trade (0.5% there and back)
  newer     only if it passes: taught by all older weeks, never by the newer ones, looked at once and logged
"""
import datetime, math, os, pickle, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math3, test_edge as e, trainer
from test_upswings import bar
KEYS = e.MEASURES + e.KNOWN
TRIED, FIRST, COST = 61, 16, .5
LOG = os.path.join(e.rules.os_dir, "results", "edge_log.txt")


def day(g):
    n = len(g)
    b, u = e.normal([q["base"] for q in g]), e.normal([q["dryup"] for q in g])
    for q, p, r in zip(g, b, u):
        q["vcp"] = p + r
    X = [[a * math.sqrt(n) for a in e.normal([q.get(k) for q in g])] for k in KEYS]
    y = [a * math.sqrt(n) for a in e.normal([q["y"] for q in g])]
    A = [[e.dot(a, b) for b in X] for a in X]
    return g[0]["d"], n, X, A, [e.dot(a, y) for a in X], y, [max(-.3, min(.3, math.exp(q["y"]) - 1)) for q in g]


def solve(A, b):
    n = len(b)
    M = [r[:] + [v] for r, v in zip(A, b)]
    for i in range(n):
        p = max(range(i, n), key=lambda q: abs(M[q][i]))
        M[i], M[p] = M[p], M[i]
        for q in range(n):
            if q != i:
                t = M[q][i] / M[i][i]
                M[q] = [a - t * c for a, c in zip(M[q], M[i])]
    return [M[i][n] / M[i][i] for i in range(n)]


def teach(D):
    k, N = len(KEYS), sum(d[1] for d in D)
    A = [[sum(d[3][i][j] for d in D) + (.05 * N if i == j else 0) for j in range(k)] for i in range(k)]
    return solve(A, [sum(d[4][i] for d in D) for i in range(k)])


def judged(D, w):
    _, n, X, _, _, y, r = D
    s = [sum(a * v[j] for a, v in zip(w, X)) for j in range(n)]
    o, m = sorted(range(n), key=s.__getitem__), sum(r) / n
    top = lambda f: 100 * (sum(r[j] for j in o[-f:]) / f - m)
    return e.dot(e.normal(s), y) / math.sqrt(n), top(n // 10), top(20), 100 * (sum(r[j] for j in o[:n // 10]) / (n // 10) - m), m


def show(name, v, need):
    needb = math3.student(1 - .05 / (1 if need < 2 else TRIED), (len(v) + 2) // 3 - 1)
    m, z, b, _ = e.judge([a[0] for a in v])
    c = [e.judge([a[k] for a in v])[:2] for k in (1, 2, 3)]
    ok = z >= need and b >= needb and c[0][0] > COST
    print(f"{name}: {len(v)} weeks. Link {m:+.3f}, z {z:+.1f} (needed {need:.2f}), blocks {b:+.1f} (needed {needb:.2f})\n"
          f"  best tenth against the average stock {c[0][0]:+.2f}% in ten days (z {c[0][1]:+.1f}), best 20 stocks {c[1][0]:+.2f}% (z {c[1][1]:+.1f}), worst tenth {c[2][0]:+.2f}% (z {c[2][1]:+.1f}). {'PASSED' if ok else 'NOT PASSED'}")
    return ok, m, z, b, c[0][0]


def days(rows):
    by = {}
    for q in rows:
        by.setdefault(q["d"], []).append(q)
    return sorted(trainer.pool_map(day, [g for g in by.values() if len(g) >= 200]), key=lambda t: t[0])


def walk(D):
    over = lambda a, b: (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days > 16      # ten trading days and a margin
    return [judged(D[k], teach([d for d in D[:k] if over(d[0], D[k][0])])) for k in range(FIRST, len(D))]


def main():
    rows, cut = e.older(sys.argv[1])
    D = days(rows)
    ok, *_ = show("OLDER MONTHS, weeks it had not seen", walk(D), bar(TRIED))
    w = teach(D)
    print("  heaviest votes: " + ", ".join(f"{k} {v:+.3f}" for v, k in sorted(zip(w, KEYS), key=lambda t: -abs(t[0]))[:10]))
    rnd, bad = random.Random(1), 0
    for _ in range(20):                                                     # the coming returns dealt out again within each day
        F = []
        for d, n, X, A, _, y, r in D:
            o = list(range(n))
            rnd.shuffle(o)
            y = [y[j] for j in o]
            F.append((d, n, X, A, [e.dot(a, y) for a in X], y, [r[j] for j in o]))
        v = walk(F)
        bad += e.judge([a[0] for a in v])[1] >= bar(TRIED)
    print(f"  coming returns dealt out at random: {bad} false passes in 20 rounds")
    if ok:
        N = days(pickle.load(open(sys.argv[2], "rb")))
        assert N[0][0] >= cut
        ok, m, z, b, g = show("\nNEWER MONTHS", [judged(d, w) for d in N], bar(1))
        with open(LOG, "a") as f:
            f.write(f"{datetime.date.today()} model of all measures: {N[0][0]} to {N[-1][0]}, link {m:+.3f} z {z:+.2f} blocks {b:+.2f} best tenth {g:+.2f}% {'passed' if ok else 'not passed'}\n")


if __name__ == "__main__":
    main()
