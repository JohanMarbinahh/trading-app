#!/usr/bin/env python3
"""Can ideas from the maths that AI solved in 2026 make the setups better?   python3 scanner/test_math.py

None of the proofs says anything about prices. What can be borrowed is the way of measuring. Each idea is one number per
setup, using only what was known at the close of the decision day. Fixed before the first run, one version each:

  clean     Riemann zeros and random matrices: noise in a table of correlations has a known upper edge (Marchenko-Pastur).
            Take away every common movement above the edge and see how strong the stock itself was for 60 days. More = better
  herd      the same table: the share of all movement that is one single common movement. Less herding = better
  fire      percolation (how things spread in a network): of the 20 stocks that move most like this one, market taken away,
            how many had a volume spike in the last 10 days. More = better
  advisers  following many advisers: every chart feature, high and low, is an adviser that gains weight when its past
            advice paid off. Only trades already closed that day count. More support = better
  lately    choosing between slot machines (bandits): how the same kind of setup in equally wild stocks did in the last
            60 calendar days. Better lately = better
  squeeze   jamming of packed balls, with swings measured as in topology: the deepest pullback of the last 60 days against the
            latest one. Pullbacks that shrink more = better (Minervini's contraction)
  blowup    fluids that blow up in finite time: how much faster and faster the price rose for 60 days. Less = better
  waves     primes as a sum of waves: the share of 64 days of movement that sits in the slowest waves. Smoother = better
  spacing   Riemann zeros keep their distance: are the 8 busiest volume days of 120 evenly spaced? More even = better
  onebit    Courtade-Kumar (no clever yes/no summary of noisy data beats one single bit): the one feature, cut in two,
            that worked best on trades closed so far. On the good side = better

  the test  the best third of the setups against the rest (onebit: the good side against the other)
  passes    when the gap has z at least bar(10), because ten ideas are tried, AND the best third makes money
  newer     only looked at for ideas that pass, once each, and logged
"""
import bisect, datetime as dt, math, multiprocessing as mp, operator, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules, trainer
from rules import Chart, snort
from test_upswings import bar, line, mean, spread, z

IDEAS = ["clean", "herd", "fire", "advisers", "lately", "squeeze", "blowup", "waves", "spacing", "onebit"]
WINDOW, CORE, NEAR = 120, 400, 1500
LOG = os.path.join(rules.os_dir, "results", "math_log.txt")
dot = lambda a, b: sum(map(operator.mul, a, b))
date = dt.date.fromisoformat


# ------------------------------------------------ ideas that need one chart only

def swings(x, i, days=60):
    """Depth of each pullback, oldest first. A turn counts when the price has moved one normal daily range the other way."""
    need, out = max(x.adr[i], .2) / 100, []
    a = max(0, i - days + 1)
    top = low = x.H[a]
    down = False
    for j in range(a, i + 1):
        if not down:
            if x.H[j] > top:
                top = x.H[j]
            if x.L[j] < top * (1 - need):
                down, low = True, x.L[j]
        elif x.L[j] < low:
            low = x.L[j]
        if down and x.C[j] > low * (1 + need) and x.C[j] > (top + low) / 2:
            out.append(math.log(top / low))
            top, down = x.H[j], False
    if down:
        out.append(math.log(top / low))
    return out


def squeeze(x, i):
    s = swings(x, i)
    return math.log(max(s[:-1]) / s[-1]) if len(s) >= 2 else None


def blowup(x, i, n=60):
    """Curvature of the log price in normal daily ranges. Above zero = the rise kept getting faster."""
    y = [math.log(v) for v in x.C[i - n + 1:i + 1]]
    t = [2 * k / (n - 1) - 1 for k in range(n)]
    q = [v * v for v in t]
    mq = sum(q) / n
    p = [v - mq for v in q]
    return -dot(p, y) / dot(p, p) / (max(x.adr[i], .2) / 100)


WAVE = [[(math.cos(2 * math.pi * k * j / 64), math.sin(2 * math.pi * k * j / 64)) for j in range(64)] for k in range(1, 33)]


