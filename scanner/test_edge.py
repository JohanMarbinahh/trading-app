#!/usr/bin/env python3
"""Does any of the borrowed maths say something about stocks in general?   python3 scanner/test_edge.py [cache file]

The setup tests have few trades and wild results, so only a big edge can show. Here every liquid stock is measured every
Wednesday (the ones the scanner could trade: enough money and movement, above the 21-day average), and the question is simpler: do stocks that score high do better than the other
stocks over the next ten trading days? Bought at the next open, compared with all others on the same day.
Written down before the first run. Older months only.

  measures   everything from rounds one to three that can be computed for any stock, plus seven new ones from the full papers:
             straight  net move / distance walked, 40 days (a path without retraced detours, entry 1214)
             triple    product of the signs of three days in a row, 120 days (Chowla's triples, entry 164)
             records   new closing highs in 60 days against a random walk (entry 1344)
             fresh     how recently the 60-day high was set (the same zigzag laws)
             touch     closes near the top of the last 20 days, beyond what a narrow range forces (entry 1399)
             kinlead   what the 20 most similar stocks did in the last 10 days minus what this one did (Kuramoto, percolation)
             tail      biggest up day of 20 in normal days (entry 416: does a burst have more to give?)
  known      five things that are no news: 60-day strength, 5-day move, daily range, money traded, distance from the high.
             A measure only counts for what it says beyond these five
  passes     rank correlation with the coming ten days, after the five are taken out: both z (weeks, overlap allowed for) and
             the same in blocks of three weeks must beat the two-sided limit for ALL ideas ever tried. Either direction counts
  newer      only for a measure that passes, once, and logged
"""
import bisect, datetime, math, os, pickle, random, statistics, sys, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import math3, rules, trainer
import test_math as one, test_math2 as two, test_math3 as three
from rules import Chart

AHEAD, SHARE = 10, 100
KNOWN = ["mom60", "move5", "range", "money", "high"]
MEASURES = ["squeeze", "blowup", "waves", "spacing", "supply", "staircase", "lead", "radar", "surprise", "echo", "tipping",
            "base", "dryup", "quietfall", "lows", "vcp", "heat", "fire", "clean",
            "straight", "triple", "records", "fresh", "touch", "kinlead", "tail"]
TRIED = three.TRIED + len(MEASURES)
N01 = statistics.NormalDist()
dot = one.dot


def extra(x, i):
    C, r = x.C, max(x.adr[i], .2) / 100
    d = [math.log(C[j] / C[j - 1]) for j in range(i - 59, i + 1)]
    s = [(C[j] > C[j - 1]) - (C[j] < C[j - 1]) for j in range(max(1, i - 119), i + 1)]
    c60, c20 = C[i - 59:i + 1], C[i - 19:i + 1]
    top, rec = c60[0], 0
    for c in c60[1:]:
        if c > top:
            top, rec = c, rec + 1
    hi, lo = max(c20), min(c20)
    levels = max(1.0, math.log(hi / lo) / (r / 2))                          # half a normal day counts as one price level
    return dict(straight=math.log(C[i] / C[i - 40]) / (sum(map(abs, d[-40:])) or 1), triple=sum(map(lambda a, b, c: a * b * c, s, s[1:], s[2:])) / len(s),
                records=rec, fresh=-(59 - max(range(60), key=c60.__getitem__)), touch=sum(math.log(hi / c) < r / 2 for c in c20) - 20 / levels,
                tail=max(d[-20:]) / r, mom60=math.log(C[i - 5] / C[i - 60]), move5=math.log(C[i] / C[i - 5]), range=math.log(r),
                money=math.log(1 + x.v50[i] * C[i]), high=math.log(C[i] / max(C[max(0, i - 251):i + 1])), move10=math.log(C[i] / C[i - 10]))


