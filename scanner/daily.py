#!/usr/bin/env python3
"""The daily update:  python3 scanner/daily.py
Fetches the latest closing prices, sorts out today's setups for the page and adds new charts to the trainer.
Each step stands by itself: if one fails, the others still run, and the summary says which one failed."""
import fcntl, json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NEW_CHARTS, ENOUGH = 100, 3000      # new trainer charts a day, unless this many are still unseen


def run(name, *job):
    p = subprocess.run([sys.executable, os.path.join(HERE, job[0]), *job[1:]], capture_output=True, text=True)
    tail = (p.stdout if p.returncode == 0 else p.stderr or p.stdout).strip().split("\n")[-1][:200]
    print(f"{'ok    ' if p.returncode == 0 else 'FAILED'} {name}: {tail}", flush=True)
    return p.returncode == 0


def main():
    lock = open(os.path.join(HERE, "results", "daily.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("Another daily update is already running.")
    if subprocess.run(["pgrep", "-f", "massive_prices.py update"], capture_output=True).returncode == 0:
        sys.exit("A price download is already running. Try again when it is done.")
    good = run("US prices", "massive_prices.py", "update")
    good &= run("Swedish prices", "eodhd_prices.py", "update")
    votes = os.path.join(HERE, "results", "votes_local.json")
    rows = json.load(open(votes)) if os.path.exists(votes) else []
    real = [r for r in rows if r["id"][0] == "c" and not r["id"].endswith("-2") and r["data"]["a"] != "skip"]
    if len(real) >= 40:
        good &= run("your taste", "trainer.py", "learn", votes)
    good &= run("setups page", "build_page.py")
    if run("65-minute prices", "hours.py", "update"):       # only an extra: without them the page still works
        good &= run("setups page with 65-minute prices", "build_page.py")
    deck = json.load(open(os.path.join(ROOT, "trainer", "index.json"))).get("deck", {}).get("ids", [])
    done = {r["id"] for r in rows}
    unseen = sum(not i.endswith("-2") and i not in done for i in deck)
    if deck and unseen < ENOUGH:
        good &= run("new trainer charts", "trainer.py", "more", str(NEW_CHARTS))
    A = json.load(open(os.path.join(ROOT, "page", "setups.json")))
    M = json.load(open(os.path.join(ROOT, "page", "market.json")))
    pick = lambda q: ", ".join(a["s"] for a in A if a["state"] == q) or "none"
    print(f"\nPrices up to {M['date']}\nTriggered and still near the 10 EMA: {pick('buy')}\nWaiting for the trigger: {pick('wait')}\nTrainer answers so far: {len(real)}, unseen charts before today's batch: {unseen}")
    if M.get("test"):
        print("Two-year test, say this with every list of stocks: " + M["test"])
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
