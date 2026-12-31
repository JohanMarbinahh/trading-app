"""Measurements for the third round of ideas (test_math3.py): one number per setup, known at the close of the decision day."""
import bisect, collections, math, statistics

N01 = statistics.NormalDist()


def pieces(y, noise, cost=3.0, least=5):
    """Cut a series into flat pieces in the cheapest way (exact, by dynamic programming). Every extra piece costs
    cost * noise * ln(days), so a new piece must explain more than chance does. Returns where the last piece starts."""
    n = len(y)
    a, b = [0.0], [0.0]
    for v in y:
        a.append(a[-1] + v)
        b.append(b[-1] + v * v)
    pay, best, frm = cost * noise * math.log(n), [0.0] + [math.inf] * n, [0] * (n + 1)
    for j in range(least, n + 1):
        for i in range(0, j - least + 1):
            if best[i] < math.inf:
                c = best[i] + pay + b[j] - b[i] - (a[j] - a[i]) ** 2 / (j - i)
                if c < best[j]:
                    best[j], frm[j] = c, i
    return frm[n]


def base(x, i, n=120):
    """How much quieter the present base is than a random walk of the same length. A walk of L days with daily noise s
    spreads by about s*s*(L*L-1)/(6*L); the last flat piece is compared with that. Higher = tighter than chance."""
    n = min(n, i)
    y = [math.log(c) for c in x.C[i - n + 1:i + 1]]
    d = [q - p for p, q in zip(y, y[1:])]
    s = statistics.median(abs(v) for v in d) / .6745                        # the median is not fooled by the spike itself
    if s <= 0:
        return None
    k = pieces(y, s * s)
    last = y[k:]
    m, L = sum(last) / len(last), len(last)
    var = sum((v - m) ** 2 for v in last) / L
    return math.log(s * s * (L * L - 1) / (6 * L) / max(var, 1e-9))


class Heat:
    """Volume spikes among similar stocks against what chance gives when the number of spikes per stock and per day is
    kept (the fair shuffle of entries 1434 and 1342). The formula was checked against 40 real shuffles per day."""
    def __init__(self, spikes, days, window=120, last=10):
        self.sp, self.days, self.at, self.w, self.last = spikes, days, {d: k for k, d in enumerate(days)}, window, last
        self.per = collections.Counter(d for v in spikes.values() for d in v)
        self.total = [0]
        for d in days:
            self.total.append(self.total[-1] + self.per[d])

    def __call__(self, kin, day):
        k = self.at[day]
        a, b = max(0, k - self.w + 1), max(0, k - self.last + 1)
        T, win = self.total[k + 1] - self.total[a], self.days[b:k + 1]
        if not kin or T < 50:
            return None
        lo, near, real, mean, var = self.days[a], self.days[b], 0, 0.0, 0.0
        for s in kin:
            v = self.sp.get(s, [])
            r = bisect.bisect_right(v, day) - bisect.bisect_left(v, lo)
            real += bisect.bisect_right(v, day) - bisect.bisect_left(v, near)
            for d in win:
                p = min(1.0, r * self.per[d] / T)
                mean += p
                var += p * (1 - p)
        return (real - mean) / math.sqrt(var + .25)                         # .25: half a spike of slack, so nothing divides by zero


def giveback(x, i):
    tr = [max(x.H[j], x.C[j - 1]) - min(x.L[j], x.C[j - 1]) for j in range(i - 13, i + 1)]
    return (max(x.C[i - 19:i + 1]) - x.C[i]) / (sum(tr) / 14 or 1)


def dryness(x, i):
    return (sum(x.V[i - 2:i + 1]) / 3) / (sum(x.V[i - 49:i + 1]) / 50 or 1)