def stock(job):
    sym, bars, lo, hi = job
    x = Chart(bars)
    if x.N < 75:
        return None
    rows = []
    if zlib.crc32(sym.encode()) % 100 < SHARE:
        for i in range(72, x.N - 1):
            if lo <= x.D[i] <= hi and datetime.date.fromisoformat(x.D[i]).weekday() == 2 and trainer.ok(x, i):
                j = min(i + AHEAD, x.N - 1)
                rows.append(dict(s=sym, d=x.D[i], y=math.log(x.C[j] / x.O[i + 1]), end=x.D[j], squeeze=one.squeeze(x, i), blowup=one.blowup(x, i),
                                 waves=one.waves(x, i), spacing=one.spacing(x, i), supply=two.supply(x, i), staircase=two.staircase(x, i),
                                 lead=two.lead(x, i), radar=two.radar(x, i), surprise=two.surprise(x, i), echo=two.echo(x, i), tipping=two.tipping(x, i),
                                 base=math3.base(x, i), dryup=math3.dryup(x, i), quietfall=math3.quietfall(x, i), lows=math3.lows(x, i), **extra(x, i)))
    return sym, rows, [x.D[i] for i in range(51, x.N) if rules.snort(x, i)]


def really(rows, data):
    """Only stocks that cost at least $2 on that day. Stored prices are corrected for later splits, so a 30-cent stock that was
    merged 20 to 1 afterwards looks like a $6 stock. Such stocks are often future losers, and counting them would be peeking."""
    import json, massive_prices
    by, out = {}, []
    for s, day, old, new in json.load(open(os.path.join(massive_prices.STORE, "splits.json"))):
        if old and new:
            by.setdefault(s, []).append((day, old / new))
    last, close = max(b[-1][0] for b in data.values()), {}
    for q in rows:
        if q["s"] not in close:
            close[q["s"]] = {b[0]: b[4] for b in data[q["s"]]}
        q["real"] = close[q["s"]][q["d"]]
        for day, k in by.get(q["s"], []):
            if q["d"] < day <= LAST(last):
                q["real"] /= k
        if q["real"] >= trainer.MIN_PRICE:
            out.append(q)
    return out


def LAST(day):
    import massive_prices
    return max(day, massive_prices.stored_days()[-1])


def build(lo, hi, data, days):
    rows = one.build(lo, hi, data, days, stock, one.market, lambda rows: rows)
    traded = {b[0] for b in max(data.values(), key=len)}
    days = [d for d in days if d in traded]
    heat = math3.Heat(dict(trainer.pool_map(three.spiky, list(data.items()))), days)
    at, last = {d: k for k, d in enumerate(days)}, {s: {b[0]: b[4] for b in q} for s, q in data.items()}
    for q in rows:
        q["heat"] = heat(q.get("kin"), q["d"])
        a, b = days[at[q["d"]] - 10], q["d"]
        v = [math.log(last[k][b] / last[k][a]) for k in q.get("kin", []) if last[k].get(a) and last[k].get(b)]
        q["kinlead"] = sum(v) / len(v) - q["move10"] if len(v) > 9 else None
        q.pop("kin", None)
    return really(rows, data)


def older(cache=None):
    if cache and os.path.exists(cache):
        return pickle.load(open(cache, "rb"))
    data, _, days = trainer.prices()
    cut = trainer.split(days)
    traded = {b[0] for b in max(data.values(), key=len)}
    days = [d for d in days if d in traded]
    hi = days[bisect.bisect_left(days, cut) - AHEAD - 1]
    old = {s: [b for b in q if b[0] < cut] for s, q in data.items()}
    rows = build(days[90], hi, {s: b for s, b in old.items() if len(b) > 75}, [d for d in days if d < cut])
    assert max(q["end"] for q in rows) < cut
    if cache:
        pickle.dump((rows, cut), open(cache, "wb"))
    return rows, cut


def normal(v):
    """Ranks turned into bell-curve scores with average 0 and length 1. Missing values sit in the middle."""
    known = [a for a in v if a is not None]
    mid = statistics.median(known) if known else 0
    r = two_ranks([mid if a is None else a for a in v])
    z = [N01.inv_cdf((a + .5) / len(v)) for a in r]
    m = sum(z) / len(z)
    s = math.sqrt(sum((a - m) ** 2 for a in z)) or 1
    return [(a - m) / s for a in z]


def two_ranks(v):
    o, r, k = sorted(range(len(v)), key=v.__getitem__), [0.0] * len(v), 0
    while k < len(o):
        j = k
        while j + 1 < len(o) and v[o[j + 1]] == v[o[k]]:
            j += 1
        for q in range(k, j + 1):
            r[o[q]] = (j + k) / 2
        k = j + 1
    return r


