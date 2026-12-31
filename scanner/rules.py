"""The two patterns, in one place. Used by both the daily scan and the test on past upswings.
Bars are lists of [date, open, high, low, close, volume], oldest first. No rule looks at later days."""
import datetime, functools, json, math, os

os_dir = os.path.dirname(os.path.abspath(__file__))

A = dict(volMult=3.0, volLen=50, minGain=4.0, minAdr=1.0, maxExt=6.0, closePos=0.5, lookHigh=20,
         maxAge=40, minAge=2, nearADR=0.5, dry=1.0, above50=True)
A_LOW = dict(A, above50=False, lookHigh=10)     # same pattern, but the spike may come far down in a downtrend
B = dict(baseLen=30, tightLen=4, tightMax=0.33, vcpVol=30, dryLen=3, dryMax=0.7, nearTop=2.0, vcpMult=1.5)
COST = 0.25      # percent, each way
STOP_LOOK = 3    # stop = lowest low of the last 3 days ...
MIN_STOP = 0.5   # ... but at least half a normal daily range below the entry
CAP = 20         # in averages no single trade counts for more than 20R, or one freak stock decides everything


def ema(x, n):
    a, e, o = 2 / (n + 1), None, []
    for v in x:
        e = v if e is None else a * v + (1 - a) * e
        o.append(e)
    return o


def sma(x, n):
    o, t = [], 0
    for i, v in enumerate(x):
        t += v
        if i >= n:
            t -= x[i - n]
        o.append(t / n if i >= n - 1 else None)
    return o


INDEX = os.path.join(os_dir, "results", "index_close.json")     # S&P 500, as the closing prices of the SPY fund


@functools.lru_cache(None)
def index_close():
    return json.load(open(INDEX)) if os.path.exists(INDEX) else {}


def save_index(bars):
    """Call after new prices are in. The file is what lets several processes share it."""
    with open(INDEX + ".tmp", "w") as f:
        json.dump({b[0]: b[4] for b in bars}, f)
    os.replace(INDEX + ".tmp", INDEX)
    index_close.cache_clear()


class Chart:
    @functools.cached_property
    def rs(self):
        """RS line: the price divided by the S&P 500. Rising = stronger than the market. On days when only one of the
        two markets was open, the last known index price is used. None without index prices."""
        idx, last, out = index_close(), None, []
        if not idx:
            return None
        early = [d for d in idx if d <= self.D[0]]
        last = idx[max(early)] if early else idx[min(idx)]
        for d, c in zip(self.D, self.C):
            last = idx.get(d, last)
            out.append(c / last)
        return out

    def rs_high(self, i):
        """The RS line is at its highest in a year, or in all the days there are, but at least 60."""
        return bool(self.rs) and i >= 60 and self.rs[i] >= max(self.rs[max(0, i - 251):i + 1])

    def rs_low(self, i):
        """The same for a new one-year low: weaker against the market than at any time in a year."""
        return bool(self.rs) and i >= 60 and self.rs[i] <= min(self.rs[max(0, i - 251):i + 1])

    def older(self, a, rs100, f=1, base=None):
        """The weeks before bar a, for the weekly chart. The page puts together the later weeks itself. f and base scale
        prices and volume like the daily bars, rs100 is the RS value that counts as 100."""
        out, week = dict(d=[], o=[], h=[], l=[], c=[], v=[], rs=[]), None
        num = (lambda v: round(v, 2 if v >= 1 else 4)) if f == 1 else (lambda v: float(f"{v * f:.4g}"))
        for i in range(a):
            k = datetime.date.fromisoformat(self.D[i]).isocalendar()[:2]
            if k != week:
                week = k
                for q, v in zip("ohlcv", (self.O[i], self.H[i], self.L[i], self.C[i], 0)):
                    out[q].append(v)
                out["d"].append(""), out["rs"].append(0)
            out["h"][-1], out["l"][-1] = max(out["h"][-1], self.H[i]), min(out["l"][-1], self.L[i])
            out["c"][-1], out["d"][-1], out["v"][-1] = self.C[i], self.D[i], out["v"][-1] + self.V[i]
            out["rs"][-1] = float(f"{100 * self.rs[i] / rs100:.5g}") if self.rs else 0
        for q in "ohlc":
            out[q] = [num(v) for v in out[q]]
        out["v"] = [float(f"{v / base:.3g}") if base else int(v) for v in out["v"]]
        return out

    def strong(self, a, e, i):
        """RS line for bars a to e with bar i as 100, and the bars where it was at a new one-year high (rh) or low (rl)."""
        if not self.rs:
            return {}
        return dict(rs=[float(f"{100 * v / self.rs[i]:.5g}") for v in self.rs[a:e]], rh=[j - a for j in range(a, e) if self.rs_high(j)],
                    rl=[j - a for j in range(a, e) if self.rs_low(j)])

    def rs_lead(self, i):
        """The RS line is at a new high before the price is."""
        return self.rs_high(i) and self.C[i] < max(self.C[max(0, i - 251):i])

    def __init__(self, bars):
        self.D, self.O, self.H, self.L, self.C, self.V = map(list, zip(*bars))
        self.N = len(bars)
        C, V = self.C, self.V
        self.e10, self.e21, self.m50, self.m200 = ema(C, 10), ema(C, 21), sma(C, 50), sma(C, 200)
        self.m150 = sma(C, 150)
        self.v50, self.v30, self.v3 = sma(V, 50), sma(V, 30), sma(V, 3)
        self.adr = sma([(h / l - 1) * 100 for h, l in zip(self.H, self.L)], 20)
        self.dollars = sma([c * v for c, v in zip(C, V)], 20)
        self.r5 = sma([(h / l - 1) * 100 for h, l in zip(self.H, self.L)], 5)

    def frozen(self, i):
        """Price jumped at least 15% in a day during the last 60 days and has hardly moved since.
        Typical of a takeover bid: it looks perfectly tight, but there is nothing left to break out."""
        return self.r5[i] < 1 and any(self.C[j] >= 1.15 * self.C[j - 1] for j in range(max(1, i - 60), i + 1))


