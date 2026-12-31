#!/usr/bin/env python3
"""Can a score learn which charts go up afterwards?   python3 scanner/test_outcome.py

It sees the same 16 things as your taste score, only up to the decision day, but learns from the result of the trade
instead of from your yes and no. Fixed before the first run:
  two versions    "made money" (above 0R) and "big winner" (at least 2R)
  the test        the older months are cut in six periods. Each is scored by a model trained on the other five, without
                  the 60 days around it, because trades that overlap in time would give the answer away
  passes when     the best third earns more than the rest (z at least 2.0, since two versions are tried) AND makes money
  newer months    only looked at if a version passes, once, and logged"""
import datetime as dt, json, multiprocessing as mp, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules, trainer
from test_upswings import bar, line, mean, spread, z

GOALS = {"made money": 0, "big winner": 2}
FOLDS, GAP, ROUNDS = 6, 60, 120
LOG = os.path.join(rules.os_dir, "results", "outcome_log.txt")
date = dt.date.fromisoformat


def periods(rows):
    """Six stretches of time with about as many trades in each."""
    rows = sorted(rows, key=lambda q: q[0])
    edge = [rows[k * len(rows) // FOLDS][0] for k in range(FOLDS)] + ["9999-12-31"]
    return [(a, b) for a, b in zip(edge, edge[1:])]


def third(train, test, goal):
    """The test trades, marked True when they score like the best third of the training trades."""
    f, model = trainer.fit([q[2] for q in train], [q[3] > goal if not goal else q[3] >= goal for q in train])
    limit = sorted(f(q[2]) for q in train)[len(train) * 2 // 3]
    return [(q[0], q[3], f(q[2]) >= limit) for q in test], model


def run(job):
    rows, goal, past = job
    out = []
    for a, b in periods(rows):
        lo, hi = (date(a) - dt.timedelta(days=GAP)).isoformat(), "0" if b[0] == "9" else (date(b) + dt.timedelta(days=GAP)).isoformat()
        train = [q for q in rows if q[0] < lo or (not past and hi != "0" and q[0] >= hi)]
        if len(train) >= 300:
            out += third(train, [q for q in rows if a <= q[0] < b], goal)[0]
    best, rest = [(d, r) for d, r, t in out if t], [(d, r) for d, r, t in out if not t]
    return best, rest


def verdict(best, rest, need):
    g = z(best, rest)
    return g, g >= need and mean(best) > 0


def shuffled(job):
    """The same trades with the results dealt out again at random within each week: nothing left to learn."""
    rows, goal, seed = job
    rnd, week = random.Random(seed), {}
    for q in rows:
        week.setdefault(date(q[0]).isocalendar()[:2], []).append(q)
    mixed = []
    for v in week.values():
        r = [q[3] for q in v]
        rnd.shuffle(r)
        mixed += [(q[0], q[1], q[2], x) for q, x in zip(v, r)]
    return verdict(*run((mixed, goal, False)), bar(len(GOALS)))


def planted(job):
    """The same trades with something real to find: charts with dried-up volume get better results.
    shift  every result moves by half the size, up for dry charts and down for the others
    big    that share of the dry losers becomes +3R, and that share of the other big winners becomes a loss"""
    rows, goal, kind, size = job
    mid, rnd, out = sorted(q[2][7] for q in rows)[len(rows) // 2], random.Random(1), []
    for d, k, f, r in rows:
        dry = f[7] < mid
        if kind == "shift":
            r += size / 2 if dry else -size / 2
        elif rnd.random() < size:
            r = 3.0 if dry and r < 0 else -1.0 if not dry and r >= 2 else r
        out.append((d, k, f, r))
    return verdict(*run((out, goal, False)), bar(len(GOALS)))


def main():
    data, _, days = trainer.prices()
    cut = trainer.split(days)
    skip = {v["s"] for v in json.load(open(trainer.PRACTICE)).values()} if os.path.exists(trainer.PRACTICE) else set()
    hi = days[days.index(cut) - trainer.AHEAD - 1]
    stocks = [(s, b) for s, b in data.items() if s not in skip]
    find = lambda lo, hi: sorted(q for r in trainer.pool_map(trainer.judge_stock, ((s, b, lo, hi) for s, b in stocks)) for q in r if q[1] != "random")
    rows, need, passed = find(days[90], hi), bar(len(GOALS)), []
    print(f"{len(rows)} past setups, {rows[0][0]} to {rows[-1][0]}. All results are known before {cut}. Needs z {need:.1f}.")
    with mp.Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
        res = pool.map(run, [(rows, g, p) for g in GOALS.values() for p in (False, True)], 1)
        for k, (name, goal) in enumerate(GOALS.items()):
            best, rest = res[2 * k]
            g, good = verdict(best, rest, need)
            print(f"\n{name.upper()}\n{line('best third', best)}\n{line('the rest', rest)}")
            print(f"  gap {mean(best) - mean(rest):+.2f}R, z {g:+.1f}. Best third against zero: z {spread(best)[0] / spread(best)[1]:+.1f}. {'PASSED' if good else 'NOT PASSED'}")
            b2, r2 = res[2 * k + 1]
            print(f"  trained on the past only: best third {mean(b2):+.2f}R ({len(b2)}), the rest {mean(r2):+.2f}R ({len(r2)}), z {z(b2, r2):+.1f}")
            _, model = third(rows, [], goal)
            top = sorted(zip(model["w"][1:], trainer.FEATURES), key=lambda q: -abs(q[0]))[:5]
            print("  leans on: " + "; ".join(f"{'more' if w > 0 else 'less'} {n} ({w:+.2f})" for w, n in top))
            if good:
                passed.append((abs(g), name, goal))
        print("\nCHECK OF THE TEST")
        for name, goal in GOALS.items():
            q = pool.map(shuffled, [(rows, goal, s) for s in range(ROUNDS)], 1)
            print(f"  {name}: results dealt out at random: {sum(p for _, p in q)} of {ROUNDS} pass, z between {min(g for g, _ in q):+.1f} and {max(g for g, _ in q):+.1f}")
        plants = [("shift", .2), ("shift", .3), ("shift", .5), ("shift", 1), ("big", .1), ("big", .2)]
        for name, goal in GOALS.items():
            print(f"  {name}, real effect planted: " + ", ".join(f"{k} {v}: z {g:+.1f}{' found' if p else ''}" for (k, v), (g, p) in
                  zip(plants, pool.map(planted, [(rows, goal, k, v) for k, v in plants], 1))))
    if not passed:
        print("\nNothing passed, so the newer months were not looked at.")
        return
    _, name, goal = max(passed)
    new = find(cut, days[-trainer.AHEAD - 1])
    out, _ = third(rows, new, goal)
    best, rest = [(d, r) for d, r, t in out if t], [(d, r) for d, r, t in out if not t]
    g, good = verdict(best, rest, 2.0)
    print(f"\nNEWER MONTHS, {name}\n{line('best third', best)}\n{line('the rest', rest)}\n  z {g:+.1f}. {'PASSED' if good else 'NOT PASSED'}")
    with open(LOG, "a") as f:
        f.write(f"{name}, {cut} to {days[-1]}, best {mean(best):+.3f} rest {mean(rest):+.3f} z {g:+.2f} {'passed' if good else 'not passed'}\n")


if __name__ == "__main__":
    main()
