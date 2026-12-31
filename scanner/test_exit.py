#!/usr/bin/env python3
"""The one look at the newer months for "patience" (test_math2.py): sell at the first close below the 50-day average, not the
21-day. Same setups, same stop, at most 40 days, compared trade by trade.   python3 scanner/test_exit.py judge

Fixed before the look:  BETTER   the difference has z at least 1.64 (one idea, one look)
                        EARNS    BETTER, and the new way makes money after costs"""
import bisect, datetime, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules, trainer
import test_math as one, test_math2 as two
from test_upswings import bar, line, mean, spread

LOG = os.path.join(rules.os_dir, "results", "exit_log.txt")


def main():
    if "judge" not in sys.argv:
        sys.exit("Add 'judge' to take the look. It is meant to be taken once.")
    if os.path.exists(LOG):
        sys.exit("The look has been taken:\n" + open(LOG).read())
    data, _, days = trainer.prices()
    cut = trainer.split(days)
    traded = {b[0] for b in max(data.values(), key=len)}
    days = [d for d in days if d in traded]
    last = days[-trainer.AHEAD - 1]                                     # every trade has its full 40 days
    got = trainer.pool_map(two.stock, [(s, b, cut, last) for s, b in data.items() if len(b) > 75])
    rows = [q for _, r, _ in got for q in r]
    real, rand = [q for q in rows if q["kind"] != "random"], [q for q in rows if q["kind"] == "random"]
    t, r = two.paired(real, "slow"), two.paired(rand, "slow")
    new, old = [(q["d"], q["slow"]) for q in real], [(q["d"], q["r"]) for q in real]
    better = two.score(t) >= bar(1)
    earns = better and mean(new) > 0
    print(f"{len(real)} setups, {cut} to {last}\n{line('sold below the 50-day', new)}\n{line('sold below the 21-day (today)', old)}")
    print(f"  difference {spread(t)[0]:+.3f}R a trade, z {two.score(t):+.1f}   BETTER: {'yes' if better else 'no'}   EARNS: {'yes' if earns else 'no'}")
    print("  by kind: " + ", ".join(f"{k} {mean([(q['d'], q['r']) for q in v]):+.2f}R to {mean([(q['d'], q['slow']) for q in v]):+.2f}R (z {two.score(two.paired(v, 'slow')):+.1f}, {len(v)})"
                                    for k in ("pullback", "tight", "near") for v in [[q for q in real if q["kind"] == k]]))
    print(line("random days, 50-day", [(q["d"], q["slow"]) for q in rand])); print(line("random days, 21-day", [(q["d"], q["r"]) for q in rand]))
    print(f"  random days, difference {spread(r)[0]:+.3f}R, z {two.score(r):+.1f}")
    m = {}
    for q in real:
        m.setdefault(q["d"][:7], []).append(q)
    print("  by month: " + ", ".join(f"{k} {spread(two.paired(v, 'slow'))[0]:+.2f} ({len(v)})" for k, v in sorted(m.items())))
    with open(LOG, "a") as f:
        f.write(f"{datetime.date.today()} {cut} to {last}: {len(real)} setups, 50-day {mean(new):+.3f}R, 21-day {mean(old):+.3f}R, difference "
                f"{spread(t)[0]:+.3f}R z {two.score(t):+.2f}. better {better}, earns {earns}\n")


if __name__ == "__main__":
    main()