CHECKLIST = ["above its 150-day and 200-day averages", "150-day average above the 200-day", "200-day average rising for a month",
             "50-day average above the 150-day and 200-day", "above its 50-day average", "at least 30% above its 52-week low",
             "within 25% of its 52-week high", "stronger than 70% of all stocks over the past year"]


def strength(x, i):
    """How much the stock has risen over the past year, with the last three months counted double. Compared between stocks."""
    if i < 252:
        return None
    c = x.C
    return 2 * c[i] / c[i - 63] + c[i] / c[i - 126] + c[i] / c[i - 189] + c[i] / c[i - 252]


def checklist(x, i, need):
    """Minervini's trend checklist, one answer per line of CHECKLIST. need = the strength that beats 70% of all
    stocks that day. None without a full year of prices. An answer is None when it could not be checked."""
    if i < 252:
        return None
    c, a, b, d = x.C[i], x.m50[i], x.m150[i], x.m200[i]
    return [c > b and c > d, b > d, d > x.m200[i - 22], a > b and a > d, c > a,
            c >= 1.3 * min(x.L[i - 251:i + 1]), c >= 0.75 * max(x.H[i - 251:i + 1]),
            None if need is None else strength(x, i) >= need]


def pattern_a(x, p=A):
    """Stage per day (NEW, WAITING, PULLBACK, TRIGGER or empty) and the day index of the volume spike."""
    H, L, C, V, adr, m50, av = x.H, x.L, x.C, x.V, x.adr, x.m50, x.v50
    stage, start = [""] * x.N, [None] * x.N
    live = primed = False
    sb = sl = None
    for i in range(51, x.N):
        spike = False
        if av[i - 1] and V[i] >= p["volMult"] * av[i - 1]:
            g = (C[i] / C[i - 1] - 1) * 100
            bottom = min(L[i], C[i - 1]) if p.get("gap") else L[i]    # gap: the jump at the open counts as part of the day
            spike = (g >= p["minGain"] and g >= p["minAdr"] * adr[i - 1]
                     and C[i] >= bottom + (H[i] - bottom) * p["closePos"]
                     and (C[i] > m50[i] or not p["above50"])
                     and C[i] > max(C[i - p["lookHigh"]:i])
                     and (C[i - 1] / m50[i - 1] - 1) * 100 <= p["maxExt"] * adr[i - 1])
        if live and (C[i] < sl or i - sb > p["maxAge"]):
            live = primed = False
        if spike and not live:
            live, primed, sb, sl = True, False, i, L[i]
        if not live:
            continue
        age = i - sb
        setup = (age >= p["minAge"] and L[i] <= x.e10[i] * (1 + p["nearADR"] * adr[i] / 100)
                 and C[i] >= x.e21[i] and V[i] < av[i] * p["dry"])
        trig = primed and C[i] > H[i - 1]
        stage[i] = "TRIGGER" if trig else "PULLBACK" if setup else "NEW" if age < p["minAge"] else "WAITING"
        start[i] = sb
        primed = setup or (primed and not trig)
    return stage, start


