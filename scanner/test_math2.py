#!/usr/bin/env python3
"""Second round of ideas from maths that AI solved, after reading all 1,671 entries.   python3 scanner/test_math2.py

Same rules as test_math.py: the proofs say nothing about prices, only the way of measuring is borrowed. One version each,
fixed before the first run, only what was known at the close of the decision day, older months only.

WHICH SETUPS TO TAKE (best third against the rest)
  supply     cheapest way through a random landscape (first-passage percolation): shares traded above today's price in the
             last 120 days, counted in normal days of trading. That is what has to be sold before the way is free. Less = better
  staircase  Erdos problem 1026, rising subsequences: the longest staircase of higher and higher closes hidden in 60 days. Longer = better
  lead       path signatures: the area between volume and price over 60 days. Volume first and price after = better
  radar      Barker sequences, used in radar to find a known pulse in noise: how well the last 60 days match a drawn ideal
             chart (spike and quiet pullback, or shrinking swings with drying volume), slid along in time. Better match = better
  sync       Kuramoto's oscillators: do the 20 stocks that move most like this one swing in step with it right now? More in step = better
  twins      near-neighbour search: the 50 most similar setups whose trades were already closed, and what they earned. More = better
  council    fair ranking with three voters (Kemeny): strength, tightness and dry volume each rank the setup against the last
             60 days' setups, and the middle vote counts. Higher = better
  boost      AdaBoost: 40 simple yes/no questions, learned every month from closed trades that made at least 1R. Higher = better
  surprise   entropy of sums: how disorderly the up and down patterns of 60 days are. More orderly = better
  echo       Chowla's conjecture on signs that look random: do up days follow up days, over 1 to 5 days, for 120 days? More = better
  tipping    sharp thresholds: before a system tips it gets slower to swing back. Is that happening in the last 30 days
             compared with the 30 before? More = better

HOW TO TRADE THEM (the same setups, traded in another way, trade by trade)
  onesample  prophet inequalities with one sample: take the profit when it reaches the best level that the latest closed trade had
  patience   the Hadamard table pointed at this one: sell at the first close below the 50-day average instead of the 21-day.
             It was found on pullbacks, so the tight and near setups are the fresh evidence and must agree
  balance    vector balancing: of the day's setups take five that move as little alike as possible, against five at random.
             Passes when the results swing less and the average is not clearly worse

  passes     z at least bar(TRIED). All ideas so far are counted: ten in round one, the Hadamard table and these fourteen
  newer      only looked at for ideas that pass, once each, and logged
"""
import bisect, heapq, itertools, math, os, random, sys
from types import SimpleNamespace
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules, trainer
import test_math as one
from rules import Chart
from test_upswings import bar, line, mean, spread, z

PICK = ["supply", "staircase", "lead", "radar", "sync", "twins", "council", "boost", "surprise", "echo", "tipping"]
LEARN = ["twins", "boost"]
TRIED = 10 + 1 + len(PICK) + 3
dot, date = one.dot, one.date
clip = lambda r: max(-1.5, min(5, r))


# ------------------------------------------------ one chart

def supply(x, i):
    c, t = x.C[i], 0
    for j in range(max(0, i - 119), i + 1):
        if x.H[j] > c:
            t += x.V[j] * (1 if x.L[j] >= c else (x.H[j] - c) / (x.H[j] - x.L[j]))
    return -t / max(1, x.v50[i])


def staircase(x, i, n=60):
    top = []
    for c in x.C[i - n + 1:i + 1]:
        k = bisect.bisect_left(top, c)
        top[k:k + 1] = [c]
    return len(top) / n


def lead(x, i, n=60):
    total, w, out = sum(x.V[i - n + 1:i + 1]) or 1, 0.0, 0.0
    first = math.log(x.C[i - n])
    for j in range(i - n + 1, i + 1):
        share = x.V[j] / total
        out += (w + share / 2) * math.log(x.C[j] / x.C[j - 1])
        w += share
    return (out - (math.log(x.C[i]) - first) / 2) / (max(x.adr[i], .2) / 100)


def norm(v):
    m = sum(v) / len(v)
    v = [a - m for a in v]
    s = math.sqrt(dot(v, v)) or 1
    return [a / s for a in v]


