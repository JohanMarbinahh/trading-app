#!/usr/bin/env python3
"""Learns from past upswings, and checks honestly whether the scanner's signals were worth anything.

  python3 scanner/test_upswings.py              all US stocks from Massive
  python3 scanner/test_upswings.py judge        the same, and then the one look at the newer part
  python3 scanner/test_upswings.py marketcrew   the shorter history stored by the daily scan

1. What came before the big upswings, compared with ordinary days and with equally big falls.
2. How many upswings the scanner caught, and what every signal earned, losers included.
   "Random" buys the same stocks on random days with the same stop and exit. A real edge must beat it.
3. Tuning: settings and ways to trade are chosen on the older part of the history only.
4. Bullsnort, also on the older part.
5. The verdict: what was chosen gets one look at the newer part. Every look is logged in results/test_log.txt.
"""
import collections, datetime, functools, glob, itertools, json, math, multiprocessing as mp, os, random, statistics, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules
from rules import A, A_LOW, B, Chart, pattern_a, pattern_b, snort, trade

AHEAD = 20               # days in which the move must happen
MIN_MOVE, MIN_ADR = 20, 4    # a big move = at least 20% and at least 4 normal daily ranges
MIN_PRICE, MIN_DOLLARS = 2, 5e6     # tradable on that day, judged only with data known then
GRID_A = [dict(A, volMult=v, minGain=g, nearADR=n, dry=d, maxAge=m) for v, g, n, d, m in
          itertools.product((2.0, 3.0, 4.0), (4.0, 8.0), (0.5, 1.0), (0.7, 1.0), (20, 40))]
GRID_B = [dict(B, tightMax=t, dryMax=d, vcpMult=m, nearTop=n) for t, d, m, n in
          itertools.product((0.25, 0.33, 0.45), (0.6, 0.7, 0.85), (1.2, 1.5, 2.0), (1.0, 2.0))]
# ways to trade the same signals. late = skip when the price is more than that many normal days above the 10 EMA
WAYS = {"as now": {}, "buy at the next open": dict(open=True), "stop at least 1 normal day away": dict(stop=1.0),
        "stop at least 1.5 normal days away": dict(stop=1.5), "sell below the 10 EMA": dict(exit="e10"),
        "skip what has run too far": dict(late=1.5), "opening gap counts": dict(gap=True)}
WAYS_B = [w for w in WAYS if w != "opening gap counts"]
CONDS = ["any day", "above 50-day average", "volume dried up", "tight range", "near the 10 EMA",
         "volume spike in last 40 days", "pattern A pullback", "pattern B ready",
         "pattern A trigger", "pattern B breakout"]


def ok(x, i):
    return x.C[i] >= MIN_PRICE and (x.dollars[i] or 0) >= MIN_DOLLARS


def deal(x, i, w):
    """rules.trade, but with another entry, stop or exit. Same answer shape: (R, exit day, still open)."""
    if not w or set(w) == {"gap"}:
        return trade(x, i)
    if w.get("late") and x.C[i] > x.e10[i] * (1 + w["late"] * x.adr[i] / 100):
        return None
    entry, first = x.C[i], i + 1
    stop = min(min(x.L[max(0, i - rules.STOP_LOOK + 1):i + 1]), entry * (1 - w.get("stop", rules.MIN_STOP) * x.adr[i] / 100))
    if w.get("open"):
        if i + 1 >= x.N or x.O[i + 1] <= stop * 1.001:
            return None
        entry = x.O[i + 1]
    line, out, j, still = getattr(x, w.get("exit", "e21")), x.C[-1], x.N - 1, True
    for j in range(first, x.N):
        if x.L[j] <= stop:
            out, still = min(x.O[j], stop), False
            break
        if x.C[j] < line[j]:
            out, still = x.C[j], False
            break
    return (out * (1 - rules.COST / 100) - entry * (1 + rules.COST / 100)) / (entry - stop), j, still


def signals(x, stage, label, days, w={}):
    """One trade at a time per stock."""
    out, free = [], 0
    for i in days:
        if stage[i] == label and i >= free and ok(x, i):
            t = deal(x, i, w)
            if t:
                out.append((x.D[i], round(t[0], 3)))
                free = t[1] + 1
    return out


def chance(x, sym, days, w={}):
    """The same stocks on random days, as long as they are above the 21 EMA."""
    out = []
    for i in days:
        if random.Random(sym + x.D[i]).random() < 0.05 and ok(x, i) and x.C[i] > x.e21[i]:
            t = deal(x, i, w)
            if t:
                out.append((x.D[i], round(t[0], 3)))
    return out


