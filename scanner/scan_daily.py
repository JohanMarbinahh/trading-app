#!/usr/bin/env python3
"""Daily scan for two patterns, using free end-of-day prices. No API key, no extra packages.

  Pattern A  volume breakout, then a quiet pullback to the 10 EMA
  Pattern B  volatility contraction (VCP): tight range and dry volume, then a breakout
  Bullsnort  the volume spike by itself, on the day it happens

Run:  python3 scanner/scan_daily.py scanner/watchlist_deck.txt
      python3 scanner/scan_daily.py scanner/watchlist_us.txt

      python3 scanner/scan_daily.py all          every US company share (needs Massive's prices)

Prices come from Massive if massive_prices.py has stored them. Otherwise they come from MarketCrew's public
read-only server (marketcrew.ai/mcp), which allows fair use only, so requests are spaced out and stored.
Add "marketcrew" or "massive" at the end to choose yourself.
The rules are in rules.py. A hit is something to look at, not a buy signal.
"""
import csv, json, os, re, sys, time, urllib.error, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import massive_prices
from rules import A_LOW, Chart, pattern_a, pattern_b, snort

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "results")
URL = "https://marketcrew.ai/mcp"
PAUSE = 1.2          # seconds between requests
REFRESH_HOURS = 6    # reuse a stored download that is younger than this
MIN_PRICE, MIN_DOLLARS_M = 2, 5     # only for "all": skip penny stocks and thinly traded ones


# ---------- prices ----------
class RateLimited(Exception):
    pass


def ask(tool, args):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": tool, "arguments": args}}).encode()
    req = urllib.request.Request(URL, body, {"Content-Type": "application/json",
                                             "Accept": "application/json, text/event-stream",
                                             "User-Agent": "daily-pattern-scan/1.0"})
    try:
        raw = urllib.request.urlopen(req, timeout=40).read().decode()
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise RateLimited("the price server asked us to slow down")
        raise
    line = next((l[5:] for l in raw.splitlines() if l.startswith("data:")), raw)
    msg = json.loads(line)
    if "error" in msg:
        raise ValueError(msg["error"].get("message", "error"))
    text = msg["result"]["content"][0]["text"]
    if msg["result"].get("isError"):
        raise ValueError(text[:120])
    return json.loads(text)


def bars_for(ticker):
    """Returns (bars, downloaded). Stored bars are merged with new ones, so history grows over time."""
    path = os.path.join(DATA, ticker + ".json")
    old = json.load(open(path)) if os.path.exists(path) else {}
    if old and time.time() - os.path.getmtime(path) < REFRESH_HOURS * 3600:
        return [old[d] for d in sorted(old)], False
    gone = os.path.join(DATA, "_missing.json")      # symbols the server lacks: ask again after a week
    missing = json.load(open(gone)) if os.path.exists(gone) else {}
    if time.time() - missing.get(ticker, 0) < 7 * 86400:
        return [], False
    os.makedirs(DATA, exist_ok=True)
    try:
        got = ask("get_price_history", {"ticker": ticker, "bars": 120})
    except ValueError as e:
        if "NOT_FOUND" in str(e):
            json.dump({**missing, ticker: time.time()}, open(gone, "w"))
        raise
    rows = got.get("recent_prices") or []
    if not rows:
        raise ValueError(got.get("error") or "no prices")
    if (got.get("ticker") or "").upper() != ticker.upper():
        raise ValueError("server answered for " + str(got.get("ticker")))
    for r in rows:
        if all(r.get(k) for k in ("open", "high", "low", "close")) and r.get("volume") is not None:
            old[r["date"]] = [r["date"], r["open"], r["high"], r["low"], r["close"], r["volume"]]
    os.makedirs(DATA, exist_ok=True)
    json.dump(old, open(path, "w"))
    return [old[d] for d in sorted(old)], True


# ---------- scan ----------
def scan(bars):
    if len(bars) <= 71:
        return None
    x = Chart(bars)
    stage, start = pattern_a(x)
    stage_b = pattern_b(x)
    k = x.N - 1
    if start[k] is None:            # no spike above the 50-day average: look for one further down
        low_stage, low_start = pattern_a(x, A_LOW)
        if low_start[k] is not None:
            stage[k], start = low_stage[k] + " (below 50-day)", low_start
    sb, live = start[k], start[k] is not None
    low = min(x.L[k - 2:])
    r = dict(date=x.D[k], close=round(x.C[k], 4), patternA=stage[k], patternB=stage_b[k],
             bullsnort_today="yes" if snort(x, k) else "",
             spike_date=x.D[sb] if live else "",
             spike_volume_x=round(x.V[sb] / x.v50[sb - 1], 1) if live else "",
             gain_since_spike_close=round((x.C[k] / x.C[sb] - 1) * 100, 1) if live else "",
             vs_ema10=round((x.C[k] / x.e10[k] - 1) * 100, 1), vs_sma50=round((x.C[k] / x.m50[k] - 1) * 100, 1),
             vs_sma200=round((x.C[k] / x.m200[k] - 1) * 100, 1) if x.m200[k] else "",
             volume_vs_avg50=round(x.V[k] / x.v50[k - 1], 2) if x.v50[k - 1] else 0, adr=round(x.adr[k], 1),
             next_trigger=round(x.H[k], 4), highest_close_30d=round(max(x.C[-30:]), 4), low_3d=round(low, 4),
             stop_distance=round((1 - low / x.H[k]) * 100, 1), bars=x.N,
             avg_dollar_volume_m=round(x.dollars[k] / 1e6, 1))
    # best volume spike of the last 40 days that rose, even if it missed another rule
    def size(i):
        return x.V[i] / x.v50[i - 1] if x.C[i] > x.C[i - 1] and x.v50[i - 1] else 0
    best = max(range(max(51, x.N - 40), x.N), key=size)
    r["best_up_day"], r["best_up_volume_x"] = x.D[best], round(size(best), 1)
    r["best_up_gain"] = round((x.C[best] / x.C[best - 1] - 1) * 100, 1)
    return r