def ideals():
    """Pairs of price and volume shapes, 60 days each, the last one being the decision day."""
    out = []
    for k in (30, 35, 40, 45, 50, 55):                              # a flat time, a jump on heavy volume, a quiet dip, the first step up
        p = [0.0] * k + [1 - .35 * min(1, (j - k) / max(1, 57 - k)) for j in range(k, 60)]
        p[59] += .15
        out.append((p, [1.0] * k + [max(.5, 4 * .6 ** (j - k)) for j in range(k, 60)]))
    for k in (20, 25, 30):                                          # a rise, then swings that shrink while the volume dries up
        q = 60 - k
        p = [j / k for j in range(k)] + [1 - .3 * (1 - j / q) * abs(math.sin(3 * math.pi * j / q)) for j in range(q)]
        out.append((p, [1.3] * k + [1.3 - .8 * j / q for j in range(q)]))
    return [(norm(p), norm(v)) for p, v in out]


IDEAL = ideals()


def radar(x, i, n=60):
    p = norm([math.log(c) for c in x.C[i - n + 1:i + 1]])
    v = norm([math.log(1 + x.V[j] / max(1, x.v50[i])) for j in range(i - n + 1, i + 1)])
    return max((dot(p, a) + dot(v, b)) / 2 for a, b in IDEAL)


def surprise(x, i, n=60):
    c, seen = x.C[i - n + 1:i + 1], {}
    for a in range(n - 2):
        k = tuple(sorted(range(3), key=lambda q: c[a + q]))
        seen[k] = seen.get(k, 0) + 1
    return sum(v / (n - 2) * math.log(v / (n - 2)) for v in seen.values())


def echo(x, i):
    s = [(x.C[j] > x.C[j - 1]) - (x.C[j] < x.C[j - 1]) for j in range(max(1, i - 119), i + 1)]
    return sum(dot(s[h:], s[:-h]) / (len(s) - h) for h in range(1, 6))


def tipping(x, i):
    def memory(v):
        n = len(v)
        t = [k - (n - 1) / 2 for k in range(n)]
        m, b = sum(v) / n, dot(t, v) / dot(t, t)
        e = [a - m - b * k for a, k in zip(v, t)]
        return dot(e[1:], e[:-1]) / (dot(e, e) or 1)
    y = [math.log(c) for c in x.C[i - 59:i + 1]]
    return memory(y[30:]) - memory(y[:30])


def patient(x, i):
    """The same trade, sold below the 50-day average. A stock that is already below it is traded as usual."""
    e = min(x.N, i + trainer.AHEAD + 1)
    slow = x.m50 if x.C[i] > x.m50[i] else x.e21
    r, end, _ = rules.trade(SimpleNamespace(N=e, e21=slow[:e], **{k: getattr(x, k)[:e] for k in ("O", "L", "C", "adr")}), i)
    return r, end


def stock(job):
    got = one.stock(job)
    if not got:
        return None
    sym, rows, spikes = got
    x = Chart(job[1])
    at = {d: k for k, d in enumerate(x.D)}
    for q in rows:
        i, end = at[q["d"]], at[q["end"]]
        q.update(supply=supply(x, i), staircase=staircase(x, i), lead=lead(x, i), radar=radar(x, i), surprise=surprise(x, i),
                 echo=echo(x, i), tipping=tipping(x, i), votes=(sum(math.log(x.C[j] / x.C[j - 1]) for j in range(i - 59, i + 1)) / max(x.adr[i], .2),
                                                               -x.r5[i] / max(x.adr[i], .2), -x.v3[i] / max(1, x.v50[i])))
        risk = x.C[i] - rules.stop_at(x, i)
        q["top"] = max((x.H[j] - x.C[i] for j in range(i + 1, end)), default=0) / risk        # the exit day itself is not counted
        q["cost"] = 2 * rules.COST / 100 * x.C[i] / risk
        q["slow"], last = patient(x, i)
        q["slowend"] = x.D[min(last, x.N - 1)]
    return sym, rows, spikes


# ------------------------------------------------ the whole market on one day

