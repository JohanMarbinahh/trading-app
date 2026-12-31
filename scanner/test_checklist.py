#!/usr/bin/env python3
"""Does Minervini's trend checklist make the patterns better?   python3 scanner/test_checklist.py
Only the older months are used. Two versions, fixed before the first run:
  full   all eight points, which needs a year of prices, so only the last of the older months can be tested
  short  the same idea with 150 days of history: above a rising 150-day, 50-day above it, near the high, far from the
         low, and stronger than 70% of all stocks over six months"""
import functools, multiprocessing as mp, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import massive_prices as m, trainer
from rules import Chart, checklist, pattern_a, pattern_b, strength
from test_upswings import bar, chance, line, mean, ok, signals, spread, z

START = dict(full=252, short=172)
half = lambda x, i: x.C[i] / x.C[i - 126] if i >= 126 else None


def scores(job):
    bars, cut = job
    x = Chart(bars)
    return [(x.D[i], half(x, i), strength(x, i)) for i in range(126, x.N) if x.D[i] < cut and ok(x, i)]


def short(x, i, need):
    if i < 172:
        return False
    c, a, b = x.C[i], x.m50[i], x.m150[i]
    return (c > a > b and b > x.m150[i - 22] and c >= 1.3 * min(x.L[i - 171:i + 1])
            and c >= 0.75 * max(x.H[i - 171:i + 1]) and half(x, i) >= need)


def study(job, need, first):
    sym, bars, cut = job
    x = Chart(bars)
    a, b, out = pattern_a(x)[0], pattern_b(x), {}
    for v in START:
        days = [i for i in range(71, x.N - 1) if first[v] <= x.D[i] < cut]
        if v == "full":
            good = {i for i in days if x.D[i] in need[v] and all(checklist(x, i, need[v][x.D[i]]) or [False])}
        else:
            good = {i for i in days if x.D[i] in need[v] and short(x, i, need[v][x.D[i]])}
        for side, some in (("all", days), ("pass", [i for i in days if i in good]), ("fail", [i for i in days if i not in good])):
            out[v, side] = (signals(x, a, "TRIGGER", some), signals(x, b, "BREAKOUT", some), chance(x, sym, some))
        out[v, "days"] = (sum(ok(x, i) for i in good), sum(ok(x, i) for i in days))
    return out


def main():
    keep = {**m.names("delisted.json"), **m.names()}
    data = {s: b for s, b in m.load().items() if len(b) > 76 and (not keep or s in keep)}
    days = m.stored_days()
    cut = trainer.split(days)
    first = {v: days[n] for v, n in START.items()}
    with mp.Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
        by = {v: {} for v in START}
        for r in pool.imap_unordered(scores, ((b, cut) for b in data.values()), 16):
            for d, h, s in r:
                by["short"].setdefault(d, []).append(h)
                if s is not None:
                    by["full"].setdefault(d, []).append(s)
        need = {v: {d: sorted(q)[int(len(q) * .7)] for d, q in by[v].items() if len(q) >= 200} for v in by}
        R = list(pool.imap_unordered(functools.partial(study, need=need, first=first), ((s, b, cut) for s, b in data.items()), 16))
    print(f"4 versions, so the best needs z {bar(4):.1f} to stand out from luck.")
    get = lambda key, k: [t for r in R for t in r[key][k]]
    for v in START:
        n, a = (sum(r[v, "days"][k] for r in R) for k in (0, 1))
        print(f"\n{v.upper()} CHECKLIST, signals from {first[v]} to {[d for d in days if d < cut][-1]}. {100 * n / a:.0f}% of all stock days pass.")
        for k, name in enumerate(("Pullback", "Tight and dry", "Random days")):
            t = {q: get((v, q), k) for q in ("all", "pass", "fail")}
            for q, w in (("all", "all"), ("pass", "passes"), ("fail", "does not pass")):
                print(line(f"{name}, {w}", t[q]))
            if len(t["pass"]) > 1 and len(t["fail"]) > 1:
                own = spread(t["pass"])[0] / spread(t["pass"])[1]
                print(f"      passes: z {own:+.1f} against zero, {z(t['pass'], t['fail']):+.1f} against the rest"
                      + (f", {z(t['pass'], get((v, 'pass'), 2)):+.1f} against random days that pass" if k < 2 else ""))


if __name__ == "__main__":
    main()