def judge(job, plans):
    """The newer part only, for what was chosen on the older part."""
    sym, bars, cut, _ = job
    x = Chart(bars)
    days = [i for i in range(71, x.N - 1) if x.D[i] >= cut]
    out = []
    for name, p, w in plans:
        if name == "A":
            s = signals(x, pattern_a(x, dict(p, gap=True) if w.get("gap") else p)[0], "TRIGGER", days, w)
        else:
            s = signals(x, pattern_b(x, p), "BREAKOUT", days, w)
        out.append((s, chance(x, sym, days, w)))
    return out


def study(job):
    sym, bars, cut, tune = job
    x = Chart(bars)
    first = 71
    old = next((i for i in range(x.N) if x.D[i] >= cut), x.N)      # everything from here on is kept for the verdict
    if old <= first + 5:
        return None
    end = min(old, x.N - AHEAD)
    a, start = pattern_a(x)
    b = pattern_b(x)
    counts = {c: [0, 0, 0] for c in CONDS}
    big = [False] * x.N
    spikes = [i for i in range(51, x.N) if x.v50[i - 1] and x.V[i] >= 3 * x.v50[i - 1] and x.C[i] >= 1.04 * x.C[i - 1]]
    for i in range(first, end):
        if not ok(x, i):
            continue
        need = max(MIN_MOVE, MIN_ADR * x.adr[i]) / 100
        up = max(x.C[i + 1:i + 1 + AHEAD]) >= x.C[i] * (1 + need)
        down = min(x.C[i + 1:i + 1 + AHEAD]) <= x.C[i] / (1 + need)
        big[i] = up
        hh, ll = max(x.H[i - 29:i + 1]), min(x.L[i - 29:i + 1])
        th, tl = max(x.H[i - 3:i + 1]), min(x.L[i - 3:i + 1])
        is_true = (True, x.C[i] > x.m50[i], x.v3[i] <= 0.7 * x.v30[i],
                   hh > ll and math.log(th / tl) <= 0.33 * math.log(hh / ll),
                   abs(x.C[i] / x.e10[i] - 1) * 100 <= 0.5 * x.adr[i],
                   any(i - 40 <= s < i for s in spikes), a[i] == "PULLBACK", b[i] == "READY",
                   a[i] == "TRIGGER", b[i] == "BREAKOUT")
        for c, t in zip(CONDS, is_true):
            if t:
                k = counts[c]
                k[0] += 1; k[1] += up; k[2] += down
    # separate upswings: from the lowest close to the highest close within 20 days
    runs, i = [], first
    while i < end:
        if not big[i]:
            i += 1
            continue
        s = min(range(i, min(i + 6, end)), key=lambda j: x.C[j])
        s = s if big[s] else i
        top = max(range(s + 1, s + 1 + AHEAD), key=lambda j: x.C[j])
        size = x.C[top] / x.C[s] - 1
        sig = next((j for j in range(s, top) if a[j] == "TRIGGER" or b[j] == "BREAKOUT"), None)
        left = x.C[top] / x.C[sig] - 1 if sig is not None else 0
        had = any(s - 40 <= k <= s for k in spikes)
        runs.append((sym, x.D[s], x.D[top], round(size * 100), sig is not None and left >= size / 2,
                     x.v3[s] <= 0.7 * x.v30[s], had, any(s < k <= top for k in spikes)))
        i = top + 1

    days = range(first, min(old, x.N - 1))
    results = lambda stage, label, w={}: signals(x, stage, label, days, w)
    low, low_start = pattern_a(x, A_LOW)
    snorts, free = [], 0        # (group, day, R, big rise within 20 days, big fall)
    for i in days:
        group = None
        if snort(x, i) and x.C[i] * x.V[i] >= 1e6 and i >= free:
            group = "buy the spike, " + ("above 50-day" if x.C[i] > x.m50[i] else "below 50-day")
        elif low[i] == "TRIGGER" and (x.dollars[i] or 0) >= 1e6 and i >= free:
            k = low_start[i]
            group = "wait for pullback, " + ("above 50-day" if x.C[k] > x.m50[k] else "below 50-day")
        t = trade(x, i) if group else None
        if t:
            need = 1 + max(MIN_MOVE, MIN_ADR * x.adr[i]) / 100
            full = i + AHEAD < x.N
            price = "under $1" if x.C[i] < 1 else "$1 to $5" if x.C[i] < 5 else "over $5"
            snorts.append((group, price, x.D[i], round(t[0], 3),
                           max(x.C[i + 1:i + 1 + AHEAD]) >= x.C[i] * need if full else None,
                           min(x.C[i + 1:i + 1 + AHEAD]) <= x.C[i] / need if full else None))
            if group.startswith("wait"):
                free = t[1] + 1
    rand = chance(x, sym, days)
    grid = []
    if tune:
        grid = [results(pattern_a(x, p)[0], "TRIGGER") for p in GRID_A]
        grid += [results(pattern_b(x, p), "BREAKOUT") for p in GRID_B]
    ways = {}
    if tune:
        gap = pattern_a(x, dict(A, gap=True))[0]
        for name, w in WAYS.items():
            ways["A", name] = results(gap if w.get("gap") else a, "TRIGGER", w)
            ways["B", name] = results(b, "BREAKOUT", w) if name in WAYS_B else []
            ways["random", name] = chance(x, sym, days, w)
    return counts, runs, results(a, "TRIGGER"), results(b, "BREAKOUT"), rand, grid, snorts, ways


