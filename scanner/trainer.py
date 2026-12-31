#!/usr/bin/env python3
"""Chart trainer: turns your yes/no clicks on past charts into a score, and checks if the score is worth money.

  python3 scanner/trainer.py deck              choose the charts for the page (older part of the history only)
  python3 scanner/trainer.py practice          a small warm-up set; these stocks never count in anything else
  python3 scanner/trainer.py full              redraw the existing charts with everything that happened after the decision
  python3 scanner/trainer.py learn VOTES.json  learn from the clicks; add "judge" for the check on unused months

The page shows the whole chart, so you can judge with everything in view. The score only gets what the chart looked like
up to the day of the decision, because that is all there is when it looks for new setups.
What happened afterwards is used in two places only: shown on the page, and to judge the result.
"""
import bisect, collections, hashlib, json, math, multiprocessing as mp, os, random, sys
from types import SimpleNamespace
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import massive_prices as m
import rules
from rules import A, A_LOW, B, Chart, pattern_a, pattern_b, snort, trade

SEEN, AHEAD = 90, 40        # days shown before the decision, days followed after it
MIN_PRICE, MIN_DOLLARS, MIN_ADR = 2, 5e6, 3     # 3 = the stock moves at least 3% on a normal day
WANT = dict(tight=220, pullback=220, near=200, early=140, random=220)     # one batch, about 1,000. There is no cap: "more" adds batches
APART = (90, 30)            # calendar days between two charts of the same stock, and the fallback when charts run short
REPEATS, PER_FILE = 80, 25
MAX_STOP, MAX_ADR, MAX_RUN = 20, 15, 6      # guardrails: a yes beyond these is saved but never learned from
LOOSE_A = dict(A_LOW, volMult=2.0, minGain=3.0, nearADR=1.0, dry=1.3, maxExt=10.0)
LOOSE_B = dict(B, tightMax=0.5, dryMax=0.9, vcpMult=1.2, nearTop=3.0)
MIN_TASTE = 40              # from this many clicks your taste sorts the setups page
MIN_VOTES = 200             # fewer clicks than this are never judged on the unused months
KEY = os.path.join(rules.os_dir, "results", "trainer_key.json")
PRACTICE = os.path.join(rules.os_dir, "results", "practice_key.json")
OUT = os.path.join(os.path.dirname(rules.os_dir), "trainer")
FEATURES = ["size of the volume spike", "days since the spike", "price jump on the spike day",
            "rise before the spike", "above the 10 EMA", "distance from the 10 EMA", "above the 50-day average",
            "volume before today (low = dried up)", "range before today (low = tight)", "below the 30-day high",
            "50-day average rising", "normal daily range", "today's move", "today's volume",
            "close near the day's high", "how deep the dip went", "RS line below its one-year high"]


# what a high and a low value look like, in plain words, for the page
WORDS = [("a big volume spike", "a modest volume spike"), ("a spike some weeks back", "a fresh spike"),
         ("a big jump on the spike day", "a small jump on the spike day"), ("a rise before the spike", "a downtrend before the spike"),
         ("a price above the 10 EMA", "a price at or below the 10 EMA"), ("a price far from the 10 EMA", "a price close to the 10 EMA"),
         ("a price far above the 50-day", "a price near the 50-day"), ("busy volume beforehand", "dried-up volume beforehand"),
         ("a wide range beforehand", "a tight range beforehand"), ("a price well below its high", "a price near its high"),
         ("a rising 50-day average", "a flat or falling 50-day average"), ("wild stocks", "calmer stocks"),
         ("a strong day", "a quiet day"), ("high volume on the day", "low volume on the day"),
         ("a close near the day's high", "a close low in the day's range"), ("shallow dips", "deep dips"),
         ("an RS line below its high", "an RS line near its high")]


