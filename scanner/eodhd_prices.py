#!/usr/bin/env python3
"""Daily prices for Swedish stocks from EODHD's free plan (20 stocks a day, one year of history).

  python3 scanner/eodhd_prices.py update    fetches every stock in watchlist_se.txt, once a day at most

The key is read from the macOS Keychain (item "eodhd-api-key") or from EODHD_API_KEY. EODHD only accepts it
inside the address of the request, so addresses are never printed. The terms allow personal use only.
"""
import datetime as dt, json, os, re, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.environ.get("EODHD_STORE") or os.path.join(HERE, "eodhd")
LIMIT = 20


def key():
    k = os.environ.get("EODHD_API_KEY")
    if not k:
        r = subprocess.run(["security", "find-generic-password", "-s", "eodhd-api-key", "-w"],
                           capture_output=True, text=True)
        k = r.stdout.strip() if r.returncode == 0 else ""
    return k


def symbols():
    text = re.sub(r"###[^,\n]*", "", open(os.path.join(HERE, "watchlist_se.txt")).read())
    return [t.strip().rpartition(":")[2] for t in re.split(r"[,\n]", text) if t.strip()]


def fetch(sym, k, exchange="ST"):
    first = (dt.date.today() - dt.timedelta(days=364)).isoformat()
    q = urllib.parse.urlencode({"api_token": k, "fmt": "json", "from": first})
    try:
        with urllib.request.urlopen(f"https://eodhd.com/api/eod/{urllib.parse.quote(sym)}.{exchange}?{q}", timeout=40) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:     # "from None" keeps the address, and so the key, out of error texts
        raise RuntimeError({401: "EODHD did not accept the key", 402: "the free plan's 20 calls are used up for today",
                            403: "not included in the free plan", 404: "not found"}.get(e.code, f"error {e.code}")) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError):
        raise RuntimeError("no usable answer") from None


def update():
    k = key()
    if not k:
        sys.exit('No key found. Save it with:  security add-generic-password -U -a "$USER" -s eodhd-api-key -w')
    os.makedirs(STORE, exist_ok=True)
    done, failed = 0, []
    for s in symbols()[:LIMIT]:
        path = os.path.join(STORE, s + ".json")
        old = json.load(open(path)) if os.path.exists(path) else {}
        if old and dt.date.fromtimestamp(os.path.getmtime(path)) == dt.date.today():
            continue
        try:
            rows = fetch(s, k)
        except RuntimeError as e:
            failed.append(f"{s} ({e})")
            if "key" in str(e) or "used up" in str(e):
                break
            continue
        if not rows:
            failed.append(f"{s} (no prices)")
            continue
        for r in rows:
            if all(r.get(f) for f in ("open", "high", "low", "close")) and r.get("volume") is not None:
                old[r["date"]] = [r["open"], r["high"], r["low"], r["close"], r.get("adjusted_close") or r["close"], r["volume"]]
        json.dump(old, open(path, "w"))
        done += 1
        time.sleep(0.5)
    print(f"{done} Swedish stocks updated." + (" Failed: " + ", ".join(failed) if failed else ""))


def load():
    """{symbol: [[date, open, high, low, close, volume], ...]}, corrected for splits and dividends."""
    out = {}
    for s in symbols():
        path = os.path.join(STORE, s + ".json")
        if os.path.exists(path):
            d = json.load(open(path))
            out[s] = [[day, *(v * b[4] / b[3] for v in b[:4]), b[5]] for day, b in sorted(d.items())]
    return out


if __name__ == "__main__":
    update() if sys.argv[1:] == ["update"] else print(__doc__)