def spread(t):
    """Average and its uncertainty. Trades from the same week rise and fall together, so weeks are counted, not trades."""
    n, t = len(t), [(d, min(r, rules.CAP)) for d, r in t]
    if n < 2:
        return -9, 99
    m, by = sum(r for _, r in t) / n, collections.defaultdict(float)
    for d, r in t:
        by[datetime.date.fromisoformat(d).isocalendar()[:2]] += r - m
    return m, math.sqrt(sum(v * v for v in by.values())) / n * math.sqrt(len(by) / max(1, len(by) - 1))


def z(t, rand):
    """How far a result is above random days, in standard errors."""
    (a, sa), (b, sb) = spread(t), spread(rand)
    return (a - b) / math.hypot(sa, sb)


bar = lambda tests: statistics.NormalDist().inv_cdf(1 - 0.05 / tests)       # holds however the tests are related


def line(name, t):
    v = sorted(r for _, r in t)
    if not v:
        return f"  {name:<44} no trades"
    m, se = spread(t)
    return (f"  {name:<44}{len(v):>6} trades  {100 * sum(r > 0 for r in v) / len(v):>3.0f}% winners  "
            f"average {m:+.2f}R (+/-{2 * se:.2f})  median {v[len(v) // 2]:+.2f}R  best {v[-1]:+.1f}R")


def mean(t):
    return sum(min(r, rules.CAP) for _, r in t) / len(t) if t else -9


