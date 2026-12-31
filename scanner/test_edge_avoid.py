#!/usr/bin/env python3
"""Can the joint model point out stocks to stay away from?   python3 scanner/test_edge_avoid.py OLDCACHE NEWCACHE

Idea number 62. It was thought of AFTER seeing on the older months that the model's worst tenth fell far behind (test_edge_model.py),
so the older months only count as a first hurdle here, and the newer months are the real test. Written down before that look:
  claim     the model's worst tenth does worse over the next ten days than the average stock of the same day
  older     weeks the model had not seen: z at least bar(62), the same in blocks of three weeks
  newer     the model taught by the older months only, one look, logged. z at least bar(9), because this is the ninth question
            put to the newer months, the same in blocks, and at least 0.5% worse in ten days
"""
import datetime, os, pickle, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math3, test_edge as e, test_edge_model as m
from test_upswings import bar


def show(name, v, tests, least):
    lag = [-a[3] for a in v]
    g, z, b, n = e.judge(lag)
    need, needb = bar(tests), math3.student(1 - .05 / tests, n - 1)
    ok = z >= need and b >= needb and g >= least
    print(f"{name}: {len(v)} weeks. Worst tenth {-g:+.2f}% against the average stock in ten days, z {z:+.1f} (needed {need:.2f}), blocks {b:+.1f} (needed {needb:.2f}). "
          f"Behind in {sum(a > 0 for a in lag)} of {len(lag)} weeks. {'PASSED' if ok else 'NOT PASSED'}")
    return ok, g, z, b


def main():
    rows, cut = e.older(sys.argv[1])
    D = m.days(rows)
    v = m.walk(D)
    ok, *_ = show("OLDER MONTHS", v, 62, 0)
    if not ok:
        return
    w = m.teach(D)
    N = m.days(pickle.load(open(sys.argv[2], "rb")))
    assert N[0][0] >= cut
    v = [m.judged(d, w) for d in N]
    ok, g, z, b = show("NEWER MONTHS", v, 9, .5)
    half = len(v) // 2
    print(f"  first half {sum(a[3] for a in v[:half]) / half:+.2f}%, second half {sum(a[3] for a in v[half:]) / (len(v) - half):+.2f}%. "
          f"Best tenth {sum(a[1] for a in v) / len(v):+.2f}%. Average stock {100 * sum(a[4] for a in v) / len(v):+.2f}%")
    with open(m.LOG, "a") as f:
        f.write(f"{datetime.date.today()} avoid the model's worst tenth: {N[0][0]} to {N[-1][0]}, {-g:+.2f}% z {z:+.2f} blocks {b:+.2f} {'passed' if ok else 'not passed'}\n")


if __name__ == "__main__":
    main()