def waves(x, i):
    r = [math.log(x.C[j] / x.C[j - 1]) for j in range(i - 63, i + 1)]
    m = sum(r) / 64
    r = [v - m for v in r]
    e = [sum(v * c for v, (c, _) in zip(r, w)) ** 2 + sum(v * s for v, (_, s) in zip(r, w)) ** 2 for w in WAVE]
    return sum(e[:4]) / (sum(e) or 1)


def spacing(x, i):
    a = max(50, i - 119)
    if i - a < 40:
        return None
    top = sorted(sorted(range(a, i + 1), key=lambda j: x.V[j] / max(x.v50[j - 1] or 1, 1), reverse=True)[:8])
    g = [q - p for p, q in zip(top, top[1:])]
    return sum(min(p, q) / max(p, q) for p, q in zip(g, g[1:])) / (len(g) - 1)


def stock(job):
    """Every setup of one stock with its result and the ideas that need its own chart only, plus the days with a volume spike."""
    sym, bars, lo, hi = job
    x, rows, free = Chart(bars), [], -1
    if x.N < 75:
        return None
    kinds, rnd = trainer.kinds(x), random.Random("math" + sym)
    for i in range(72, x.N):
        if lo <= x.D[i] <= hi and trainer.ok(x, i):
            kind = kinds.get(i)
            if not (kind in ("pullback", "tight", "near") and i > free):
                if rnd.random() >= .02:
                    continue
                kind = "random"
            r, end = trainer.outcome(x, i)[:2]
            if kind != "random":
                free = end
            rows.append(dict(s=sym, d=x.D[i], kind=kind, r=r, end=x.D[min(end, x.N - 1)], f=trainer.features(x, i), squeeze=squeeze(x, i),
                             blowup=blowup(x, i), waves=waves(x, i), spacing=spacing(x, i)))
    return sym, rows, [x.D[i] for i in range(51, x.N) if snort(x, i)]


# ------------------------------------------------ ideas that need the whole market

def factors(R):
    """Common movements above the noise edge, from standardised returns R (stocks x days), strongest first.
    Works through the days x days table, which has the same eigenvalues and is much smaller."""
    n, t = len(R), len(R[0])
    cols = list(zip(*R))
    G = [[0.0] * t for _ in range(t)]
    for a in range(t):
        for b in range(a, t):
            G[a][b] = G[b][a] = dot(cols[a], cols[b]) / t
    edge, out, rnd = (1 + math.sqrt(n / t)) ** 2, [], random.Random(7)
    while len(out) < 15:
        v = [rnd.gauss(0, 1) for _ in range(t)]
        old = 0
        for _ in range(300):
            for _, u in out:
                p = dot(u, v)
                v = [a - p * b for a, b in zip(v, u)]
            w = [dot(row, v) for row in G]
            size = math.sqrt(dot(w, w))
            v = [a / size for a in w]
            if abs(size - old) < 1e-7 * size:
                break
            old = size
        if size <= edge and out:
            break
        out.append((size, v))
    return out, edge