def limits(x, i):
    """Guardrails. Reasons why this chart should not teach the scanner anything, however good it looks."""
    stop = min(min(x.L[max(0, i - rules.STOP_LOOK + 1):i + 1]), x.C[i] * (1 - rules.MIN_STOP * x.adr[i] / 100))
    risk, up = (1 - stop / x.C[i]) * 100, (x.C[i] / x.m50[i] - 1) * 100
    out = []
    if risk > MAX_STOP: out.append(f"the stop is {risk:.0f}% away")
    if x.adr[i] > MAX_ADR: out.append(f"it moves {x.adr[i]:.0f}% on a normal day")
    if up / x.adr[i] > MAX_RUN: out.append(f"it has already run {up:.0f}% above its 50-day average")
    return out


def features(x, i):
    """What the chart shows on day i, in units that compare across stocks (normal daily ranges)."""
    C, V, H, L = x.C, x.V, x.H, x.L
    lg = lambda a, b: math.log(max(a, 1e-9) / max(b, 1e-9))
    r = lambda j: max(x.adr[j], 0.2)
    k = max((j for j in range(max(51, i - 40), i + 1)),
            key=lambda j: V[j] / max(x.v50[j - 1], 1) if C[j] > C[j - 1] else 0)
    b = max(0, k - 61)
    n, t = range(i - 30, i), range(i - 4, i)
    dip = min(((L[j] / x.e10[j] - 1) * 100 / r(j) for j in range(k + 1, i)), default=0)
    e = (C[i] / x.e10[i] - 1) * 100 / r(i)
    rs = x.rs or [1] * (i + 1)
    return [lg(V[k], x.v50[k - 1]), (i - k) / 40, (C[k] / C[k - 1] - 1) * 100 / r(k - 1),
            lg(C[k - 1], C[b]) * 100 / r(k - 1) / 8, e, abs(e), (C[i] / x.m50[i] - 1) * 100 / r(i),
            lg(x.v3[i - 1], x.v30[i - 1]),
            lg(max(H[j] for j in t), min(L[j] for j in t)) / max(1e-4, lg(max(H[j] for j in n), min(L[j] for j in n))),
            (max(C[j] for j in n) / C[i] - 1) * 100 / r(i), (x.m50[i] / x.m50[i - 20] - 1) * 100 / r(i),
            math.log(r(i)), (C[i] / C[i - 1] - 1) * 100 / r(i - 1), lg(V[i], x.v50[i - 1]),
            (C[i] - L[i]) / (H[i] - L[i]) if H[i] > L[i] else 0.5, dip,
            (max(rs[max(0, i - 251):i + 1]) / rs[i] - 1) * 100 / r(i)]


def outcome(x, i):
    """Bought at the close of day i, normal stop and exit, followed for at most AHEAD days.
    A stock that disappears is sold at its last price. Returns (R, exit day, still open, stop)."""
    e = min(x.N, i + AHEAD + 1)
    y = SimpleNamespace(N=e, **{k: getattr(x, k)[:e] for k in ("O", "L", "C", "e21", "adr")})
    stop = min(min(x.L[max(0, i - rules.STOP_LOOK + 1):i + 1]), x.C[i] * (1 - rules.MIN_STOP * x.adr[i] / 100))
    return (*trade(y, i), stop)


def ok(x, i):
    """Tradable that day. Below the 21 EMA the exit rule would sell at once, so those days are left out."""
    return x.C[i] >= MIN_PRICE and (x.dollars[i] or 0) >= MIN_DOLLARS and (x.adr[i] or 0) >= MIN_ADR and x.v50[i - 1] and x.C[i] > x.e21[i]


def kinds(x):
    """{day: kind} for every day the current rules, or looser versions of them, would point at."""
    a, b = pattern_a(x)[0], pattern_b(x)
    la, lb = pattern_a(x, LOOSE_A)[0], pattern_b(x, LOOSE_B)
    out = {}
    for i in range(72, x.N):
        if a[i] == "TRIGGER": out[i] = "pullback"
        elif b[i] == "BREAKOUT": out[i] = "tight"
        elif la[i] == "TRIGGER" or lb[i] == "BREAKOUT": out[i] = "near"
        elif a[i] == "PULLBACK" or b[i] == "READY" or snort(x, i): out[i] = "early"
    return out