def phases(r, last=5):
    """Where a stock is in its swing around its own 20-day average, for the last few days."""
    p = [0.0]
    for a in r:
        p.append(p[-1] + a)
    e = rules.ema(p, 20)
    off = [a - b for a, b in zip(p, e)]
    step = [off[j] - off[j - 3] for j in range(3, len(off))]
    size = lambda v: math.sqrt(sum(a * a for a in v[-60:]) / len(v[-60:])) or 1
    so, st = size(off), size(step)
    return [math.atan2(-step[j] / st, off[j + 3] / so) for j in range(len(step) - last, len(step))]


def market(job):
    day, R, want, _ = job
    _, out = one.market(job)
    ph = {}
    def phase(s):
        if s not in ph:
            ph[s] = phases(R.get(s) or want[s])
        return ph[s]
    std = {s: norm(r) for s, r in want.items()}
    for s, q in out.items():
        every = [phase(s)] + [phase(k) for k in q["kin"]]
        q["sync"] = sum(math.hypot(sum(math.cos(p[j]) for p in every), sum(math.sin(p[j]) for p in every)) for j in range(5)) / 5 / len(every)
        q["cor"] = {k: dot(std[s], v) for k, v in std.items() if k != s}
    return day, out


# ------------------------------------------------ what learns from trades already closed