def merge(rows, one="give", two="dry", name="merge", sign=1):
    """Entry 102: the neutral way to join two rankings, for setups with d and kind. Lower is better for sign 1, higher for -1."""
    import datetime
    day = datetime.date.fromisoformat
    seen = collections.defaultdict(list)
    for q in sorted((q for q in rows if q.get(one) is not None and q.get(two) is not None), key=lambda q: (q["d"], q["s"])):
        g = seen[q["kind"]]
        g.append(q)
        while (day(q["d"]) - day(g[0]["d"])).days > 365:
            g.pop(0)
        if len(g) >= 100:
            pct = lambda key: (sum(sign * p[key] > sign * q[key] for p in g) + .5 * sum(p[key] == q[key] for p in g)) / len(g)
            q[name] = (N01.inv_cdf(pct(one)) + N01.inv_cdf(pct(two))) / math.sqrt(2)


def lows(x, i, n=60):
    """Entry 1344: are the last three swing lows rising? A swing low is the lowest close of the five days around it, so it
    is known two days later. Chance alone says yes in 25% of random charts. 1 = yes, 0 = no, None = fewer than three lows."""
    c, turn = x.C[i - n + 1:i + 1], []
    for j in range(2, n - 2):
        five = c[j - 2:j + 3]
        kind = "low" if c[j] == min(five) else "high" if c[j] == max(five) else None
        if kind and turn and turn[-1][0] == kind:
            better = c[j] < turn[-1][1] if kind == "low" else c[j] > turn[-1][1]
            if better:
                turn[-1] = (kind, c[j])
        elif kind:
            turn.append((kind, c[j]))
    v = [p for k, p in turn if k == "low"][-3:]
    return None if len(v) < 3 else float(v[0] < v[1] < v[2])


def student(p, df):
    """The limit that Student's distribution with df degrees of freedom stays below with chance p (p above one half)."""
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(df * math.pi)
    f = lambda t: c * (1 + t * t / df) ** (-(df + 1) / 2)
    area, t, h = .5, 0.0, .0005
    while area < p:
        area += h * f(t + h / 2)
        t += h
    return t


def blocks(a, b, cap, weeks=3):
    """The same comparison counted in blocks of three weeks, because calm and wild markets last longer than a week.
    a, b: (day, result) of the picked setups and the rest. Returns mean / standard error over the blocks, and how many."""
    import datetime
    week = lambda d: datetime.date.fromisoformat(d).toordinal() // 7
    first, by = min(week(d) for d, _ in a + b), {}
    for k, t in enumerate((a, b)):
        for d, r in t:
            by.setdefault((week(d) - first) // weeks, ([], []))[k].append(min(r, cap))
    v = [sum(p) / len(p) - sum(q) / len(q) for p, q in by.values() if p and q]
    m = sum(v) / len(v)
    s = math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1) / len(v))
    return m / s, len(v)


def sure(gap, z, need):
    """How much of a measured difference is left after allowing for luck and for every idea tried."""
    return gap * (z - need) / z if z > need else 0.0


def dryup(x, i, n=120):
    """How far the present quiet stretch of volume lies below the time before it, counted in chance units. The stretch is
    found by the same exact cutting as the base. 0 = volume has not settled on a new level."""
    n = min(n, i)
    y = [math.log(1 + v) for v in x.V[i - n + 1:i + 1]]
    s = statistics.median(abs(q - p) for p, q in zip(y, y[1:])) / .6745 / math.sqrt(2)
    if s <= 0:
        return None
    k = pieces(y, s * s)
    return (sum(y[:k]) / k - sum(y[k:]) / (n - k)) / (s * math.sqrt(1 / k + 1 / (n - k))) if k else 0.0


def quietfall(x, i, n=30):
    """Do rises come on heavy volume and falls on light volume? The same moves and the same volumes are thought of as dealt
    out again at random (entry 1434's fair shuffle); this is how far the real pairing lies from that, in chance units."""
    a = [(x.C[j] / x.C[j - 1] - 1) * 100 / max(x.adr[j] or x.adr[i], .2) for j in range(i - n + 1, i + 1)]
    b = [math.log((1 + x.V[j]) / (1 + (x.v50[j - 1] or x.v50[i]))) for j in range(i - n + 1, i + 1)]
    ma, mb = sum(a) / n, sum(b) / n
    d = math.sqrt(sum((p - ma) ** 2 for p in a) * sum((q - mb) ** 2 for q in b))
    return sum((p - ma) * (q - mb) for p, q in zip(a, b)) / d * math.sqrt(n - 1) if d else None
