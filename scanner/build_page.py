#!/usr/bin/env python3
"""Turns the latest stored prices into the two data files behind the private page: page/setups.json and
page/market.json. Run after massive_prices.py update:   python3 scanner/build_page.py"""
import statistics, datetime as dt, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eodhd_prices, hours, massive_prices, rules, scan_daily, trainer
from rules import A_LOW, B, MIN_STOP, Chart, pattern_a, pattern_b, snort

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "..", "page")
SHOW = 250      # days in each chart; the weeks before that are sent as weekly candles


# The sections on the page, in this order. Watchlist groups are merged into them; AI companies are split from other software.
THEMES = ["Quantum", "Robotics and drones", "AI", "Semiconductors", "AI infrastructure", "Software",
          "Bitcoin treasuries and crypto", "Space and defence"]
THEME = {"quantum": 0, "robotics, autonomy and drones": 1, "robotics and automation": 1, "robotics": 1, "ai chips and semiconductors": 3,
         "ai chips and optics": 3, "optical and networking": 4, "data centre power and construction": 4, "data centres and power": 4,
         "ai cloud and bitcoin miners": 4, "ai software": 5, "bitcoin and crypto treasuries": 6, "bitcoin treasuries": 6,
         "space": 7, "defence and space": 7}
AI = set("PLTR AI BBAI SOUN TEM INOD CRNC VERI RXRX UPST APP MSFT GOOGL AMZN META ORCL ANT SEYE".split())


def theme(sector, sym):
    return "AI" if sym in AI else THEMES[THEME[sector.lower()]]


def groups(path):
    """[(sector, exchange, symbol)] from a watchlist with ### headings."""
    out, sector = [], ""
    for t in re.split(r"[,\n]", open(path).read()):
        t = t.strip()
        if t.startswith("###"):
            sector = t[3:].strip().capitalize().replace("Ai ", "AI ").replace(" ai ", " AI ").replace("bitcoin", "Bitcoin").replace("Robotics autonomy", "Robotics, autonomy")
        elif t:
            exch, _, sym = t.rpartition(":")
            out.append((sector, exch, sym))
    return out


def short(name):
    """Company name without the share type at the end."""
    return re.sub(r"[\s,-]+(class [a-z]\b|common (stock|share)|american deposit|ads\b|ordinary share|subordinate vot|"
                  r"new york regist|depositary).*$", "", name, flags=re.I).strip(" ,-")


def day(d):
    d = dt.date.fromisoformat(d)
    return f"{d.day} {d:%b}"


def r(v):
    return round(v, 2 if v >= 1 else 4)


