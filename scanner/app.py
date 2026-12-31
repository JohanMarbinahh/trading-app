#!/usr/bin/env python3
"""Both pages on this computer only:  python3 scanner/app.py  then open http://localhost:8765
Swing setups is at /, the chart trainer at /trainer/. Trainer answers are saved in scanner/results/votes_local.json."""
import json, os, re, subprocess, sys, threading, urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hours, massive_prices

ROOT = os.path.dirname(HERE)
VOTES = os.path.join(HERE, "results", "votes_local.json")
PORT, LOCK, WORK, MORE = 8765, threading.Lock(), threading.Lock(), threading.Lock()
MASSIVE = threading.Lock()
LOW = 200                   # fewer unseen charts than this, and a new batch is made while you keep clicking
HOSTS = {f"localhost:{PORT}", f"127.0.0.1:{PORT}"}


def votes():
    return json.load(open(VOTES)) if os.path.exists(VOTES) else []


def relearn():
    """Learn from the answers so far and sort the setups page by them. Runs beside the page, one at a time."""
    with WORK:
        for job in (["trainer.py", "learn", VOTES], ["build_page.py"]):
            if subprocess.run([sys.executable, os.path.join(HERE, job[0]), *job[1:]], stdout=subprocess.DEVNULL).returncode:
                return


def refill(answered):
    """Add charts when few are left, so the trainer never runs out."""
    path = os.path.join(ROOT, "trainer", "index.json")
    if not MORE.acquire(blocking=False):
        return
    try:
        ids = json.load(open(path)).get("deck", {}).get("ids", [])
        if ids and sum(not i.endswith("-2") and i not in answered for i in ids) < LOW:
            subprocess.run([sys.executable, os.path.join(HERE, "trainer.py"), "more"], stdout=subprocess.DEVNULL)
    finally:
        MORE.release()


class Page(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        path = path.split("?")[0].split("#")[0]
        path = "/chart.js" if path == "/trainer/chart.js" else path      # both pages share one chart
        self.directory = os.path.join(ROOT, "" if path.startswith("/trainer") else "page")
        out = super().translate_path(path)
        inside = os.path.realpath(out) + os.sep
        ok = any(inside.startswith(os.path.realpath(os.path.join(ROOT, d)) + os.sep) for d in ("page", "trainer"))
        return out if ok else os.path.join(ROOT, "page", "not-found")

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def answer(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def ours(self):
        """Only this computer's own pages may read or save, not other websites open in the browser."""
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in HOSTS and (origin is None or origin.split("//")[-1] in HOSTS)

    def do_GET(self):
        if not self.ours():
            return self.send_error(403)
        if self.path == "/votes":
            with LOCK:
                return self.answer(200, votes())
        if self.path.startswith("/hours?"):
            return self.minutes()
        super().do_GET()

    def minutes(self):
        """65-minute candles for one stock. One at a time, because the free plan allows 5 requests a minute."""
        if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            return self.send_error(403)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        try:
            with MASSIVE:
                got = hours.chart(*(q.get(k, [""])[0] for k in ("s", "from", "to")))
        except (massive_prices.Stop, massive_prices.NotAllowed) as e:
            return self.answer(502, {"error": str(e)})
        except ValueError:
            return self.send_error(400)
        self.answer(200, got)

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if self.path != "/votes" or not self.ours() or self.headers.get("Content-Type") != "application/json" or size > 2000:
            return self.send_error(403)
        try:
            v = json.loads(self.rfile.read(size))
            d = v["data"]
            if not re.fullmatch(r"[pc][0-9a-f]{10}(-2)?", v["id"]) or d["a"] not in ("yes", "no", "skip"):
                raise ValueError
            row = dict(id=v["id"], data=dict(a=d["a"], ms=int(d.get("ms", 0)), at=str(d.get("at", ""))[:30], set=str(d.get("set", ""))[:10],
                       **({"p": int(d["p"])} if "p" in d else {}), **({"force": True} if d.get("force") is True else {}), **({"open": True} if d.get("open") is True else {})))
        except (ValueError, KeyError, TypeError):
            return self.send_error(400)
        with LOCK:
            rows = [r for r in votes() if r["id"] != row["id"]] + [row]
            with open(VOTES + ".tmp", "w") as f:
                f.write("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]")
            os.replace(VOTES + ".tmp", VOTES)
        real = sum(r["id"][0] == "c" and not r["id"].endswith("-2") and r["data"]["a"] != "skip" for r in rows)
        if row["id"][0] == "c" and row["data"]["a"] != "skip" and real >= 40 and real % 10 == 0:
            threading.Thread(target=relearn, daemon=True).start()
        if row["id"][0] == "c" and len(rows) % 10 == 0:
            threading.Thread(target=refill, args=({r["id"] for r in rows},), daemon=True).start()
        self.answer(200, {"ok": True})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print(f"Open http://localhost:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Page).serve_forever()