def market(job):
    """clean, herd and fire for the setups of one day. R: daily returns of the liquid stocks up to that day, most traded first."""
    day, R, want, hot = job
    def standard(r):
        m = sum(r) / len(r)
        s = math.sqrt(sum((v - m) ** 2 for v in r) / len(r)) or 1e-9
        return [(v - m) / s for v in r], m / s
    S = {s: standard(r) for s, r in R.items()}
    core = [S[s] for s in list(R)[:CORE]]
    F, edge = factors([z for z, _ in core])
    t = len(core[0][0])
    # each common movement as something you could hold: daily return with its average included
    held = [[a * math.sqrt(lam * t) + sum(dot(z, u) / math.sqrt(lam * t) * m for z, m in core) for a in u] for lam, u in F]
    lead = F[0][1]
    def rest(z, u):
        p = dot(z, u)
        q = [a - p * b for a, b in zip(z, u)]
        size = math.sqrt(dot(q, q)) or 1
        return [a / size for a in q]
    near = {s: rest(S[s][0], lead) for s in list(R)[:NEAR]}
    out = {}
    for s, r in want.items():
        zz, m = S[s] if s in S else standard(r)
        raw = [a + m for a in zz]
        left = raw[:]
        for (lam, u), h in zip(F, held):
            b = dot(zz, u) / math.sqrt(lam * t)
            left = [a - b * c for a, c in zip(left, h)]
        mm = sum(left) / t
        sd = math.sqrt(sum((a - mm) ** 2 for a in left) / t) or 1
        me = rest(zz, lead)
        kin = sorted(((dot(me, q), k) for k, q in near.items() if k != s), reverse=True)[:20]
        out[s] = dict(clean=sum(left[-60:]) / sd, herd=-F[0][0] / len(core), fire=sum(k in hot for _, k in kin), plain=sum(raw[-60:]),
                      n=len(F), kin=[k for _, k in kin])
    return day, out


# ------------------------------------------------ ideas that learn from trades already closed

