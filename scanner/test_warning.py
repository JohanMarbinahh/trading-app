#!/usr/bin/env python3
"""Do your own setups go worse when the simple warning (warning.py) is on?   python3 scanner/test_warning.py OLDCACHE NEWCACHE ROWS

Written down before the run. Warned = among the worst tenth of the market on the latest Wednesday before the setup.
Only setups that really cost at least $2 that day. Same stop, exit and costs as always.
  older     each week is judged with weights learned only from weeks that were over by then
  newer     weights from the older months only, one look, logged. This is about the tenth question put to the newer months,
            so it passes at z bar(10), and the same in blocks of three weeks
"""
import bisect, datetime, os, pickle, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math3, rules, test_edge as e, test_edge_model as m, test_math2 as two, trainer, warning
from test_upswings import bar, line, mean, z
OVER = lambda a, b: (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days > 16


def weeks(rows):
    by = {}
    for q in rows:
        by.setdefault(q["d"], []).append(dict(q))
    by = {d: g for d, g in by.items() if len(g) >= 200}
    return by, sorted(by)


def positions(rows, data, by, wed, weights):
    """Every setup's place in the market, 0 = worst. weights(day) gives the weights allowed for that Wednesday."""
    want, per, out = {}, {}, {}
    for q in rows:
        want.setdefault(q["s"], []).append(q["d"])
    for part in trainer.pool_map(warning.raw, [(s, data[s], d) for s, d in want.items()]):
        for q in part:
            per.setdefault(q["d"], []).append(q)
    for d, g in per.items():
        if d >= wed[0]:
            w = wed[bisect.bisect_right(wed, d) - 1]
            if weights(w):
                for s, v in warning.place(by[w], g, weights(w)).items():
                    out[s, d] = v
    return [dict(q, pos=out[q["s"], q["d"]]) for q in rows if (q["s"], q["d"]) in out]


def show(name, rows, tests):
    f = lambda t: ([(q["d"], q["r"]) for q in t if q["pos"] > .1], [(q["d"], q["r"]) for q in t if q["pos"] <= .1])
    a, b = f(rows)
    g, (t, n) = z(a, b), math3.blocks(a, b, rules.CAP)
    need, needb = bar(tests), math3.student(1 - .05 / tests, n - 1)
    ok = g >= need and t >= needb
    print(f"{name}: {len(rows)} setups\n{line('not warned', a)}\n{line('warned', b)}")
    print(f"  gap {mean(a) - mean(b):+.2f}R, z {g:+.1f} (needed {need:.2f}), blocks {t:+.1f} (needed {needb:.2f}). {'PASSED' if ok else 'NOT PASSED'}")
    for k in ("pullback", "tight", "near"):
        p, q = f([r for r in rows if r["kind"] == k])
        if len(q) > 20:
            print(f"    {k:<9} not warned {mean(p):+.2f}R ({len(p)}), warned {mean(q):+.2f}R ({len(q)})")
    return ok, mean(a), mean(b), g, t


def main():
    m.KEYS = e.KNOWN
    old, cut = pickle.load(open(sys.argv[1], "rb"))
    new = pickle.load(open(sys.argv[2], "rb"))
    data, _, days = trainer.prices()
    by, wed = weeks(old)
    D = sorted((m.day([dict(q, base=0, dryup=0) for q in g]) for g in by.values()), key=lambda t: t[0])
    then = {d: (lambda past: m.teach(past) if len(past) >= 12 else None)([q for q in D if OVER(q[0], d)]) for d in wed}
    rows = e.really([q for q in pickle.load(open(sys.argv[3], "rb"))[0] if q["kind"] != "random"], data)
    show("OLDER MONTHS, weights from earlier weeks only", positions(rows, {s: [b for b in v if b[0] < cut] for s, v in data.items()}, by, wed, then.get), 62)
    traded = [d for d in days if d in {b[0] for b in max(data.values(), key=len)}]
    last, final = traded[-trainer.AHEAD - 1], m.teach(D)
    got = trainer.pool_map(two.stock, [(s, b, cut, last) for s, b in data.items() if len(b) > 75])
    rows = e.really([q for _, r, _ in got for q in r if q["kind"] != "random"], data)
    by, wed = weeks(new)
    ok, a, b, g, t = show(f"\nNEWER MONTHS, {cut} to {last}", positions(rows, data, by, wed, lambda d: final), 10)
    with open(m.LOG, "a") as f:
        f.write(f"{datetime.date.today()} five simple measures as a warning on the setups: {cut} to {last}, not warned {a:+.2f}R, warned {b:+.2f}R, z {g:+.2f} blocks {t:+.2f} {'passed' if ok else 'not passed'}\n")
    # how much of the warning is just cheap stocks? older and newer weeks, by the real price of the day
    print("\nTHE WARNING ON ALL STOCKS, worst tenth against the average stock in ten days, by real price")
    for least in (2, 5, 10, 20):
        O, _ = weeks([q for q in old if q["real"] >= least])
        N, _ = weeks([q for q in new if q["real"] >= least])
        O, N = [sorted((m.day([dict(q, base=0, dryup=0) for q in g]) for g in v.values()), key=lambda t: t[0]) for v in (O, N)]
        w, out = m.teach(O), []
        for v in (m.walk(O), [m.judged(d, w) for d in N]):
            c = e.judge([-q[3] for q in v])
            out.append(f"{-c[0]:+.2f}% (z {c[1]:+.1f}, blocks {c[2]:+.1f}, behind {sum(q[3] < 0 for q in v)}/{len(v)})")
        print(f"  at least ${least:<3} older {out[0]}   newer {out[1]}")


if __name__ == "__main__":
    main()
