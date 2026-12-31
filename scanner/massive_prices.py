#!/usr/bin/env python3
"""Downloads daily prices for all US stocks from Massive's free plan and stores them on this computer.

  python3 scanner/massive_prices.py check     tests your key with one request
  python3 scanner/massive_prices.py update    fetches every missing day, newest first

The free plan allows 5 requests a minute and two years of history. One request returns one day for the
whole market, so the first download takes roughly two hours. It can be stopped and started again at any
time. After that, a daily update takes about a minute.

The key is read from the macOS Keychain (item "massive-api-key") or from MASSIVE_API_KEY. It is sent only
to Massive, in a header, and is never printed or written to a file.
"""
import csv, datetime as dt, glob, gzip, io, json, os, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.environ.get("MASSIVE_STORE") or os.path.join(HERE, "massive")
BASE = os.environ.get("MASSIVE_BASE") or "https://api.massive.com"
PAUSE = float(os.environ.get("MASSIVE_PAUSE") or 12.5)   # 5 requests a minute
YEARS = 2
_last = [0.0]


class Stop(Exception):
    pass


class NotAllowed(Exception):
    pass


def key():
    k = os.environ.get("MASSIVE_API_KEY")
    if not k:
        r = subprocess.run(["security", "find-generic-password", "-s", "massive-api-key", "-w"],
                           capture_output=True, text=True)
        k = r.stdout.strip() if r.returncode == 0 else ""
    if not k:
        raise Stop('No key found. Save it with:  security add-generic-password -U -a "$USER" -s massive-api-key -w')
    return k


def get(path, **params):
    url = path if path.startswith("http") else BASE + path
    if not url.startswith(BASE + "/"):
        raise Stop("refusing to send the key to another address")
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for attempt in range(5):
        time.sleep(max(0, _last[0] + PAUSE - time.time()))
        _last[0] = time.time()
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + key(),
                                                   "User-Agent": "daily-pattern-scan/1.0"})
        try:
            return json.loads(urllib.request.urlopen(req, timeout=90).read())
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise Stop("Massive did not accept the key (401). Check that you copied all of it.")
            if e.code == 403:
                raise NotAllowed("not included in this plan")
            if e.code != 429 and e.code < 500:
                raise Stop(f"Massive answered with error {e.code}")
            wait = 60
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            wait = 20
        print(f"  waiting {wait} seconds before trying again", flush=True)
        time.sleep(wait if PAUSE >= 1 else 0.01)
    raise Stop("No contact with Massive after 5 tries. Run the same command again later.")


def pages(path, **params):
    out, r = [], get(path, **params)
    while True:
        out += r.get("results") or []
        if not r.get("next_url"):
            return out
        r = get(r["next_url"])


def save(name, data):
    os.makedirs(STORE, exist_ok=True)
    tmp = os.path.join(STORE, name + ".part")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, os.path.join(STORE, name))


def age_days(name):
    p = os.path.join(STORE, name)
    return (time.time() - os.path.getmtime(p)) / 86400 if os.path.exists(p) else 1e9


def update():
    today = dt.date.today()
    first = today - dt.timedelta(days=365 * YEARS - 3)
    if age_days("splits.json") > 0.5:
        rows = pages("/stocks/v1/splits", **{"execution_date.gte": first.isoformat(), "limit": 5000})
        save("splits.json", json.dumps([[r["ticker"], r["execution_date"], r["split_from"], r["split_to"]]
                                        for r in rows]).encode())
        print(f"{len(rows)} splits stored", flush=True)
    if age_days("names.json") > 7:
        names = {}
        for kind in ("CS", "ADRC"):     # common stocks and foreign companies listed in the US
            for r in pages("/v3/reference/tickers", market="stocks", active="true", type=kind, limit=1000):
                names[r["ticker"]] = r.get("name", "")
        save("names.json", json.dumps(names).encode())
        print(f"{len(names)} company names stored", flush=True)
    if age_days("delisted.json") > 30:  # needed for an honest test: losers that disappeared count too
        gone = {}
        for kind in ("CS", "ADRC"):
            for r in pages("/v3/reference/tickers", market="stocks", active="false", type=kind, limit=1000):
                if (r.get("delisted_utc") or "9999")[:10] >= first.isoformat():
                    gone[r["ticker"]] = r.get("name", "")
        save("delisted.json", json.dumps(gone).encode())
        print(f"{len(gone)} delisted companies stored", flush=True)
    days, d = [], today - dt.timedelta(days=1)
    while d >= first:
        if d.weekday() < 5 and not os.path.exists(os.path.join(STORE, d.isoformat() + ".csv.gz")):
            days.append(d)
        d -= dt.timedelta(days=1)
    print(f"{len(days)} days to fetch, about {max(1, round(len(days) * PAUSE / 60))} minutes", flush=True)
    done = 0
    for d in days:
        try:
            r = get("/v2/aggs/grouped/locale/us/market/stocks/" + d.isoformat(), adjusted="false")
        except NotAllowed:
            if (today - d).days <= 4:
                print(f"  {d} is not released yet", flush=True)
                continue
            print(f"  the plan's history ends after {d}", flush=True)
            break
        rows = r.get("results") or []
        if not rows and (today - d).days <= 4:
            continue                    # may simply not be ready, so ask again next time
        buf = io.StringIO()
        w = csv.writer(buf)
        for x in rows:
            if all(x.get(k) for k in "ohlc"):
                w.writerow([x["T"], x["o"], x["h"], x["l"], x["c"], int(x.get("v") or 0)])
        save(d.isoformat() + ".csv.gz", gzip.compress(buf.getvalue().encode()))   # empty file = holiday
        done += 1
        if done % 20 == 0:
            print(f"  {done} of {len(days)} days done", flush=True)
    print(f"Finished: {done} new days, {len(stored_days())} days stored in all", flush=True)


def stored_days():
    return sorted(os.path.basename(p)[:10] for p in glob.glob(os.path.join(STORE, "2*.csv.gz")))


def load(symbols=None, last=None):
    """{symbol: [[date, open, high, low, close, volume], ...]}, corrected for splits. last = newest N days."""
    want = set(symbols) if symbols else None
    out = {}
    days = stored_days()
    for day in days[-last:] if last else days:
        with gzip.open(os.path.join(STORE, day + ".csv.gz"), "rt") as f:
            for s, o, h, l, c, v in csv.reader(f):
                if want is None or s in want:
                    out.setdefault(s, []).append([day, float(o), float(h), float(l), float(c), float(v)])
    path = os.path.join(STORE, "splits.json")
    newest = days[-1] if days else ""
    for s, day, old, new in json.load(open(path)) if os.path.exists(path) else []:
        if s in out and day <= newest and old and new:      # a split that has not happened yet is ignored
            for b in out[s]:
                if b[0] < day:
                    for i in (1, 2, 3, 4):
                        b[i] *= old / new
                    b[5] *= new / old
    return out


def names(file="names.json"):
    path = os.path.join(STORE, file)
    return json.load(open(path)) if os.path.exists(path) else {}


if __name__ == "__main__":
    try:
        cmd = sys.argv[1] if len(sys.argv) > 1 else ""
        if cmd == "check":
            r = get("/stocks/v1/splits", limit=1)
            print("The key works." if r.get("status") == "OK" else "Unexpected answer from Massive.")
        elif cmd == "update":
            update()
        else:
            print(__doc__)
    except (Stop, NotAllowed) as e:
        sys.exit(str(e))
    except KeyboardInterrupt:
        sys.exit("\nStopped. Run the same command again to continue where it left off.")
