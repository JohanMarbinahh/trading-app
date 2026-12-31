#!/usr/bin/env python3
"""Tuning the pullback rule with a Hadamard table.   python3 scanner/test_hadamard.py

A Hadamard table (AI found the missing one of size 668 in August 2026; size 12 is from 1893) lets 11 settings be tried in 12
runs, where every setting is judged on all 12, instead of 2048 combinations. Fixed before the first run:
  settings  the 11 below, a low and a high value each
  the test  the older months are cut in four. For each part the better side of every setting is chosen on the other three,
            without the 40 trading days around it, and the rule put together that way trades the part it was not chosen on
  passes    when it beats today's rule on the same days with z at least bar(11), the eleventh idea tried, AND makes money"""
import bisect, multiprocessing as mp, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules, trainer
from rules import A, Chart, pattern_a
from test_upswings import bar, line, mean, ok, spread, z

S = [("volMult", 2.0, 4.0), ("minGain", 3.0, 6.0), ("nearADR", .25, 1.0), ("dry", .8, 1.2), ("maxAge", 20, 40), ("maxExt", 4.0, 10.0),
     ("closePos", .4, .7), ("lookHigh", 10, 40), ("above50", False, True), ("stop", .5, 1.0), ("exit", 21, 50)]
SAY = ["volume spike", "jump on the spike day", "distance to the 10 EMA", "volume in the dip", "days to wait", "run-up before the spike",
       "close on the spike day", "new high over days", "above the 50-day", "stop, normal days away", "sell below the average of days"]
FIRST = [1, 1, -1, 1, 1, 1, -1, -1, -1, 1, -1]
TABLE = [FIRST[-k:] + FIRST[:-k] if k else FIRST for k in range(11)] + [[-1] * 11]       # Plackett and Burman, 12 runs
NOW = dict(A, stop=rules.MIN_STOP, exit=21)
for a in range(11):                                     # it only works when every two settings are independent in the table
    assert sum(r[a] for r in TABLE) == 0 and all(sum(r[a] * r[b] for r in TABLE) == 0 for b in range(a))


def rule(row):
    return dict(NOW, **{n: (hi if v > 0 else lo) for (n, lo, hi), v in zip(S, row)})


def deals(x, p, last):
    st, out, free = pattern_a(x, p)[0], [], -1
    line_ = x.e21 if p["exit"] == 21 else x.m50
    for i in range(71, x.N - 1):
        if st[i] != "TRIGGER" or i <= free or x.D[i] > last or not ok(x, i):
            continue
        entry = x.C[i]
        stop = min(min(x.L[i - rules.STOP_LOOK + 1:i + 1]), entry * (1 - p["stop"] * x.adr[i] / 100))
        end = min(x.N - 1, i + trainer.AHEAD)
        out_, j = x.C[end], end
        for j in range(i + 1, end + 1):
            if x.L[j] <= stop:
                out_ = min(x.O[j], stop)
                break
            if x.C[j] < line_[j]:
                out_ = x.C[j]
                break
        free = j
        out.append((x.D[i], (out_ * (1 - rules.COST / 100) - entry * (1 + rules.COST / 100)) / (entry - stop)))
    return out


def study(job):
    bars, last, plans = job
    x = Chart(bars)
    return [deals(x, p, last) for p in plans] if x.N > 75 else None


def run(data, last, plans):
    with mp.Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
        got = [r for r in pool.imap_unordered(study, ((b, last, plans) for b in data.values()), 16) if r]
    return [[t for r in got for t in r[k]] for k in range(len(plans))]


def main():
    data, _, days = trainer.prices()
    cut = trainer.split(days)
    traded = {b[0] for b in max(data.values(), key=len)}
    days = [d for d in days if d in traded and d < cut]
    data = {s: b for s, b in ((s, [q for q in b if q[0] < cut]) for s, b in data.items()) if len(b) > 75}
    use = days[71:-trainer.AHEAD]
    last = use[-1]
    runs = run(data, last, [rule(r) for r in TABLE] + [NOW])
    now = runs.pop()
    part = [(use[k * len(use) // 4], (use + ["9999"])[(k + 1) * len(use) // 4 if k < 3 else len(use)]) for k in range(4)]
    def effect(keep):
        m = [mean([t for t in r if keep(t[0])]) for r in runs]
        return [sum(v * r[j] for v, r in zip(m, TABLE)) / 6 for j in range(11)]
    picks = []
    for a, b in part:
        lo = days[max(0, bisect.bisect_left(days, a) - trainer.AHEAD)]
        hi = days[min(len(days) - 1, bisect.bisect_left(days, b) + trainer.AHEAD)] if b != "9999" else "9999"
        picks.append([1 if e > 0 else -1 for e in effect(lambda d: d < lo or d >= hi)])
    new = [t for k, r in enumerate(run(data, last, [rule(p) for p in picks])) for t in r if part[k][0] <= t[0] < part[k][1]]
    need = bar(11)
    print(f"Pullback rule, {use[0]} to {last}, {len(now)} trades with today's settings. The 12 runs: {min(map(len, runs))} to {max(map(len, runs))} trades each.")
    print("\nHow much each setting matters, all older months together (high against low value):")
    for j, e in sorted(enumerate(effect(lambda d: True)), key=lambda q: -abs(q[1])):
        same = sum(p[j] == (1 if e > 0 else -1) for p in picks)
        print(f"  {SAY[j]:<32} {S[j][1]!s:>5} or {S[j][2]!s:<5} {e:+.2f}R   same choice in {same} of 4 parts   today: {NOW[S[j][0]]}")
    g = z(new, now)
    print(f"\n{line('put together from the table', new)}\n{line('today', now)}")
    print(f"      z {g:+.1f}, {need:.1f} needed. Against zero: z {spread(new)[0] / spread(new)[1]:+.1f}. {'PASSED' if g >= need and mean(new) > 0 else 'NOT PASSED'}")


if __name__ == "__main__":
    main()