def snort(x, i, mult=3.0):
    """Bullsnort, the volume spike by itself: at least 3x normal volume, up at least 4% and one normal daily
    range, a close in the upper half of the day and the highest close in 10 days. True even below the 50-day."""
    if i < 51 or not x.v50[i - 1] or x.V[i] < mult * x.v50[i - 1]:
        return False
    g = (x.C[i] / x.C[i - 1] - 1) * 100
    return (g >= max(4, x.adr[i - 1]) and x.C[i] >= (x.H[i] + x.L[i]) / 2 and x.C[i] > max(x.C[i - 10:i]))


def pattern_b(x, p=B):
    """Stage per day: READY (tight and dry) or BREAKOUT the day after."""
    H, L, C, V, adr, m50, m200, av, dry = x.H, x.L, x.C, x.V, x.adr, x.m50, x.m200, x.v30, x.v3
    stage, was, n, t = [""] * x.N, False, p["baseLen"], p["tightLen"]
    for i in range(70, x.N):
        go = was and C[i] > max(C[i - n:i]) and V[i] >= p["vcpMult"] * av[i - 1]
        ready = False
        if dry[i] <= p["dryMax"] * av[i] and C[i] > m50[i] > m50[i - 20] and (m200[i] is None or C[i] > m200[i]):
            bh, bl = max(H[i - n + 1:i + 1]), min(L[i - n + 1:i + 1])
            th, tl = max(H[i - t + 1:i + 1]), min(L[i - t + 1:i + 1])
            ready = (bh > bl and math.log(th / tl) <= p["tightMax"] * math.log(bh / bl)
                     and C[i] >= max(C[i - n + 1:i + 1]) * (1 - p["nearTop"] * adr[i] / 100)
                     and not x.frozen(i))
        stage[i] = "BREAKOUT" if go else "READY" if ready else ""
        was = ready
    return stage


HOLD = 5         # a trigger stays usable for this many trading days, as long as the setup holds


def stop_at(x, i, entry=None):
    """The stop of a trade bought on day i."""
    entry = entry or x.C[i]
    return min(min(x.L[max(0, i - STOP_LOOK + 1):i + 1]), entry * (1 - MIN_STOP * x.adr[i] / 100))


def usable(x, a, b, k):
    """The newest trigger of the last HOLD days that still holds on day k: (day index, trigger price, pattern) or None.
    It holds when the stop was not touched, no day closed below the 21 EMA and the price is still above the trigger."""
    for j in range(k, max(70, k - HOLD) - 1, -1):
        if a[j] == "TRIGGER" or b[j] == "BREAKOUT":
            level = x.H[j - 1] if a[j] == "TRIGGER" else max(x.C[j - B["baseLen"]:j])
            if (x.C[k] > level and min(x.L[j + 1:k + 1], default=x.C[k]) > stop_at(x, j)
                    and all(x.C[q] >= x.e21[q] for q in range(j, k + 1))):
                return j, level, "Pullback" if a[j] == "TRIGGER" else "Tight and dry"
            return None
    return None


def trade(x, i):
    """Buy at the close of day i. Sell at the stop, or at the first close below the 21 EMA.
    Returns (result in R after costs, exit day, still open). R = the amount risked down to the stop."""
    entry = x.C[i]
    stop = min(min(x.L[max(0, i - STOP_LOOK + 1):i + 1]), entry * (1 - MIN_STOP * x.adr[i] / 100))
    out, j, still = x.C[-1], x.N - 1, True
    for j in range(i + 1, x.N):
        if x.L[j] <= stop:
            out, still = min(x.O[j], stop), False
            break
        if x.C[j] < x.e21[j]:
            out, still = x.C[j], False
            break
    return (out * (1 - COST / 100) - entry * (1 + COST / 100)) / (entry - stop), j, still
