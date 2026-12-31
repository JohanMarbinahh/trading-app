#!/usr/bin/env python3
"""Do the patterns work better when the whole market is strong?   python3 scanner/test_market.py
Only the older months are used. The definitions below were fixed before the first run, and there are only four of them.
What looks good here has to prove itself on new days, because the newer months were already used once."""
import functools, multiprocessing as mp, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import massive_prices as m, trainer
from rules import A, B, Chart, pattern_a, pattern_b, sma
from test_upswings import bar, chance, line, mean, ok, signals, z, spread

FILTERS = ("S&P 500 above its 50-day", "Nasdaq 100 above its 50-day", "Nasdaq 100: 10-day above 20-day, both rising",
           "most stocks above their 50-day")


def above(job):
    """For each older day: does this stock count, and is it above its 50-day average?"""
    bars, cut = job
    x = Chart(bars)
    return [(x.D[i], x.C[i] > x.m50[i]) for i in range(50, x.N) if x.D[i] < cut and ok(x, i)]


def strong_days(raw, data, cut, pool):
    """{filter: days on which the market was strong at the close}, known on the day itself."""
    out = {}
    for name, sym in ((FILTERS[0], "SPY"), (FILTERS[1], "QQQ")):
        if sym in raw:
            x = Chart(raw[sym])
            out[name] = {x.D[i] for i in range(50, x.N) if x.D[i] < cut and x.C[i] > x.m50[i]}
    if "QQQ" in raw:
        x = Chart(raw["QQQ"])
        s, l = sma(x.C, 10), sma(x.C, 20)
        out[FILTERS[2]] = {x.D[i] for i in range(50, x.N) if x.D[i] < cut and s[i] > l[i] and s[i] > s[i - 1] and l[i] > l[i - 1]}
    n = {}
    for r in pool.imap_unordered(above, ((b, cut) for b in data.values()), 16):
        for d, up in r:
            k = n.setdefault(d, [0, 0])
            k[0] += 1; k[1] += up
    out[FILTERS[3]] = {d for d, (a, u) in n.items() if u > a / 2}
    return out


def study(job, strong):
    sym, bars, cut = job
    x = Chart(bars)
    days = [i for i in range(71, x.N - 1) if x.D[i] < cut]
    if not days:
        return None
    a, b, out = pattern_a(x)[0], pattern_b(x), {}
    for name, good in [("every day", None)] + list(strong.items()):
        for side in ("strong", "weak") if good is not None else ("all",):
            some = [i for i in days if side == "all" or (x.D[i] in good) == (side == "strong")]
            out[name, side] = (signals(x, a, "TRIGGER", some), signals(x, b, "BREAKOUT", some), chance(x, sym, some))
    return out


def main():
    raw = m.load()
    keep = {**m.names("delisted.json"), **m.names()}
    data = {s: b for s, b in raw.items() if len(b) > 76 and (not keep or s in keep)}
    days = m.stored_days()
    cut = trainer.split(days)
    with mp.Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
        strong = strong_days(raw, data, cut, pool)
        R = [r for r in pool.imap_unordered(functools.partial(study, strong=strong), ((s, b, cut) for s, b in data.items()), 16) if r]
    old = [d for d in days[71:] if d < cut]
    tests = 2 * len(strong)
    print(f"{len(data)} stocks, signals from {old[0]} to {old[-1]}. {tests} versions, so the best needs z {bar(tests):.1f} to stand out from luck.")
    get = lambda key, k: [t for r in R for t in r[key][k]]
    for k, name in enumerate(("Pullback", "Tight and dry")):
        print(f"\n{name.upper()}")
        print(line("every day", get(("every day", "all"), k)) + f"  [random {mean(get(('every day', 'all'), 2)):+.2f}R]")
        for f, good in strong.items():
            s, w, r = get((f, "strong"), k), get((f, "weak"), k), get((f, "strong"), 2)
            print(f"  {f}  ({100 * sum(d in good for d in old) / len(old):.0f}% of the days)")
            print(line("    strong", s) + f"  [random {mean(r):+.2f}R]")
            print(line("    weak", w) + f"  [random {mean(get((f, 'weak'), 2)):+.2f}R]")
            own = spread(s)[0] / spread(s)[1]
            print(f"      strong: z {own:+.1f} against zero, {z(s, r):+.1f} against random strong days, {z(s, w):+.1f} against weak days")


if __name__ == "__main__":
    main()
