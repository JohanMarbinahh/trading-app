#!/usr/bin/env python3
"""Does a strong RS line make the patterns better?   python3 scanner/test_rs.py
Only the older months are used. Fixed before the first run, for the pullback and for tight and dry:
  high   the RS line made a new high within the last five days, up to and including the trigger day
  lead   the same, on a day when the price itself was not at a new high
  passes when the trades with it earn more than the trades without it (z at least 2.2, four versions) AND make money"""
import functools, multiprocessing as mp, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import massive_prices as m, rules, trainer
from rules import Chart, pattern_a, pattern_b
from test_upswings import bar, chance, line, mean, signals, spread, z

RULES = dict(high=Chart.rs_high, lead=Chart.rs_lead)


def study(job, cut):
    sym, bars = job
    x = Chart(bars)
    a, b, out = pattern_a(x)[0], pattern_b(x), {}
    days = [i for i in range(71, x.N - 1) if x.D[i] < cut]
    for v, f in RULES.items():
        hit = {i for i in range(60, x.N) if f(x, i)}
        good = {i for i in days if any(j in hit for j in range(i - 4, i + 1))}
        for side, some in (("with", [i for i in days if i in good]), ("without", [i for i in days if i not in good])):
            out[v, side] = (signals(x, a, "TRIGGER", some), signals(x, b, "BREAKOUT", some), chance(x, sym, some))
    return out


def main():
    keep = {**m.names("delisted.json"), **m.names()}
    raw = m.load()
    rules.save_index(raw["SPY"])
    cut = trainer.split(m.stored_days())
    data = [(s, b) for s, b in raw.items() if len(b) > 76 and s in keep]
    with mp.Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
        R = list(pool.imap_unordered(functools.partial(study, cut=cut), data, 16))
    need = bar(4)
    print(f"Older months up to {cut}. Four versions, so z {need:.1f} is needed.")
    get = lambda key, k: [t for r in R for t in r[key][k]]
    for v, text in (("high", "RS LINE AT A NEW HIGH"), ("lead", "RS LINE AT A NEW HIGH BEFORE THE PRICE")):
        print("\n" + text)
        for k, name in enumerate(("Pullback", "Tight and dry", "Random days")):
            w, o = get((v, "with"), k), get((v, "without"), k)
            print(line(f"{name}, with", w))
            print(line(f"{name}, without", o))
            g = z(w, o)
            print(f"      with against without: z {g:+.1f}, against zero {spread(w)[0] / spread(w)[1]:+.1f}"
                  + (f", against random days with it {z(w, get((v, 'with'), 2)):+.1f}. {'PASSED' if g >= need and mean(w) > 0 else 'NOT PASSED'}" if k < 2 else ""))


if __name__ == "__main__":
    main()