# ---------- run ----------
def tickers(path):
    text = re.sub(r"###[^,\n]*", "", open(path).read())
    return list(dict.fromkeys(t.strip() for t in re.split(r"[,\n]", text) if t.strip()))


def from_massive(wanted):
    """Whole market in one read. wanted = list of symbols, or None for every company share."""
    names = massive_prices.names()
    data = massive_prices.load(wanted, last=320)
    newest = massive_prices.stored_days()[-1]
    for sym in wanted or sorted(data):
        bars = data.get(sym)
        if wanted is None and (sym not in names or bars[-1][4] < MIN_PRICE):
            continue
        yield sym, bars, names.get(sym, "")
    print("Massive prices up to", max((b[-1][0] for b in data.values()), default=newest))


def main():
    args = sys.argv[1:]
    source = next((a for a in args if a in ("massive", "marketcrew")), "")
    args = [a for a in args if a != source]
    path = args[0] if args else os.path.join(HERE, "watchlist_deck.txt")
    if not source:
        source = "massive" if len(massive_prices.stored_days()) >= 80 else "marketcrew"
    rows, failed = [], []
    market = path == "all"
    if market and source != "massive":
        sys.exit("The whole market needs Massive's prices. Run:  python3 scanner/massive_prices.py update")
    wanted = None if market else []
    for full in [] if market else tickers(path):
        exch, _, sym = full.rpartition(":")
        if exch and exch not in ("NASDAQ", "NYSE", "AMEX"):
            failed.append((full, "not a US listing"))
        else:
            wanted.append(sym)
    if source == "massive":
        for sym, bars, name in from_massive(wanted):
            r = scan(bars) if bars else None
            if r and not (market and r["avg_dollar_volume_m"] < MIN_DOLLARS_M):
                rows.append(dict(symbol=sym, name=name, **r))
            elif not r and not market:
                failed.append((sym, f"only {len(bars)} days of history" if bars else "not found"))
        if rows:        # a stock that stopped trading must not look like a fresh hit
            newest = max(r["date"] for r in rows)
            failed += [(r["symbol"], "last price " + r["date"]) for r in rows if r["date"] < newest and not market]
            rows = [r for r in rows if r["date"] == newest]
    else:
        for sym in wanted:
            fresh = True
            try:
                bars, fresh = bars_for(sym)
                r = scan(bars)
                if r:
                    rows.append(dict(symbol=sym, name="", **r))
                else:
                    failed.append((sym, f"only {len(bars)} days of history" if bars else "not found"))
            except RateLimited as e:
                failed.append((sym, str(e) + ", stopped here"))
                break
            except Exception as e:
                failed.append((sym, str(e)[:90]))
            if fresh:
                time.sleep(PAUSE)
    if not rows:
        print("No prices came back.", failed[:5])
        return
    os.makedirs(OUT, exist_ok=True)
    name = "all_us" if market else os.path.splitext(os.path.basename(path))[0]
    out = os.path.join(OUT, f"{name}_{max(r['date'] for r in rows)}.csv")
    order = {"TRIGGER": 0, "PULLBACK": 1, "NEW": 2, "WAITING": 3, "": 4}
    rows.sort(key=lambda r: ("below" in r["patternA"], order[r["patternA"].split(" ")[0]], r["patternB"] == "",
                             -r["best_up_volume_x"]))
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    hits = [r for r in rows if r["patternA"] or r["patternB"] or r["bullsnort_today"]]
    print(f"{len(rows)} stocks scanned, {len(hits)} with a pattern, {len(failed)} without data. Saved: {out}")
    for r in hits:
        print("  ".join(f"{k}={r[k]}" for k in ("symbol", "close", "patternA", "patternB", "bullsnort_today", "spike_date",
              "spike_volume_x", "gain_since_spike_close", "vs_ema10", "vs_sma50", "volume_vs_avg50",
              "next_trigger", "highest_close_30d", "low_3d", "stop_distance", "avg_dollar_volume_m")))
    if failed:
        print("No data:", "; ".join(f"{s} ({why})" for s, why in failed))


if __name__ == "__main__":
    main()