def main():
    local = len(sys.argv) > 1 and sys.argv[1] == "marketcrew"
    if local:
        data = {}
        for p in glob.glob(os.path.join(rules.os_dir, "data", "[A-Z]*.json")):
            d = json.load(open(p))
            data[os.path.basename(p)[:-5]] = [d[k] for k in sorted(d)]
    else:
        import massive_prices as m
        data = m.load()
        keep = {**m.names("delisted.json"), **m.names()}     # company shares only, delisted ones included
        if keep:
            data = {s: b for s, b in data.items() if s in keep}
    data = {s: b for s, b in data.items() if len(b) > 76}
    if not data:
        sys.exit("No stored prices yet. Run:  python3 scanner/massive_prices.py update")
    days = sorted({b[0] for bars in data.values() for b in bars})
    cut = days[71 + int((len(days) - 71) * 0.6)]
    if not local:
        import trainer
        cut = trainer.split(days)
    tune = len(days) >= 250
    print(f"{len(data)} stocks, {days[0]} to {days[-1]}. Parts 1 to 4 only use signals before {cut}.")
    with mp.Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
        R = [r for r in pool.imap_unordered(study, ((s, b, cut, tune) for s, b in data.items()), 8) if r]

    print(f"\n1. CHANCE OF A BIG MOVE WITHIN {AHEAD} DAYS (at least {MIN_MOVE}% and {MIN_ADR} normal daily ranges)")
    print(f"  {'what the chart showed that day':<34}{'days':>8}{'big rise':>10}{'big fall':>10}")
    for c in CONDS:
        n, u, d = (sum(r[0][c][k] for r in R) for k in range(3))
        if n:
            print(f"  {c:<34}{n:>8}{100 * u / n:>9.1f}%{100 * d / n:>9.1f}%")
    runs = [q for r in R for q in r[1]]
    if runs:
        pc = lambda k: f"{100 * sum(q[k] for q in runs) / len(runs):.0f}%"
        print(f"\n2. {len(runs)} SEPARATE UPSWINGS, median size {sorted(q[3] for q in runs)[len(runs) // 2]}%")
        print(f"  volume had dried up at the start: {pc(5)}   a volume spike in the 40 days before: {pc(6)}"
              f"   a volume spike on the way up: {pc(7)}")
        print(f"  caught by the scanner with at least half of the move left: {pc(4)}")
    print("\n  What the signals earned, bought at the close, costs included")
    TA, TB, TR = ([t for r in R for t in r[k]] for k in (2, 3, 4))
    print(line("Pattern A trigger", TA)); print(line("Pattern B breakout", TB)); print(line("Random days, same stocks", TR))
    plans, tests = [], len(GRID_A) + len(GRID_B) + len(WAYS) - 1 + len(WAYS_B) - 1
    if tune:
        print(f"\n3. CHOOSING, on the older part only. {tests} versions tried, so the best one needs z {bar(tests):.1f} to stand out from luck.")
        W = {k: [t for r in R for t in r[7][k]] for k in R[0][7]}
        for name, grid, off, base, ways in (("A", GRID_A, 0, A, WAYS), ("B", GRID_B, len(GRID_A), B, WAYS_B)):
            sets = [[t for r in R for t in r[5][off + k]] for k in range(len(grid))]
            enough = [k for k in range(len(grid)) if len(sets[k]) >= 100]
            if not enough:
                print(f"  Pattern {name}: fewer than 100 signals per setting, too few to choose from")
                continue
            best, now = max(enough, key=lambda k: mean(sets[k])), grid.index(base)
            diff = {k: v for k, v in grid[best].items() if v != base[k]}
            print(f"  Pattern {name}, best of {len(grid)} settings: {diff or 'the current ones'}   z {z(sets[best], TR):+.1f}")
            print(line("  best settings", sets[best])); print(line("  current settings", sets[now]))
            print(f"  Pattern {name}, current settings traded in other ways (random days traded the same way in brackets)")
            for w in ways:
                t = W[name, w]
                print(line("  " + w, t) + f"  [{mean(W['random', w]):+.2f}R]  z {z(t, W['random', w]):+.1f}")
            # the entry you can really get is the next open, so that one is reported but not picked for its result
            pick = max((w for w in ways if w != "buy at the next open" and len(W[name, w]) >= 100),
                       key=lambda w: mean(W[name, w]) - mean(W["random", w]), default="as now")
            print(f"  Chosen for pattern {name}: {diff or 'current settings'}, {pick}")
            plans += [(name, grid[best], WAYS[pick], f"{name} as chosen"), (name, base, {}, f"{name} as now"),
                      (name, base, WAYS["buy at the next open"], f"{name} as now, bought at the next open")]
    S = [q for r in R for q in r[6]]
    print("\n4. BULLSNORT, older part: buy the volume spike at once, or wait for the pullback? (at least $1M traded)")
    print("  Prices are today's split-corrected ones, so 'under $1' can miss stocks that later did a reverse split.")
    for g in sorted({q[0] for q in S}):
        for price in ("over $5", "$1 to $5", "under $1"):
            v = [q for q in S if q[0] == g and q[1] == price]
            if v:
                print(line(f"{g}, {price}", [(q[2], q[3]) for q in v]))
                w = [q for q in v if q[4] is not None]
                if w:
                    print(f"  {'':<44}{'':>6}  within 20 days: big rise {100 * sum(q[4] for q in w) / len(w):.0f}%, "
                          f"big fall {100 * sum(q[5] for q in w) / len(w):.0f}%")
    if plans and "judge" in sys.argv:
        with mp.Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
            J = list(pool.imap_unordered(functools.partial(judge, plans=[p[:3] for p in plans]), ((s, b, cut, tune) for s, b in data.items()), 8))
        log = os.path.join(rules.os_dir, "results", "test_log.txt")
        looks = len(open(log).readlines()) + 1 if os.path.exists(log) else 1
        need = bar(2)
        print(f"\n5. VERDICT on the newer part, {cut} to {days[-1]} (look number {looks}). 'As chosen' must beat both random days and zero by z {need:.1f}.")
        said = []
        for k, (name, p, w, label) in enumerate(plans):
            t, q = ([v for j in J for v in j[k][side]] for side in (0, 1))
            score = z(t, q) if len(t) >= 30 else 0
            print(line("  " + label, t)); print(line("    random days, traded the same way", q))
            m, se = spread(t)
            own = m / se if len(t) >= 30 else 0
            word = f"z {score:+.1f} against random days, {own:+.1f} against earning nothing"
            if label.endswith("as chosen"):
                word += ", PASSED" if min(score, own) >= need else ", NOT PASSED"
                said.append(f"{label}: {len(t)} trades {mean(t):+.2f}R against {mean(q):+.2f}R, {word}")
            print(f"    {word}")
        with open(log, "a") as f:
            f.write(f"{datetime.date.today()} {cut} to {days[-1]}: " + "; ".join(said) + "\n")
    elif plans:
        print("\n5. No look at the newer part yet. Add 'judge' to take it, once.")
    out = os.path.join(rules.os_dir, "results", "past_upswings.csv")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w") as f:
        f.write("symbol,start,top,gain_percent,caught,dry_volume_at_start,spike_in_40_days_before,spike_on_the_way\n")
        for q in sorted(runs, key=lambda q: -q[3]):
            f.write(",".join(str(v) for v in q) + "\n")
    print(f"\nEvery upswing, caught or missed: {out}")


if __name__ == "__main__":
    main()
