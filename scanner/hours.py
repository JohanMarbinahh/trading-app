#!/usr/bin/env python3
"""65-minute candles for the charts, six a trading day from 9:30 to 16:00 New York time. US stocks only.

  python3 scanner/hours.py index     the S&P 500 (the SPY fund), needed for the RS line. About 4 minutes the first time
  python3 scanner/hours.py update    the interesting stocks on the setups page, one request each

One request returns about 50 trading days for one stock, and the free plan allows 5 requests a minute. All other stocks
are therefore fetched when you press "65 min" on this computer (see app.py), and then kept in scanner/hours/."""
import datetime as dt, json, os, re, sys, time, urllib.parse
from zoneinfo import ZoneInfo
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import massive_prices as m

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.path.join(HERE, "hours")
INDEX = os.path.join(STORE, "index.json")
NOW = os.path.join(STORE, "now")
NEW_YORK = ZoneInfo("America/New_York")
SPAN, STEP = 50, 65         # trading days in a chart, minutes in a candle


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w") as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(path + ".tmp", path)


def read(path):
    return json.load(open(path)) if os.path.exists(path) else None


def fetch(sym, start, end):
    """[[date, candle 0-5, open, high, low, close, volume]], oldest first, from one request."""
    r = m.get(f"/v2/aggs/ticker/{urllib.parse.quote(sym)}/range/5/minute/{start}/{end}", adjusted="true", sort="desc", limit=50000)
    out = {}
    for b in reversed(r.get("results") or []):
        t = dt.datetime.fromtimestamp(b["t"] / 1000, NEW_YORK)
        k = (t.hour * 60 + t.minute - 570)
        if not 0 <= k < 390:
            continue                        # before the opening bell or after the close
        q = out.setdefault((t.date().isoformat(), k // STEP), [b["o"], b["h"], b["l"], b["c"], 0])
        q[1], q[2], q[3], q[4] = max(q[1], b["h"]), min(q[2], b["l"]), b["c"], q[4] + b["v"]
    if r.get("next_url") and out:           # the answer was cut off, so its first day is not complete
        first = min(out)[0]
        out = {k: v for k, v in out.items() if k[0] != first}
    return [[*k, *out[k]] for k in sorted(out)]


def update_index():
    have, days = read(INDEX) or {}, m.stored_days()
    missing = [d for d in days if d + "/0" not in have]
    while missing:
        end = missing[-1]
        start = max(missing[0], (dt.date.fromisoformat(end) - dt.timedelta(days=42)).isoformat())
        got = fetch("SPY", start, end)
        have.update({f"{b[0]}/{b[1]}": b[5] for b in got})
        put(INDEX, dict(sorted(have.items())))
        left = [d for d in missing if d < start]
        print(f"S&P 500: {start} to {end}, {len({b[0] for b in got})} days, {len(left)} left", flush=True)
        missing = left
    return have


def view(sym, start, end):
    """What a chart needs. t = day number * 10 + candle, rs = the price divided by the S&P 500."""
    bars, idx = fetch(sym, start, end), read(INDEX) or {}
    days = sorted({b[0] for b in bars})
    n = {d: i for i, d in enumerate(days)}
    r = lambda v: round(v, 2 if v >= 1 else 4)
    out = dict(days=days, t=[n[b[0]] * 10 + b[1] for b in bars], **{k: [r(b[j]) for b in bars] for k, j in zip("ohlc", range(2, 6))},
               v=[int(b[6]) for b in bars])
    if bars and all(f"{d}/0" in idx for d in days):
        last, rs = None, []
        for b in bars:
            last = idx.get(f"{b[0]}/{b[1]}", last)
            rs.append(b[5] / last)
        out["rs"] = [float(f"{100 * v / rs[-1]:.5g}") for v in rs]
    return out


def chart(sym, start, end):
    """For the local page: from this computer if it was fetched before."""
    if not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,9}", sym) or not all(re.fullmatch(r"\d{4}-\d\d-\d\d", d) for d in (start, end)):
        raise ValueError("not a stock or a date")
    if not 0 <= (dt.date.fromisoformat(end) - dt.date.fromisoformat(start)).days <= 200:
        raise ValueError("too long")
    path = os.path.join(STORE, f"{sym}_{start}_{end}.json")
    got = read(path)
    if got is None:
        got = view(sym, start, end)
        if got["t"]:
            put(path, got)
    return got


def update():
    rows = json.load(open(os.path.join(HERE, "..", "page", "setups.json")))
    want = [q["s"] for q in rows if q["state"] in ("buy", "wait") and q["cur"] == "USD"]
    days = m.stored_days()
    end, start, n, bad = days[-1], days[-SPAN], 0, []
    update_index()
    for s in want:
        path = os.path.join(NOW, s + ".json")
        if (read(path) or {}).get("asof") != end:
            v = view(s, start, end)
            if not v["t"]:
                bad.append(s)
                continue
            put(path, dict(asof=end, **v))
            n += 1
    for folder in (NOW, STORE):             # old files: stocks that left the list, and charts nobody looked at for two weeks
        for f in os.listdir(folder):
            p = os.path.join(folder, f)
            if f.endswith(".json") and f != "index.json" and ((folder == NOW and f[:-5] not in want) or
                                                             (folder == STORE and time.time() - os.path.getmtime(p) > 14 * 86400)):
                os.remove(p)
    print(f"65-minute prices up to {end}: {n} stocks fetched, {len(want) - n - len(bad)} already here" + (f", nothing for {', '.join(bad)}" if bad else ""))


if __name__ == "__main__":
    try:
        {"index": update_index, "update": update}[sys.argv[1] if len(sys.argv) > 1 else "update"]()
    except (m.Stop, m.NotAllowed) as e:
        sys.exit(str(e))