def find(job):
    sym, bars, lo, hi = job
    x = Chart(bars)
    if x.N < 75:
        return []
    rnd, out = random.Random("trainer" + sym), []
    for i, kind in kinds(x).items():
        if lo <= x.D[i] <= hi and ok(x, i):
            out.append((sym, x.D[i], kind))
    for i in range(72, x.N):
        if lo <= x.D[i] <= hi and rnd.random() < 0.02 and ok(x, i):
            out.append((sym, x.D[i], "random"))
    return out


def prices():
    names = {**m.names("delisted.json"), **m.names()}
    raw = m.load()
    if "SPY" in raw:
        rules.save_index(raw["SPY"])
    data = {s: b for s, b in raw.items() if s in names and len(b) > 75}
    return data, names, m.stored_days()


def split(days):
    """The dividing line, shared with the two-year test: newer days are never shown and never learned from.
    Set once and then kept, or each new day would push it forward and let test months leak into the trainer."""
    path = os.path.join(rules.os_dir, "results", "split.json")
    if os.path.exists(path):
        return json.load(open(path))["cut"]
    cut = days[71 + int((len(days) - 71) * 0.6)]
    if len(days) >= 480:                # only the finished two-year download may set it
        put(path, dict(cut=cut, first=days[0], last=days[-1]))
    return cut