def look(x, cur="USD", quiet=1):
    """Status of the newest day: ready, triggered, spiked or none, with the reason in words."""
    k = x.N - 1
    stage, start = pattern_a(x)
    below = False
    if start[k] is None:
        low, low_start = pattern_a(x, A_LOW)
        if low_start[k] is not None:
            stage, start, below = low, low_start, True
    b, sb, frozen = pattern_b(x)[k], start[k], x.frozen(k)
    if frozen:
        sb = None
    primed, fired = False, None
    if sb is not None:
        for j in range(sb, k + 1):
            if stage[j] == "PULLBACK":
                primed = True
            elif stage[j] == "TRIGGER":
                primed, fired = False, j
    spike = ""
    if sb is not None:
        spike = (f"Jumped {(x.C[sb] / x.C[sb - 1] - 1) * 100:.0f}% on {x.V[sb] / x.v50[sb - 1]:.1f}x normal volume "
                 f"on {day(x.D[sb])}")
    tight = (max(x.H[k - 3:]) / min(x.L[k - 3:]) - 1) * 100
    calm = (f"The last four days stayed within {tight:.1f}%, on volume {100 - 100 * x.v3[k] / x.v30[k]:.0f}% below "
            f"the 30-day average.") if x.v30[k] else ""
    o = dict(status="none", pattern="", why="", trigger=None, volume=None)
    if stage[k] == "TRIGGER" and sb is not None:
        o.update(status="triggered", pattern="Pullback", why=spike + ", dipped, and closed above the previous day's high.")
    elif b == "BREAKOUT" and not frozen:
        o.update(status="triggered", pattern="Tight and dry", why="Broke out of a tight, quiet range on high volume.")
    elif primed and x.C[k] >= x.e21[k]:
        o.update(status="ready", pattern="Pullback", trigger=x.H[k], why=spike + ", then came back to its 10 EMA.")
        if b == "READY":
            o.update(pattern="Both patterns", why=o["why"] + " " + calm)
    elif b == "READY":
        o.update(status="ready", pattern="Tight and dry", why=calm, trigger=max(x.C[k - B["baseLen"] + 1:]),
                 volume=B["vcpMult"] * x.v30[k])
    elif sb is not None:
        after = ". It dipped too far and closed below its 21 EMA." if primed else f". It triggered on {day(x.D[fired])} and is waiting for a new dip." if fired else ". No dip to the 10 EMA yet."
        o.update(status="spiked", pattern="Volume spike", why=spike + after)
    elif snort(x, k) and not frozen:
        o.update(status="spiked", pattern="Volume spike", why=f"Jumped {(x.C[k] / x.C[k - 1] - 1) * 100:.0f}% on "
                 f"{x.V[k] / x.v50[k - 1]:.1f}x normal volume on {day(x.D[k])}. No dip to the 10 EMA yet.")
    entry = o["trigger"] if o["status"] == "ready" else x.C[k] if o["status"] == "triggered" else None
    o["entry"] = r(entry) if entry else None
    o["stop"] = r(min(min(x.L[k - 2:]), entry * (1 - MIN_STOP * x.adr[k] / 100))) if entry else None
    warn = []
    if x.C[k] < x.m50[k]:
        warn.append("Below its 50-day average, so the main trend is still down.")
    if x.C[k] > x.e10[k] * (1 + 1.5 * x.adr[k] / 100):
        warn.append(f"Already {(x.C[k] / x.e10[k] - 1) * 100:.0f}% above its 10 EMA. Buying here would be chasing.")
    if entry and 1 - o["stop"] / entry > 0.10:
        warn.append(f"The stop is {(1 - o['stop'] / entry) * 100:.0f}% away, so the position has to be small.")
    # quiet = volume in the whole market against normal. Around holidays almost every stock looks dried up.
    if o["status"] == "ready" and o["pattern"] in ("Tight and dry", "Both patterns") and quiet < 0.85 \
            and x.v3[k] / x.v30[k] / quiet > B["dryMax"]:
        warn.append("The whole market has been quiet, so the low volume says little about this stock.")
    if o["pattern"] in ("Tight and dry", "Both patterns") and x.m200[k] is None:
        warn.append(f"Only {x.N} days of prices, so the check against the 200-day average is missing.")
    swedish = cur == "SEK"
    if x.dollars[k] < (5e7 if swedish else 5e6):
        m = f"{x.dollars[k] / 1e6:.1f}"
        warn.append(f"Thinly traded: about {m + ' million kronor' if swedish else '$' + m + 'M'} a day.")
    if x.C[k] < 2 and not swedish:
        warn.append("Under $2 a share. Such stocks swing hard and often sell new shares.")
    # what to do with it: buy = triggered and still near its 10 EMA, late = triggered but already ran, wait = no trigger yet
    far = x.C[k] > x.e10[k] * (1 + 1.5 * x.adr[k] / 100)
    o["state"] = {"triggered": "late" if far else "buy", "ready": "wait"}.get(o["status"], o["status"])
    o["warn"], o["spike"] = warn, x.D[sb] if sb is not None else None
    del o["trigger"]
    return o