def grow(train):
    """AdaBoost: 40 questions of the form 'is this number above that limit', each with a weight."""
    n, m = len(train), len(train[0]["f"])
    y = [1 if q["r"] >= 1 else -1 for q in train]
    pos = sum(v > 0 for v in y)
    w = [.5 / pos if v > 0 else .5 / (n - pos) for v in y]
    ask = []
    for j in range(m):
        v = [q["f"][j] for q in train]
        s = sorted(v)
        for c in sorted({s[len(s) * k // 10] for k in range(1, 10)}):
            ask.append((j, c, [k for k in range(n) if v[k] >= c]))
    out = []
    for _ in range(40):
        plus = sum(a for a, b in zip(w, y) if b > 0)
        wy = [a * b for a, b in zip(w, y)]
        total = sum(wy)
        best = max(((2 * sum(map(wy.__getitem__, up)) - total, k) for k, (_, _, up) in enumerate(ask)), key=lambda t: abs(t[0]))
        edge, k = best
        edge = max(-.99, min(.99, edge / sum(w)))
        if abs(edge) < 1e-4:
            break
        a = .5 * math.log((1 + edge) / (1 - edge))
        j, c, up = ask[k]
        out.append((j, c, a))
        up = set(up)
        w = [v * math.exp(-a * b * (1 if q in up else -1)) for q, (v, b) in enumerate(zip(w, y))]
        t = sum(w)
        w = [v / t for v in w]
    return out


def learn(rows):
    rows = sorted(rows, key=lambda q: (q["d"], q["s"]))
    real = [q for q in rows if q["kind"] != "random"]
    closed = sorted(real, key=lambda q: (q["end"], q["d"], q["s"]))
    past, k, month, scale, model = [], 0, None, None, None
    latest, seen = {}, []
    for day, group in itertools.groupby(rows, key=lambda q: q["d"]):
        group = list(group)
        while k < len(closed) and closed[k]["end"] < day:
            past.append(closed[k])
            latest[closed[k]["kind"]] = closed[k]
            if scale:
                past[-1]["z"] = tuple((a - b) / c for a, (b, c) in zip(past[-1]["f"], scale))
            k += 1
        if len(past) >= 300 and day[:7] != month:
            month, cols = day[:7], list(zip(*(q["f"] for q in past)))
            scale = []
            for c in cols:
                s = sorted(c)
                scale.append((s[len(s) // 2], (s[len(s) * 9 // 10] - s[len(s) // 10]) or 1))
            for q in past:
                q["z"] = tuple((a - b) / c for a, (b, c) in zip(q["f"], scale))
            model = grow(past)
        recent = [q["votes"] for q in seen if (date(day) - date(q["d"])).days <= 60]
        ranks = [sorted(v) for v in zip(*recent)] if len(recent) >= 50 else None
        for q in group:
            if scale:
                me = tuple((a - b) / c for a, (b, c) in zip(q["f"], scale))
                q["twins"] = sum(clip(p["r"]) for p in heapq.nsmallest(50, past, key=lambda p: math.dist(me, p["z"]))) / 50
                q["boost"] = sum(a if q["f"][j] >= c else -a for j, c, a in model)
            if ranks:
                q["council"] = sorted(bisect.bisect_left(s, v) / len(s) for s, v in zip(ranks, q["votes"]))[1]
            c = latest.get(q["kind"])
            if c:
                q["sold"] = c["top"] - q["cost"] if q["top"] > c["top"] else q["r"]
        seen += [q for q in group if q["kind"] != "random"]
        seen = [q for q in seen if (date(day) - date(q["d"])).days <= 60]
    for q in rows:
        q.pop("z", None)
    return rows


# ------------------------------------------------ the tests of how to trade

def paired(rows, new):
    """Trade by trade: the new way minus today's way."""
    return [(q["d"], min(q[new], rules.CAP) - min(q["r"], rules.CAP)) for q in rows if q.get(new) is not None]


def five(day):
    """Five of the day's setups that move as little alike as possible: start with the least alike pair, then keep adding."""
    s = {q["s"]: q for q in day}
    pick = list(min(((a, b) for a, b in itertools.combinations(sorted(s), 2)), key=lambda p: s[p[0]]["cor"][p[1]]))
    while len(pick) < 5:
        pick.append(min((k for k in sorted(s) if k not in pick), key=lambda k: sum(s[k]["cor"][p] for p in pick)))
    return [s[k] for k in pick]


def balance(rows, seed=1, choose=five):
    """Per day: (how much five random setups swing) minus (how much the balanced five swing), and the two averages."""
    rnd, by = random.Random(seed), {}
    for q in rows:
        if q.get("cor") is not None:
            by.setdefault(q["d"], []).append(q)
    by = {d: v for d, v in by.items() if len(v) >= 10}
    names = {d: {q["s"] for q in v} for d, v in by.items()}
    by = {d: [q for q in v if names[d] - {q["s"]} <= q["cor"].keys()] for d, v in by.items()}
    by = {d: v for d, v in by.items() if len(v) >= 10}
    get = lambda v: sum(clip(q["r"]) for q in v) / 5
    new = {d: get(choose(v)) for d, v in by.items()}
    old = {d: [get(rnd.sample(v, 5)) for _ in range(200)] for d, v in by.items()}
    level = sum(sum(v) / 200 for v in old.values()) / len(old)
    here = sum(new.values()) / len(new)
    calm = [(d, sum((a - level) ** 2 for a in old[d]) / 200 - (new[d] - here) ** 2) for d in by]
    gain = [(d, new[d] - sum(old[d]) / 200) for d in by]
    sd = lambda v: math.sqrt(sum(v) / len(v))
    return calm, gain, sd([(a - level) ** 2 for v in old.values() for a in v]), sd([(a - here) ** 2 for a in new.values()]), level, here


score = lambda t: spread(t)[0] / (spread(t)[1] or 1)


def main():
    data, _, days = trainer.prices()
    cut = trainer.split(days)
    traded = {b[0] for b in max(data.values(), key=len)}
    days = [d for d in days if d in traded]
    hi = days[bisect.bisect_left(days, cut) - trainer.AHEAD - 1]
    old = {s: [b for b in q if b[0] < cut] for s, q in data.items()}        # the newer months are not even loaded into the test
    rows = one.build(days[90], hi, {s: b for s, b in old.items() if len(b) > 75}, [d for d in days if d < cut], stock, market, learn)
    real, rand, need = [q for q in rows if q["kind"] != "random"], [q for q in rows if q["kind"] == "random"], bar(TRIED)
    assert max(max(q["end"], q["slowend"]) for q in rows) < cut
    print(f"{len(real)} past setups, {real[0]['d']} to {real[-1]['d']}. All results are known before {cut}. {TRIED} ideas in all, so z {need:.2f} is needed.")
    passed = []
    for idea in PICK:
        a, b, limit = one.split(real, idea)
        g = z(a, b)
        ok = g >= need and mean(a) > 0
        ra, rb, _ = one.split(rand, idea)
        print(f"\n{idea.upper()}\n{line('best third', a)}\n{line('the rest', b)}")
        print(f"      gap {mean(a) - mean(b):+.2f}R, z {g:+.1f}. Best third against zero: z {score(a):+.1f}. {'PASSED' if ok else 'NOT PASSED'}"
              + "   by kind: " + ", ".join(f"{k} {mean(p) - mean(q):+.2f}R (z {z(p, q):+.1f})" for k in ("pullback", "tight", "near")
                                           for p, q in [one.split([r for r in real if r["kind"] == k], idea, limit)[:2]] if len(p) > 20 and len(q) > 20)
              + f"   random days: {mean(ra):+.2f}R against {mean(rb):+.2f}R, z {z(ra, rb):+.1f}")
        if ok:
            passed.append((idea, limit))
    for idea, new in (("onesample", "sold"), ("patience", "slow")):
        t, r = paired(real, new), paired(rand, new)
        had = [q for q in real if q.get(new) is not None]
        ok = score(t) >= need and mean([(q["d"], q[new]) for q in had]) > 0
        fresh = paired([q for q in real if q["kind"] != "pullback"], new)
        if idea == "patience":
            ok = ok and score(fresh) >= bar(1)
        print(f"\n{idea.upper()}\n{line('the new way', [(q['d'], q[new]) for q in had])}\n{line('today', [(q['d'], q['r']) for q in had])}")
        print(f"      difference {score(t) and spread(t)[0]:+.3f}R a trade, z {score(t):+.1f}. {'PASSED' if ok else 'NOT PASSED'}   by kind: "
              + ", ".join(f"{k} {spread(p)[0]:+.2f}R (z {score(p):+.1f})" for k in ("pullback", "tight", "near") for p in [paired([q for q in real if q["kind"] == k], new)])
              + f"   without pullbacks z {score(fresh):+.1f}   random days {spread(r)[0]:+.2f}R (z {score(r):+.1f})")
        if ok:
            passed.append((idea, None))
    calm, gain, so, sn, level, here = balance(real)
    ok = score(calm) >= need and score(gain) > -1
    print(f"\nBALANCE, {len(calm)} days with at least ten setups\n  five at random      average {level:+.2f}R, swings {so:.2f}R\n  five least alike    average {here:+.2f}R, swings {sn:.2f}R")
    print(f"      calmer with z {score(calm):+.1f}, average against random z {score(gain):+.1f}. {'PASSED' if ok else 'NOT PASSED'}")
    if ok:
        passed.append(("balance", None))
    twin = lambda v: [sum(q["cor"].get(p["s"], 0) for p, q in itertools.combinations(v, 2)) / 10]
    by = {}
    for q in real:
        by.setdefault(q["d"], []).append(q)
    pick = [five(v) for v in by.values() if len(v) >= 10 and all(len({p["s"] for p in v} - q.get("cor", {}).keys()) <= 1 for q in v)]
    if pick:
        print(f"      average correlation inside the five: {sum(twin(v)[0] for v in pick) / len(pick):+.2f}")

    print("\nCHECK OF THE TEST")
    hits = {i: 0 for i in PICK if i not in LEARN}
    for seed in range(200):
        s = one.shuffled(real, seed)
        for i in hits:
            a, b, _ = one.split(s, i)
            hits[i] += z(a, b) >= need
    print("  results dealt out at random, false passes in 200 rounds: " + ", ".join(f"{i} {n}" for i, n in hits.items()))
    n = sum(trainer.pool_map(again, [(seed, need, real) for seed in range(20)]))-20
    print(f"  the two that learn, 40 rounds: {n}")
    n = 0
    for seed in range(100):
        t = one.shuffled(real, seed)
        c, g, *_ = balance(t, seed)
        n += score(c) >= need and score(g) > -1
    print(f"  balance with the results dealt out at random, 100 rounds: {n}")
    if not passed:
        print("\nNothing passed, so the newer months were not looked at.")
    else:
        print("\nPASSED: " + ", ".join(i for i, _ in passed) + ". The newer months have not been looked at yet.")


def again(job):
    seed, need, real = job
    s = learn(one.shuffled(real, seed))
    return 1 + sum(z(*one.split(s, i)[:2]) >= need for i in LEARN)       # 1 is added because pool_map drops zeros


if __name__ == "__main__":
    main()