def put(path, data):
    """Write in one go, so the page or another run never reads half a file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(path + ".tmp", path)


def real_answers():
    path = os.path.join(rules.os_dir, "results", "votes_local.json")
    return [r["id"] for r in json.load(open(path)) if r["id"][0] == "c"] if os.path.exists(path) else []


def pool_map(f, jobs):
    with mp.Pool(max(1, (os.cpu_count() or 2) - 2)) as pool:
        return [r for r in pool.imap_unordered(f, jobs, 8) if r]


def choose(found, want, seed, per_day=3):
    """Spread the charts out: a few per day, 1 per stock and a limited number per week."""
    rnd = random.Random(seed)
    found = sorted({(s, d): (s, d, k) for r in found for s, d, k in sorted(r, key=lambda q: q[2] != "random")}.values())
    rnd.shuffle(found)
    found.sort(key=lambda q: list(want).index(q[2]))         # rare kinds first, order within a kind stays random
    week = lambda d: __import__("datetime").date.fromisoformat(d).isocalendar()[:2]
    weeks = len({week(d) for _, d, _ in found})
    total = sum(want.values())
    cap = max(3, math.ceil(2 * total / max(1, weeks)))
    left, picked = dict(want), []
    by_day, by_week, by_sym = collections.Counter(), collections.Counter(), collections.Counter()
    for s, d, k in found:
        if left.get(k, 0) and by_day[d] < per_day and by_week[week(d)] < cap and by_sym[s] < 1:
            left[k] -= 1; by_day[d] += 1; by_week[week(d)] += 1; by_sym[s] += 1
            picked.append((s, d, k))
    for s, d, k in found:                    # top up with near misses if one kind was too rare
        short = sum(left.values())
        if short and k == "near" and by_day[d] < per_day - 1 and by_week[week(d)] < cap and by_sym[s] < 1:
            q = next(q for q, v in left.items() if v)
            left[q] -= 1; by_day[d] += 1; by_week[week(d)] += 1; by_sym[s] += 1
            picked.append((s, d, k))
    print("found", dict(collections.Counter(k for _, _, k in found)), "short of", {k: v for k, v in left.items() if v})
    rnd.shuffle(picked)
    return picked


def card(x, i, sym, name, cut=None):
    """One chart for the page. With cut, everything after the decision is included, up to the dividing line."""
    f = 100 / x.C[i]
    a, e = max(0, i - SEEN + 1), min(x.N, i + AHEAD + 1)
    if cut:
        e = max(e, bisect.bisect_left(x.D, cut))
    p = lambda v: [None if q is None else float(f"{q * f:.4g}") for q in v[a:e]]
    base = x.v50[i]
    vol = lambda v: [None if q is None else float(f"{q / base:.3g}") for q in v[a:e]]
    R, out, still, stop = outcome(x, i)
    return dict(n=i - a, s=sym, name=name, d=x.D[a:e], o=p(x.O), h=p(x.H), l=p(x.L), c=p(x.C), v=vol(x.V), e10=p(x.e10),
                e21=p(x.e21), m50=p(x.m50), av=vol(x.v50), stop=float(f"{stop * f:.4g}"), r=round(R, 2), out=out - a,
                open=still, close=x.C[i], w=x.older(a, x.rs[i] if x.rs else 1, f, base), **x.strong(a, e, i))


def deck(practice, more=0):
    """more = 0 builds the first batch from scratch, otherwise about that many charts are added after the old ones."""
    old_key = json.load(open(KEY)) if more else {}
    if not practice and not more and real_answers():
        sys.exit("The trainer already has real answers. Use 'more' to add charts, or they would lose their charts.")
    data, names, days = prices()
    cut = split(days)
    skip = {v["s"] for v in json.load(open(PRACTICE)).values()} if os.path.exists(PRACTICE) else set()
    if practice:
        lo, hi, want = days[90], days[-AHEAD - 1], dict(tight=5, pullback=5, near=5, early=2, random=3)
        skip = set()
    else:
        if len(days) < 400:
            sys.exit(f"Only {len(days)} days are stored. Wait until the two-year download is done.")
        lo, hi, want = days[90], days[days.index(cut) - AHEAD - 1], WANT
        if more:
            want = {k: max(1, round(v * more / sum(WANT.values()))) for k, v in WANT.items()}
    print(f"{len(data)} stocks. Charts end between {lo} and {hi}. Unused months start {cut}.")
    found = pool_map(find, ((s, b, lo, hi) for s, b in data.items() if s not in skip))
    if more:                    # never the same chart, or nearly the same one, twice
        day, seen = __import__("datetime").date.fromisoformat, collections.defaultdict(list)
        for v in old_key.values():
            seen[v["s"]].append(day(v["d"]))
        for apart in APART:
            fresh = [[q for q in r if all(abs((day(q[1]) - e).days) >= apart for e in seen[q[0]])] for r in found]
            if len({q[0] for r in fresh for q in r}) >= 2 * more:
                break
        found = [r for r in fresh if r]
        if not found:
            sys.exit("No unseen charts are left in the older months.")
    picked = choose(found, want, "practice" if practice else f"deck{len(old_key) or ''}", 3 if practice else 12)
    key, cards, odd = {}, [], 0
    for s, d, k in picked:
        x = Chart(data[s])
        i = x.D.index(d)
        if any(not 0.4 < x.C[j] / x.C[j - 1] < 2.5 and x.V[j] < 3 * (x.v50[j - 1] or x.V[j]) for j in range(max(1, i - SEEN), i + 1)):
            odd += 1            # a huge move on ordinary volume before the decision is more likely a data error
            continue
        if not practice and x.D[min(x.N - 1, i + AHEAD)] >= cut:
            continue            # a stock that missed trading days would reach into the newer months
        cid = ("p" if practice else "c") + hashlib.sha256(f"{s}{d}".encode()).hexdigest()[:10]
        c = dict(id=cid, **card(x, i, s, names[s], None if practice else cut))
        key[cid] = dict(s=s, d=d, kind=k, f=[round(v, 4) for v in features(x, i)], r=c["r"], practice=practice, bad=limits(x, i))
        cards.append(c)
    if not practice:            # some charts return later, to see if the same chart gets the same answer
        rnd = random.Random(f"repeats{len(old_key) or ''}")
        rep = min(REPEATS, len(cards) // 12)
        rep -= (len(cards) + rep) % PER_FILE        # only full files, so that more can be added after them
        rep += PER_FILE if rep < 0 else 0
        for c in rnd.sample(cards, min(rep, len(cards))):
            again = dict(c, id=c["id"] + "-2")
            c["held"] = True                       # when what came next is hidden, the result waits until the second time
            cards.append(again)
    os.makedirs(OUT, exist_ok=True)
    pre = "p" if practice else "c"
    path = os.path.join(OUT, "index.json")
    index = json.load(open(path)) if os.path.exists(path) else {}
    had = index["deck"] if more else dict(files=[], ids=[], r={})
    for old in [] if more else os.listdir(OUT):
        if old.startswith(pre) and old.endswith(".json"):
            os.remove(os.path.join(OUT, old))
    files = []
    for j in range(0, len(cards), PER_FILE):
        files.append(f"{pre}{len(had['files']) + j // PER_FILE:02d}.json")
        with open(os.path.join(OUT, files[-1]), "w") as f:
            f.write("[\n" + ",\n".join(json.dumps(c, separators=(",", ":")) for c in cards[j:j + PER_FILE]) + "\n]")
    index["practice" if practice else "deck"] = dict(files=had["files"] + files, ids=had["ids"] + [c["id"] for c in cards], size=PER_FILE,
                                                      r={**had["r"], **{c["id"]: c["r"] for c in cards if not c.get("held")}})
    new, key = key, {**old_key, **key}
    if not practice:            # what the page needs to learn while you click; none of it looks past the decision day
        index["deck"].update(f={i: v["f"] for i, v in key.items()}, bad={i: v["bad"] for i, v in key.items() if v["bad"]},
                             g={i: list(WANT).index(v["kind"]) for i, v in key.items()}, words=WORDS)
    put(PRACTICE if practice else KEY, key)          # the key first: the page only knows charts the scanner knows too
    put(path, index)
    key = new
    wild = [(c["s"], c["d"][j]) for c in cards if "d" in c for j in range(1, len(c["c"]))
            if not 0.4 < c["c"][j] / c["c"][j - 1] < 2.5]
    print(f"{odd} left out as likely data errors, {sum(bool(v['bad']) for v in key.values())} beyond the guardrails.")
    print(f"{len(cards)} charts in {len(files)} files. Kinds: {dict(collections.Counter(v['kind'] for v in key.values()))}")
    print(f"Average result: {sum(v['r'] for v in key.values()) / len(key):+.2f}R. Extreme one-day moves to check: {wild[:12]}")


def full():
    """Same charts, same names, same order and same results. Used when a chart should show more, or when the page should
    learn from something new: then the measurements are taken again, still only up to the day of the decision."""
    key, (data, names, days) = json.load(open(KEY)), prices()
    index = json.load(open(os.path.join(OUT, "index.json")))
    cut, n, last = split(days), 0, ""
    for name in index["deck"]["files"]:
        path = os.path.join(OUT, name)
        cards = json.load(open(path))
        for j, c in enumerate(cards):
            k = key[c["id"].replace("-2", "")]
            x = Chart(data[k["s"]])
            i = x.D.index(k["d"])
            new, f = dict(id=c["id"], **card(x, i, k["s"], names[k["s"]], cut)), [round(v, 4) for v in features(x, i)]
            if f[:len(k["f"])] != k["f"]:
                sys.exit(f"{name}: {c['id']} would be measured differently, so nothing more is written.")
            k["f"] = f
            old = len(c["c"])
            if any(q in c and new[q] != c[q] for q in ("n", "s", "r", "out", "open", "stop")) or new["c"][:old] != c["c"] or new["d"][-1] >= cut:
                sys.exit(f"{name}: {c['id']} would change, so nothing more is written.")
            new.update(held=True) if c.get("held") else None
            cards[j], n, last = new, n + 1, max(last, new["d"][-1])
        with open(path + ".tmp", "w") as f:
            f.write("[\n" + ",\n".join(json.dumps(c, separators=(",", ":")) for c in cards) + "\n]")
        os.replace(path + ".tmp", path)
    index["deck"].update(f={i: v["f"] for i, v in key.items()}, words=WORDS)
    put(KEY, key)
    put(os.path.join(OUT, "index.json"), index)
    print(f"{n} charts now run on to {last} at most. The dividing line is {cut}.")


# ---------------------------------------------------------------- learning

def fit(X, y, ridge=8.0):
    """Logistic regression with shrinkage, in plain Python. Returns a function that scores raw features."""
    n = len(X[0])
    mu = [sum(r[j] for r in X) / len(X) for j in range(n)]
    sd = [math.sqrt(sum((r[j] - mu[j]) ** 2 for r in X) / len(X)) or 1 for j in range(n)]
    norm = lambda r: [1.0] + [max(-3, min(3, (r[j] - mu[j]) / sd[j])) for j in range(n)]
    Z, w = [norm(r) for r in X], [0.0] * (n + 1)
    for _ in range(25):
        p = [1 / (1 + math.exp(-max(-30, min(30, sum(a * b for a, b in zip(w, z)))))) for z in Z]
        g = [sum((yi - pi) * z[j] for yi, pi, z in zip(y, p, Z)) - (ridge * w[j] if j else 0) for j in range(n + 1)]
        M = [[sum(pi * (1 - pi) * z[a] * z[b] for pi, z in zip(p, Z)) + ((ridge if a else 1e-6) if a == b else 0)
              for b in range(n + 1)] + [g[a]] for a in range(n + 1)]
        for a in range(n + 1):                      # solve M * step = g
            piv = max(range(a, n + 1), key=lambda q: abs(M[q][a]))
            M[a], M[piv] = M[piv], M[a]
            for q in range(n + 1):
                if q != a:
                    t = M[q][a] / M[a][a]
                    M[q] = [u - t * v for u, v in zip(M[q], M[a])]
        step = [M[a][n + 1] / M[a][a] for a in range(n + 1)]
        w = [a + b for a, b in zip(w, step)]
        if max(map(abs, step)) < 1e-6:
            break
    return (lambda r: sum(a * b for a, b in zip(w, norm(r)))), dict(w=w, mu=mu, sd=sd)


def like(x, path=None):
    """0-100: how much the newest day of a chart looks like your yes charts. None until there are enough answers.
    This is your taste only. It changes the order on the setups page, never what counts as a setup."""
    path = path or os.path.join(rules.os_dir, "results", "taste.json")
    if not os.path.exists(path) or x.N <= 72:
        return None
    t = json.load(open(path))
    if t["features"] != FEATURES:
        return None
    z = [1.0] + [max(-3, min(3, (v - a) / b)) for v, a, b in zip(features(x, x.N - 1), t["mu"], t["sd"])]
    return round(100 / (1 + math.exp(-max(-30, min(30, sum(a * b for a, b in zip(t["w"], z)))))))


def auc(s, y):
    pos, neg = [a for a, b in zip(s, y) if b], [a for a, b in zip(s, y) if not b]
    return sum((a > b) + 0.5 * (a == b) for a in pos for b in neg) / (len(pos) * len(neg)) if pos and neg else 0.5


def avg(v):
    v = [min(q, rules.CAP) for q in v]
    return sum(v) / len(v) if v else float("nan")


def gap(rows, seed="gap"):
    """rows = [(group key, is_yes, R)]. Average R of yes minus no, with a 90% range from resampling whole weeks."""
    blocks = collections.defaultdict(list)
    for k, yes, r in rows:
        blocks[k].append((yes, r))
    diff = lambda q: avg([r for y, r in q if y]) - avg([r for y, r in q if not y])
    rnd, B_, got = random.Random(seed), list(blocks.values()), []
    for _ in range(2000):
        d = diff([p for b in rnd.choices(B_, k=len(B_)) for p in b])
        if d == d:
            got.append(d)
    got.sort()
    return diff([(y, r) for _, y, r in rows]), got[int(len(got) * .05)], got[int(len(got) * .95) - 1]


OPEN = set()                # answers given with what came next in view; fine to learn from, useless as a test of your eye
FORCED = set()              # yes answers you chose to count although a guardrail held them back


def read_votes(path):
    """Accepts a list of documents, or one document per line, as {id, data: {a: yes|no|skip}} or {id, a}."""
    text = open(path).read()
    try:
        rows = json.loads(text)
        rows = rows.get("docs") or rows.get("documents") or [] if isinstance(rows, dict) else rows
    except ValueError:
        rows = []
        for line in text.splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    rows = [(r["id"], r.get("data") or r) for r in rows if isinstance(r, dict) and "id" in r]
    FORCED.update(i for i, d in rows if d.get("force"))
    OPEN.update(i for i, d in rows if d.get("open"))
    return {i: d.get("a") for i, d in rows}


def judge_stock(job):
    sym, bars, lo, hi = job
    x, out, free = Chart(bars), [], -1
    if x.N < 75:
        return []
    k = kinds(x)
    rnd = random.Random("judge" + sym)
    for i in range(72, x.N):
        if lo <= x.D[i] <= hi and ok(x, i):
            kind = k.get(i)
            if kind in ("pullback", "tight", "near") and i > free:
                r = outcome(x, i)
                out.append((x.D[i], kind, features(x, i), r[0]))
                free = r[1]
            elif rnd.random() < 0.02:
                out.append((x.D[i], "random", None, outcome(x, i)[0]))
    return out


def learn(path, judge):
    key, votes = json.load(open(KEY)), read_votes(path)
    real = {i: a for i, a in votes.items() if i in key and a in ("yes", "no")}
    print(f"{len(real)} charts answered yes or no: {sum(a == 'yes' for a in real.values())} yes. "
          f"{sum(a == 'skip' for a in votes.values())} skipped.")
    again = [(a, votes.get(i[:-2])) for i, a in votes.items() if i.endswith("-2")]
    again = [(a, b) for a, b in again if {a, b} <= {"yes", "no"}]
    if again:
        print(f"Same answer on {sum(a == b for a, b in again)} of {len(again)} repeated charts.")
    differ = {i for i in real if votes.get(i + "-2") in ("yes", "no") and votes[i + "-2"] != real[i]}
    wild = {i for i in real if real[i] == "yes" and key[i].get("bad") and i not in FORCED}
    if differ or wild:
        print(f"Guardrails: not learned from {len(wild)} yes answers on charts beyond the limits and {len(differ - wild)} you answered both ways.")
    ids = sorted((i for i in real if i not in differ | wild), key=lambda i: key[i]["d"])
    y = [real[i] == "yes" for i in ids]
    if len(ids) < MIN_TASTE or not 8 <= sum(y) <= len(y) - 8:
        sys.exit("Too few answers to learn from yet: at least 40, with 8 of each kind.")
    X = [key[i]["f"] for i in ids]
    # how well it guesses clicks it has not seen: leave out one period at a time
    folds, s = 6, [0.0] * len(ids)
    for q in range(folds):
        test = range(q * len(ids) // folds, (q + 1) * len(ids) // folds)
        train = [j for j in range(len(ids)) if j not in test]
        f, _ = fit([X[j] for j in train], [y[j] for j in train])
        for j in test:
            s[j] = f(X[j])
    right = sum((a > 0) == b for a, b in zip(s, y)) / len(y)
    print(f"\nTASTE: it guesses {right:.0%} of your answers right on charts it was not taught. "
          f"Always guessing your usual answer gives {max(sum(y), len(y) - sum(y)) / len(y):.0%}. "
          f"Ranking score {auc(s, y):.2f} (0.50 = no idea, 1.00 = perfect).")
    score, model = fit(X, y)
    for w, name in sorted(zip(model["w"][1:], FEATURES), key=lambda q: -abs(q[0]))[:6]:
        print(f"  {'more' if w > 0 else 'less'} of: {name} ({w:+.2f})")
    week = lambda d: d[:4] + str(__import__("datetime").date.fromisoformat(d).isocalendar()[1])
    blind = [i for i in ids if i not in OPEN]
    if min(sum(real[i] == a for i in blind) for a in ("yes", "no")) >= 8:
        d, lo, hi = gap([(week(key[i]["d"]), real[i] == "yes", key[i]["r"]) for i in blind])
        print(f"\nYOUR EYE, on {len(blind)} charts where what came next was hidden: yes charts {avg([key[i]['r'] for i in blind if real[i] == 'yes']):+.2f}R, "
              f"no charts {avg([key[i]['r'] for i in blind if real[i] == 'no']):+.2f}R. Gap {d:+.2f}R (90% range {lo:+.2f} to {hi:+.2f}).")
    else:
        print(f"\nYOUR EYE: not measured. {len(ids) - len(blind)} of {len(ids)} answers were given with what came next in view.")
    json.dump(dict(model, features=FEATURES, votes=len(ids)), open(os.path.join(rules.os_dir, "results", "taste.json"), "w"))
    if not judge:
        return
    if len(ids) < MIN_VOTES:
        sys.exit(f"\nNot judged: that needs {MIN_VOTES} answers. Looking at the unused months too early would spoil them.")
    data, _, days = prices()
    cut, end = split(days), days[-AHEAD - 1]
    skip = {v["s"] for v in json.load(open(PRACTICE)).values()} if os.path.exists(PRACTICE) else set()
    log = os.path.join(rules.os_dir, "results", "judge_log.txt")
    looks = len(open(log).readlines()) + 1 if os.path.exists(log) else 1
    rows = [q for r in pool_map(judge_stock, ((s, b, cut, end) for s, b in data.items() if s not in skip)) for q in r]
    sig = [(d_, k, score(f), r) for d_, k, f, r in rows if k != "random"]
    if len(sig) < 60:
        sys.exit("Too few signals in the unused months to judge.")
    line = sorted(q[2] for q in sig)[len(sig) * 2 // 3]
    show = lambda t, v: print(f"  {t:<44}{len(v):>6} trades  {avg([r > 0 for r in v]) * 100:>3.0f}% winners  average {avg(v):+.2f}R")
    print(f"\nJUDGED on months nobody has used, {cut} to {end} (look number {looks})")
    show("your taste, best third", [r for _, _, v, r in sig if v >= line])
    show("the other two thirds", [r for _, _, v, r in sig if v < line])
    show("current rules, no taste", [r for _, k, _, r in sig if k != "near"])
    rand = [r for _, k, _, r in rows if k == "random"]
    show("random days", rand)
    d, lo, hi = gap([(week(d_), v >= line, r) for d_, _, v, r in sig])
    good = lo > 0 and avg([r for _, _, v, r in sig if v >= line]) > max(0, avg(rand))
    print(f"  best third minus the rest: {d:+.2f}R (90% range {lo:+.2f} to {hi:+.2f})")
    print("  VERDICT: " + ("your taste picked better trades. Worth building into the scanner." if good else
                           "not shown to pick better trades. Leave the scanner's rules as they are."))
    with open(log, "a") as f:
        f.write(f"{len(ids)} votes, {cut} to {end}, gap {d:+.3f} ({lo:+.3f} to {hi:+.3f}), {'passed' if good else 'not passed'}\n")


if __name__ == "__main__":
    arg = sys.argv[1:] or [""]
    if arg[0] in ("deck", "practice"):
        deck(arg[0] == "practice")
    elif arg[0] == "more":
        deck(False, int(arg[1]) if len(arg) > 1 else sum(WANT.values()))
    elif arg[0] == "full":
        full()
    elif arg[0] == "learn" and len(arg) > 1:
        learn(arg[1], "judge" in arg[2:])
    else:
        print(__doc__)