def main():
    wide = groups(os.path.join(HERE, "watchlist_us.txt"))
    deck = groups(os.path.join(HERE, "watchlist_deck.txt"))
    mine = {s for _, _, s in deck}
    known = {s for _, _, s in wide}
    every = wide + [g for g in deck if g[2] not in known]
    every = list({g[2]: g for g in reversed(every)}.values())[::-1]      # a stock in two sectors counts once
    symbols = [s for _, e, s in every if e in ("NASDAQ", "NYSE", "AMEX")]
    source = "Massive" if len(massive_prices.stored_days()) >= 85 else "MarketCrew"
    if source == "Massive":
        data, names = massive_prices.load(symbols + ["SPY"]), massive_prices.names()
        rules.save_index(data.pop("SPY"))
    else:
        data, names = {}, massive_prices.names()
        for s in symbols:
            p = os.path.join(scan_daily.DATA, s + ".json")
            if os.path.exists(p):
                d = json.load(open(p))
                data[s] = [d[i] for i in sorted(d)]
    newest = max(b[-1][0] for b in data.values())
    data.update({s: b for s, b in eodhd_prices.load().items() if b})
    nordic = groups(os.path.join(HERE, "watchlist_se.txt"))
    names.update(json.load(open(os.path.join(HERE, "names_se.json"))))
    every = [g for g in every if g[2] not in {n[2] for n in nordic}] + nordic
    every = [(theme(g, s), e, s) for g, e, s in every]
    old = (dt.date.fromisoformat(newest) - dt.timedelta(days=5)).isoformat()   # Stockholm has other holidays
    rows, missing, breadth = [], [], {}
    hush = {"USD": [], "SEK": []}
    for _, exch, s in every:
        if len(data.get(s) or []) > 71:
            x = Chart(data[s])
            if x.v30[-1]:
                hush["USD" if exch in ("NASDAQ", "NYSE", "AMEX") else "SEK"].append(x.v3[-1] / x.v30[-1])
    quiet = {q: statistics.median(v) if v else 1 for q, v in hush.items()}
    for sector, exch, s in every:
        bars, home = data.get(s), exch in ("NASDAQ", "NYSE", "AMEX")
        fresh = bars and (bars[-1][0] == newest if home else bars[-1][0] >= old)
        if not fresh or len(bars) <= 71:
            missing.append(dict(s=s, deck=s in mine, why="too little history" if fresh else "old prices" if bars
                                else "no prices" if home else "waiting for Swedish prices"))
            continue
        cur = "USD" if home else "SEK"
        x, k = Chart(bars), len(bars) - 1
        up = breadth.setdefault(sector, [0, 0])
        up[0] += x.C[k] > x.m50[k]
        up[1] += 1
        o = look(x, cur, quiet[cur])
        if o["status"] == "none" and s not in mine and home:
            continue
        o["like"] = trainer.like(x)
        a = max(0, x.N - SHOW)
        rows.append(dict(s=s, x=exch, cur=cur, name=short(names.get(s, "")), sector=sector, deck=s in mine, **o, close=r(x.C[k]),
                         change=round((x.C[k] / x.C[k - 1] - 1) * 100, 1), e10now=r(x.e10[k]), adr=round(x.adr[k], 1),
                         d=x.D[a:], o=[r(v) for v in x.O[a:]], h=[r(v) for v in x.H[a:]], l=[r(v) for v in x.L[a:]],
                         c=[r(v) for v in x.C[a:]], v=[int(v) for v in x.V[a:]],
                         e10=[r(v) for v in x.e10[a:]], e21=[r(v) for v in x.e21[a:]],
                         m50=[r(v) if v else None for v in x.m50[a:]], av=[int(v) if v else None for v in x.v50[a:]],
                         w=x.older(a, x.rs[k] if x.rs else 1), **x.strong(a, x.N, k)))
        now = hours.read(os.path.join(hours.NOW, s + ".json")) if home and o["state"] in ("buy", "wait") else None
        if now and now.pop("asof") == newest:
            rows[-1]["h65"] = now
    order = {"buy": 0, "wait": 1, "late": 2, "spiked": 3, "none": 4}
    rows.sort(key=lambda q: (order[q["state"]], -(q["like"] or 0), q["close"] < (q["m50"][-1] or 0), not q["deck"],
                             (q["entry"] / q["close"] - 1) * 100 / q["adr"] if q["entry"] else 0))
    os.makedirs(PAGE, exist_ok=True)
    with open(os.path.join(PAGE, "setups.json"), "w") as f:
        f.write("[\n" + ",\n".join(json.dumps(q, separators=(",", ":"), ensure_ascii=False) for q in rows) + "\n]\n")
    note = os.path.join(HERE, "test_note.txt")
    taste = os.path.join(HERE, "results", "taste.json")
    json.dump(dict(date=newest, source=source, votes=json.load(open(taste))["votes"] if os.path.exists(taste) else 0, days=max(len(b) for b in data.values()),
                   built=dt.datetime.now().astimezone().isoformat(timespec="minutes"), sectors=breadth, themes=THEMES, missing=missing,
                   test=open(note).read().strip() if os.path.exists(note) else ""),
              open(os.path.join(PAGE, "market.json"), "w"), ensure_ascii=False, indent=1)
    print("volume in the whole market against normal:", {q: round(v, 2) for q, v in quiet.items()})
    n = {q: sum(z["state"] == q for z in rows) for q in order}
    print(f"{source}, prices up to {newest}: {n}; {len(missing)} without data")
    for q in rows:
        if q["status"] in ("ready", "triggered"):
            print(f"  {q['state']:<10}{q['s']:<6}{'deck ' if q['deck'] else '     '}{q['pattern']:<14} close {q['close']} "
                  f"entry {q['entry']} stop {q['stop']}  {len(q['warn'])} warnings")


if __name__ == "__main__":
    main()
