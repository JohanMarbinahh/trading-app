#!/usr/bin/env python3
"""Trying to break "avoid the model's worst tenth".   python3 scanner/test_edge_break.py OLDCACHE NEWCACHE

The $2 price limit was applied to prices corrected for LATER splits. A 30-cent stock that was merged 20 to 1 afterwards then looks
like a $6 stock, and such stocks are often future losers: that is peeking. Here the price is what it really was that day.
  real2 / real5 / real10   only stocks that really cost at least $2, $5 or $10 that day (the model is taught again each time)
  money50                  really at least $5 and at least $50 million traded on a normal day
  nomerge                  without every stock that was merged at any time afterwards (this peeks on purpose, in the harmless direction)
  middle                   the middle stock of the worst tenth instead of the average, so a few disasters cannot decide it
"""
import json, math, os, pickle, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import massive_prices, math3, test_edge as e, test_edge_model as m, trainer


def later(rows):
    by = {}
    for s, day, old, new in json.load(open(os.path.join(massive_prices.STORE, "splits.json"))):
        if old and new:
            by.setdefault(s, []).append((day, old / new))
    last = trainer.prices()[2][-1]
    for q in rows:
        f, merged = 1.0, False
        for day, k in by.get(q["s"], []):
            if q["d"] < day <= last:
                f *= k
                merged |= k > 1
        q["real"], q["merged"] = q["px"] / f, merged


def price(job):
    s, bars, days = job
    c = {b[0]: b[4] for b in bars}
    return [(s, d, c[d]) for d in days]


def run(name, old, new):
    D = m.days(old)
    v = m.walk(D)
    w = m.teach(D)
    N = [m.judged(d, w) for d in m.days(new)]
    out = []
    for t in (v, N):
        g, z, b, _ = e.judge([-a[3] for a in t])
        out.append(f"{-g:+.2f}% (z {z:+.1f}, blocks {b:+.1f}, behind {sum(a[3] < 0 for a in t)}/{len(t)}), best tenth {sum(a[1] for a in t) / len(t):+.2f}%")
    print(f"{name:<9}{sum(d[1] for d in D) // len(D):>5} stocks   older {out[0]}\n{'':<22}newer {out[1]}", flush=True)
    return D, w


def main():
    old, new = e.older(sys.argv[1])[0], pickle.load(open(sys.argv[2], "rb"))
    data, _, _ = trainer.prices()
    want = {}
    for q in old + new:
        want.setdefault(q["s"], []).append(q["d"])
    px = {(s, d): c for part in trainer.pool_map(price, [(s, data[s], d) for s, d in want.items()]) for s, d, c in part}
    for q in old + new:
        q["px"] = px[q["s"], q["d"]]
    later(old + new)
    print(f"really under $2 that day: {sum(q['real'] < 2 for q in old)} of {len(old)} older and {sum(q['real'] < 2 for q in new)} of {len(new)} newer measurements\n")
    run("as before", old, new)
    for name, keep in (("real2", lambda q: q["real"] >= 2), ("real5", lambda q: q["real"] >= 5), ("real10", lambda q: q["real"] >= 10),
                       ("money50", lambda q: q["real"] >= 5 and q["money"] >= math.log(5e7)), ("nomerge", lambda q: q["real"] >= 2 and not q["merged"])):
        run(name, [q for q in old if keep(q)], [q for q in new if keep(q)])
    good = [q for q in old if q["real"] >= 2]
    D = m.days(good)
    w = m.teach(D)
    for name, part in (("newer", [q for q in new if q["real"] >= 2]),):
        a = []
        for d, n, X, _, _, _, r in m.days(part):
            s = [sum(p * v[j] for p, v in zip(w, X)) for j in range(n)]
            o = sorted(range(n), key=s.__getitem__)[:n // 10]
            a.append((100 * (sorted(r[j] for j in o)[len(o) // 2] - sorted(r)[n // 2]), 100 * sum(r[j] < 0 for j in o) / len(o), 100 * sum(x < 0 for x in r) / n))
        z = e.judge([-x[0] for x in a])
        print(f"\nmiddle, {name}, real price at least $2: the middle stock of the worst tenth {-z[0]:+.2f}% against the middle stock of all (z {z[1]:+.1f}). "
              f"Fell in ten days: {sum(x[1] for x in a) / len(a):.0f}% of the worst tenth, {sum(x[2] for x in a) / len(a):.0f}% of all")
    print("heaviest votes, real price at least $2: " + ", ".join(f"{k} {v:+.3f}" for v, k in sorted(zip(w, m.KEYS), key=lambda t: -abs(t[0]))[:12]))
    pickle.dump({(q["s"], q["d"]): q["real"] for q in old + new}, open(sys.argv[1] + ".real", "wb"))


if __name__ == "__main__":
    main()
