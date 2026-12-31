#!/usr/bin/env python3
"""Third round of ideas from maths that AI solved, after reading the papers themselves.   python3 scanner/test_math3.py

Same rules as rounds one and two: one version each, written down before the first run, only what was known at the close of
the decision day, older months only. All ideas ever tried are counted in the pass mark.

WHICH SETUPS TO TAKE (best third against the rest)
  heat    fair shuffles with fixed totals (Kannan-Tetali-Vempala, arXiv 2606.22636): do the 20 stocks that move most like this
          one have more volume spikes in the last 10 days than chance gives, when every stock and every day keeps its number
          of spikes? More = better. Round one counted the spikes only; here busy days and jumpy stocks are taken out
  base    cutting a picture into calm pieces in the cheapest way (Mumford-Shah): cut 120 days of prices into flat pieces and
          ask how much quieter the last piece is than a random walk of the same length. Quieter = better
  merge   two rankings joined in the neutral way (Kahn-Saks): a small give-back and dry volume, each ranked against the last
          year's setups of the same kind. Higher = better
  lows    new highs in a random zigzag (arXiv 2607.12873): the last three swing lows are rising. Yes = better
          (chance alone says yes in 25% of random charts)

Written down after the four above were run, on the user's wish to stay with volume, pullback, dry-up and VCP:
  dryup      the same cutting, on volume: how far the present quiet stretch lies below the time before it. Drier = better
  quietfall  the fair shuffle on one chart: do rises come on heavy and falls on light volume, more than when the same moves
             and volumes are dealt out again? More = better
  vcp        base and dryup joined in the neutral way: price and volume both calmer than chance. Higher = better

  passes  three things at once: z at least bar(TRIED) counted in weeks as before, the same gap counted in blocks of three
          weeks above Student's limit for TRIED ideas, and a picked group that earns more than nothing. The block rule is
          new: calm and wild markets last longer than a week, and the one idea that passed in round two failed on new months
"""
import bisect, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math3, rules, trainer
import test_math as one, test_math2 as two
from rules import Chart
from test_upswings import bar, line, mean, z

PICK = ["heat", "base", "merge", "lows", "dryup", "quietfall", "vcp"]
TRIED = two.TRIED + len(PICK) + 1        # the one extra is the user's own taste, looked at in test_math3_checks.py
score = two.score


def split(rows, idea, limit=None):
    if idea != "lows":
        return one.split(rows, idea, limit)
    v = [q for q in rows if q.get("lows") is not None]
    return [(q["d"], q["r"]) for q in v if q["lows"]], [(q["d"], q["r"]) for q in v if not q["lows"]], 1


def stock(job):
    got = one.stock(job)
    if not got:
        return None
    sym, rows, spikes = got
    x = Chart(job[1])
    at = {d: k for k, d in enumerate(x.D)}
    for q in rows:
        i = at[q["d"]]
        q.update(base=math3.base(x, i), lows=math3.lows(x, i), give=math3.giveback(x, i), dry=math3.dryness(x, i), dryup=math3.dryup(x, i), quietfall=math3.quietfall(x, i))
    return sym, rows, spikes


def build(lo, hi, data, days):
    rows = one.build(lo, hi, data, days, stock, one.market, lambda rows: rows)
    spikes = dict(trainer.pool_map(spiky, list(data.items())))
    traded = {b[0] for b in max(data.values(), key=len)}
    heat = math3.Heat(spikes, [d for d in days if d in traded])
    for q in rows:
        q["heat"] = heat(q.get("kin"), q["d"])
    math3.merge(rows)
    math3.merge(rows, "base", "dryup", "vcp", -1)
    return rows


def spiky(job):
    x = Chart(job[1])
    return job[0], [x.D[i] for i in range(51, x.N) if rules.snort(x, i)]


def older():
    data, _, days = trainer.prices()
    cut = trainer.split(days)
    traded = {b[0] for b in max(data.values(), key=len)}
    days = [d for d in days if d in traded]
    hi = days[bisect.bisect_left(days, cut) - trainer.AHEAD - 1]
    old = {s: [b for b in q if b[0] < cut] for s, q in data.items()}        # the newer months are not even loaded into the test
    rows = build(days[90], hi, {s: b for s, b in old.items() if len(b) > 75}, [d for d in days if d < cut])
    assert max(q["end"] for q in rows) < cut
    import test_edge                                                        # here, because test_edge imports this file
    return test_edge.really(rows, data), cut                                # without stocks that really cost under $2 that day


def main():
    rows, cut = older()
    real, rand, need = [q for q in rows if q["kind"] != "random"], [q for q in rows if q["kind"] == "random"], bar(TRIED)
    print(f"{len(real)} past setups, {real[0]['d']} to {real[-1]['d']}. All results are known before {cut}. {TRIED} ideas in all, so z {need:.2f} is needed.")
    passed = []
    for idea in PICK:
        a, b, limit = split(real, idea)
        g, (t, n) = z(a, b), math3.blocks(a, b, rules.CAP)
        ok = g >= need and t >= math3.student(1 - .05 / TRIED, n - 1) and mean(a) > 0
        ra, rb, _ = split(rand, idea)
        print(f"\n{idea.upper()}\n{line('best third' if idea != 'lows' else 'yes', a)}\n{line('the rest', b)}")
        print(f"      gap {mean(a) - mean(b):+.2f}R, z {g:+.1f}. Best third against zero: z {score(a):+.1f}. {'PASSED' if ok else 'NOT PASSED'}"
              + f"\n      in {n} blocks of three weeks: {t:+.1f}, needed {math3.student(1 - .05 / TRIED, n - 1):.2f}. Left after luck: {math3.sure(mean(a) - mean(b), g, need):+.2f}R"
              + "\n      by kind: " + ", ".join(f"{k} {mean(p) - mean(q):+.2f}R (z {z(p, q):+.1f})" for k in ("pullback", "tight", "near")
                                           for p, q in [split([r for r in real if r["kind"] == k], idea, limit)[:2]] if len(p) > 20 and len(q) > 20)
              + f"   random days: {mean(ra):+.2f}R against {mean(rb):+.2f}R, z {z(ra, rb):+.1f}")
        if ok:
            passed.append(idea)
    print("\nCHECK OF THE TEST")
    hits = {i: 0 for i in PICK}
    for seed in range(200):
        s = one.shuffled(real, seed)
        for i in hits:
            hits[i] += z(*split(s, i)[:2]) >= need
    print("  results dealt out at random, false passes in 200 rounds: " + ", ".join(f"{i} {n}" for i, n in hits.items()))
    print("\nPASSED: " + ", ".join(passed) + ". The newer months have not been looked at yet." if passed else "\nNothing passed, so the newer months were not looked at.")


if __name__ == "__main__":
    main()