def learners(rows):
    """advisers, lately and onebit. Goes through the setups in order of time and only learns from trades that were closed the day before."""
    rows = sorted(rows, key=lambda q: (q["d"], q["s"]))
    closed = sorted((q for q in rows if q["kind"] != "random"), key=lambda q: q["end"])
    n, past, k = len(rows[0]["f"]), [], 0
    clip = lambda r: max(-1.5, min(5, r))
    gain, count = [0.0] * (2 * n), 0
    med = low = high = None
    day = None
    for q in rows:
        if q["d"] != day:
            day = q["d"]
            while k < len(closed) and closed[k]["end"] < day:
                c = closed[k]
                if med:
                    side = [c["f"][j] >= med[j] for j in range(n)]
                    v = (clip(c["r"]) + 1.5) / 6.5
                    for j in range(n):
                        gain[j if side[j] else n + j] += v
                        gain[n + j if side[j] else j] += avg       # an adviser that stays out gets the average result so far
                    count += 1
                past.append(c)
                k += 1
            if len(past) >= 100:
                med = [sorted(c["f"][j] for c in past)[len(past) // 2] for j in range(n)]
                a = sorted(c["f"][11] for c in past)
                low, high = a[len(a) // 3], a[2 * len(a) // 3]
                avg = sum((clip(c["r"]) + 1.5) / 6.5 for c in past) / len(past)
            if len(past) >= 300:
                def side_gap(j):
                    a, b = [clip(c["r"]) for c in past if c["f"][j] >= med[j]], [clip(c["r"]) for c in past if c["f"][j] < med[j]]
                    return sum(a) / max(1, len(a)) - sum(b) / max(1, len(b))
                gaps = [side_gap(j) for j in range(n)]
                best = max(range(n), key=lambda j: abs(gaps[j]))
        if count >= 200:
            eta, top = math.sqrt(8 * math.log(2 * n) / count), max(gain)
            w = [math.exp(eta * (g - top)) for g in gain]
            side = [q["f"][j] >= med[j] for j in range(n)]
            q["advisers"] = sum(w[j if side[j] else n + j] for j in range(n)) / sum(w)
        if len(past) >= 300:
            q["onebit"] = float((q["f"][best] >= med[best]) == (gaps[best] > 0))
            q["bit"] = best
            wild = lambda f: (f[11] > low) + (f[11] > high)
            since = (date(day) - dt.timedelta(days=60)).isoformat()
            same = [clip(c["r"]) for c in past if c["end"] >= since and wild(c["f"]) == wild(q["f"]) and (c["kind"] == q["kind"] or q["kind"] == "random")]
            q["lately"] = sum(same) / (len(same) + 20)
    return rows


# ------------------------------------------------ the test

def split(rows, idea, limit=None):
    """(best third, rest, limit) as (day, result) pairs. Setups where the idea could not be measured are left out."""
    v = [(q[idea], q["d"], q["r"]) for q in rows if q.get(idea) is not None]
    if not v:
        return [], [], None
    if limit is None:
        s = sorted(a for a, _, _ in v)
        limit = 1.0 if idea == "onebit" else max(1, s[len(s) * 2 // 3]) if idea == "fire" else s[len(s) * 2 // 3]
    up = [(d, r) for a, d, r in v if (a >= limit if idea in ("onebit", "fire") else a > limit)]
    ids = [(d, r) for a, d, r in v if not (a >= limit if idea in ("onebit", "fire") else a > limit)]
    return up, ids, limit


def build(lo, hi, data, days, stock=stock, market=market, learn=learners):
    """All setups between two days with every idea filled in. test_math2.py sends in its own measurements."""
    got = trainer.pool_map(stock, [(s, b, lo, hi) for s, b in data.items()])
    rows, spikes = [q for _, r, _ in got for q in r], {s: set(p) for s, _, p in got}
    rows.sort(key=lambda q: (q["d"], q["s"]))
    traded = {b[0] for b in max(data.values(), key=len)}
    days = [d for d in days if d in traded]                 # holidays are stored as empty days
    at = {d: k for k, d in enumerate(days)}
    close, money = {}, {}
    for s, b in data.items():
        c, v = [None] * len(days), [0.0] * len(days)
        for q in b:
            if q[0] in at:
                c[at[q[0]]], v[at[q[0]]] = q[4], q[4] * q[5]
        close[s], money[s] = c, v
    def returns(s, k, t):
        c = close[s][k - t:k + 1]
        if c[0] is None or c[-1] is None or sum(v is None for v in c) > 3:
            return None
        out, last = [], c[0]
        for v in c[1:]:
            out.append(max(-.5, min(.5, math.log(v / last))) if v else 0.0)
            last = v or last
        return out
    def jobs():
        for d in sorted({q["d"] for q in rows}):
            k = at[d]
            t = min(WINDOW, k)
            rank = sorted(money, key=lambda s: -sum(money[s][k - t:k + 1]))[:NEAR + 300]
            R = {}
            for s in rank:
                r = returns(s, k, t)
                if r and len(set(r)) > t // 2:
                    R[s] = r
                if len(R) == NEAR:
                    break
            want = {q["s"]: R.get(q["s"]) or returns(q["s"], k, t) for q in rows if q["d"] == d}
            hot = {s for s in R if any(x in spikes.get(s, ()) for x in days[k - 9:k + 1])}
            yield d, R, {s: r for s, r in want.items() if r}, hot
    with mp.Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
        M = dict(pool.imap_unordered(market, jobs(), 1))
    for q in rows:
        q.update(M.get(q["d"], {}).get(q["s"], {}))
    return learn(rows)


def shuffled(rows, seed):
    """The same setups with the results dealt out again at random within each week: nothing left to find."""
    rnd, week = random.Random(seed), {}
    for q in rows:
        week.setdefault(date(q["d"]).isocalendar()[:2], []).append(q)
    out = []
    for v in week.values():
        r = [q["r"] for q in v]
        rnd.shuffle(r)
        out += [dict(q, r=a) for q, a in zip(v, r)]
    return out


def main():
    data, _, days = trainer.prices()
    cut = trainer.split(days)
    traded = {b[0] for b in max(data.values(), key=len)}
    days = [d for d in days if d in traded]
    hi = days[bisect.bisect_left(days, cut) - trainer.AHEAD - 1]
    old = {s: [b for b in q if b[0] < cut] for s, q in data.items()}        # the newer months are not even loaded into the test
    rows = build(days[90], hi, {s: b for s, b in old.items() if len(b) > 75}, [d for d in days if d < cut])
    main_, rand, need = [q for q in rows if q["kind"] != "random"], [q for q in rows if q["kind"] == "random"], bar(len(IDEAS))
    assert max(q["end"] for q in rows) < cut
    print(f"{len(main_)} past setups, {main_[0]['d']} to {main_[-1]['d']}. All results are known before {cut}. Ten ideas, so z {need:.1f} is needed.")
    passed = []
    for idea in IDEAS:
        a, b, limit = split(main_, idea)
        g, ok = z(a, b), False
        ok = g >= need and mean(a) > 0
        ra, rb, _ = split(rand, idea)
        print(f"\n{idea.upper()}\n{line('best third', a)}\n{line('the rest', b)}")
        print(f"      gap {mean(a) - mean(b):+.2f}R, z {g:+.1f}. Best third against zero: z {spread(a)[0] / spread(a)[1]:+.1f}. {'PASSED' if ok else 'NOT PASSED'}"
              + "   by kind: " + ", ".join(f"{k} {mean(p) - mean(q):+.2f}R (z {z(p, q):+.1f})" for k in ("pullback", "tight", "near")
                                           for p, q in [split([r for r in main_ if r["kind"] == k], idea, limit)[:2]] if len(p) > 20 and len(q) > 20)
              + f"   random days: {mean(ra):+.2f}R against {mean(rb):+.2f}R, z {z(ra, rb):+.1f}")
        if ok:
            passed.append((idea, limit))
    a, b, _ = split(main_, "plain")
    print(f"\nFor comparison, plain 60-day strength without the cleaning: best third {mean(a):+.2f}R, the rest {mean(b):+.2f}R, z {z(a, b):+.1f}")
    print("common movements above the noise edge: " + ", ".join(f"{n}: {sum(q.get('n') == n for q in main_)}" for n in sorted({q.get("n") for q in main_ if q.get("n")})))
    print("the one bit used: " + ", ".join(f"{trainer.FEATURES[j]} {sum(q.get('bit') == j for q in main_)}" for j in sorted({q["bit"] for q in main_ if "bit" in q})))

    print("\nCHECK OF THE TEST")
    hits = {i: 0 for i in IDEAS}
    fixed = [i for i in IDEAS if i not in ("advisers", "lately", "onebit")]
    for seed in range(200):
        s = shuffled(main_, seed)
        for i in fixed:
            a, b, _ = split(s, i)
            hits[i] += z(a, b) >= need
    print("  results dealt out at random, false passes in 200 rounds: " + ", ".join(f"{i} {hits[i]}" for i in fixed))
    n = 0
    for seed in range(20):
        s = learners([{k: v for k, v in q.items() if k not in ("advisers", "lately", "onebit", "bit")} for q in shuffled(main_, seed)])
        n += sum(z(*split(s, i)[:2]) >= need for i in ("advisers", "lately", "onebit"))
    print(f"  the three that learn, 60 rounds: {n}")
    for size in (.2, .3, .4, .5):
        _, _, lim = split(main_, "clean")
        s = [dict(q, r=q["r"] + (size if (q.get("clean") or -99) > lim else 0)) for q in main_]
        base = z(*split(main_, "clean")[:2])
        print(f"  a gap of {size:.1f}R added on purpose moves z by {z(*split(s, 'clean')[:2]) - base:+.1f}")
    if not passed:
        print("\nNothing passed, so the newer months were not looked at.")
        return
    new = build(cut, days[-trainer.AHEAD - 1], data, days)
    new = [q for q in learners(rows + new) if q["kind"] != "random" and q["d"] >= cut]      # the learners keep what they learned before
    for idea, limit in passed:
        a, b, _ = split(new, idea, limit)
        g = z(a, b)
        ok = g >= bar(len(passed)) and mean(a) > 0
        print(f"\nNEWER MONTHS, {idea}\n{line('best third', a)}\n{line('the rest', b)}\n      z {g:+.1f}. {'PASSED' if ok else 'NOT PASSED'}")
        with open(LOG, "a") as f:
            f.write(f"{idea}, {cut} to {days[-1]}, best {mean(a):+.3f} rest {mean(b):+.3f} z {g:+.2f} {'passed' if ok else 'not passed'}\n")


if __name__ == "__main__":
    main()