def one_day(g):
    """For one day: every measure cleaned of the five known things, and the coming return, all as unit vectors."""
    Q = []
    for k in KNOWN:
        v = normal([q[k] for q in g])
        for u in Q:
            p = dot(u, v)
            v = [a - p * b for a, b in zip(v, u)]
        s = math.sqrt(dot(v, v)) or 1
        Q.append([a / s for a in v])
    b, u = normal([q["base"] for q in g]), normal([q["dryup"] for q in g])
    for q, p, r in zip(g, b, u):
        q["vcp"] = p + r
    y, out = normal([q["y"] for q in g]), {}
    for k in MEASURES + KNOWN:
        raw = v = normal([q.get(k) for q in g])
        if k in MEASURES:
            for u in Q:
                p = dot(u, v)
                v = [a - p * c for a, c in zip(v, u)]
            s = math.sqrt(dot(v, v)) or 1
            v = [a / s for a in v]
        out[k] = (v, dot(raw, y))
    return g[0]["d"], y, [math.exp(q["y"]) - 1 for q in g], out


def judge(v):
    """z of the average, with neighbouring weeks allowed to overlap, and the same in blocks of three weeks."""
    n, m = len(v), sum(v) / len(v)
    e = [a - m for a in v]
    var = (dot(e, e) + 2 * sum((1 - h / 3) * dot(e[h:], e[:-h]) for h in (1, 2))) / n
    b = [sum(v[k:k + 3]) / len(v[k:k + 3]) for k in range(0, n, 3)]
    mb = sum(b) / len(b)
    return m, m / math.sqrt(max(var, dot(e, e) / n / 4) / n), mb / math.sqrt(sum((a - mb) ** 2 for a in b) / (len(b) - 1) / len(b)), len(b)


def fake(job):
    """The coming returns dealt out again within each day: how often does anything pass?"""
    seed, D, need, needb = job
    rnd, ic = random.Random(seed), {k: [] for k in MEASURES}
    for _, y, _, out in D:
        y = y[:]
        rnd.shuffle(y)
        for k in MEASURES:
            ic[k].append(dot(out[k][0], y))
    return 1 + sum(abs(z) >= need and abs(b) >= needb for _, z, b, _ in map(judge, ic.values()))


def main():
    rows, cut = older(sys.argv[1] if len(sys.argv) > 1 else None)
    by = {}
    for q in rows:
        by.setdefault(q["d"], []).append(q)
    D = sorted(trainer.pool_map(one_day, [g for g in by.values() if len(g) >= 200]))
    n = len(D)
    need, needb = N01.inv_cdf(1 - .025 / TRIED), math3.student(1 - .025 / TRIED, (n + 2) // 3 - 1)
    print(f"{sum(len(d[1]) for d in D)} measurements, {n} Wednesdays from {D[0][0]} to {D[-1][0]}, about {sum(len(d[1]) for d in D) // n} stocks each time. "
          f"All results known before {cut}.\n{TRIED} ideas in all, so z {need:.2f} and {needb:.2f} in blocks are needed, in either direction.\n")
    print(f"{'measure':<11}{'link with next 10 days':>23}{'z':>7}{'blocks':>8}{'before cleaning':>17}   best fifth against all, 10 days")
    res = []
    for k in MEASURES + KNOWN:
        m, z, b, _ = judge([dot(d[3][k][0], d[1]) for d in D])
        sign, gain = 1 if m > 0 else -1, []
        for _, y, r, out in D:
            o = sorted(range(len(r)), key=lambda j: -sign * out[k][0][j])[:len(r) // 5]
            gain.append(sum(r[j] for j in o) / len(o) - sum(r) / len(r))
        res.append((k in KNOWN, -abs(z), k, m, z, b, sum(d[3][k][1] for d in D) / n, 100 * sum(gain) / n, judge(gain)[1]))
    passed = []
    for known, _, k, m, z, b, raw, g, gz in sorted(res):
        ok = not known and abs(z) >= need and abs(b) >= needb
        print(f"{k:<11}{m:>+23.3f}{z:>+7.1f}{b:>+8.1f}{raw:>+17.3f}   {g:+.2f}% (z {gz:+.1f}){'   PASSED' if ok else '   (known)' if known else ''}")
        if ok:
            passed.append(k)
    bad = sum(v - 1 for v in trainer.pool_map(fake, [(s, D, need, needb) for s in range(60)]))
    print(f"\nCHECK: coming returns dealt out at random, {bad} false passes in 60 rounds of {len(MEASURES)} measures")
    print("PASSED: " + ", ".join(passed) if passed else "Nothing passed, so the newer months were not looked at.")


if __name__ == "__main__":
    main()
