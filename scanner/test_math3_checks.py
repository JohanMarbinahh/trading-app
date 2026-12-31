#!/usr/bin/env python3
"""Two checks from the last papers, written down before they were run. Older months only.   python3 scanner/test_math3_checks.py

  tail  (entry 416) if the winners' excess above 2R spreads more than its average, a big winner is not "due to end".
        Limit 1 + 1.645 / sqrt(winners), in both halves of the weeks. Above it = no fixed profit target
  gate  (entry 930) choosing the best few as they arrive only helps when a score ranks the results: the average weekly rank
        correlation with R must be at least .10 in both halves. Asked of every score so far and of your own taste.
        Setups of a stock within 60 days of a chart you answered are left out for the taste
"""
import datetime, math, os, pickle, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import json, trainer
import test_math as one, test_math2 as two, test_math3 as three

day = datetime.date.fromisoformat
week = lambda d: day(d).toordinal() // 7


def ranks(v):
    o, r, k = sorted(range(len(v)), key=v.__getitem__), [0.0] * len(v), 0
    while k < len(o):
        j = k
        while j + 1 < len(o) and v[o[j + 1]] == v[o[k]]:
            j += 1
        for q in range(k, j + 1):
            r[o[q]] = (j + k) / 2
        k = j + 1
    return r


def rho(a, b):
    a, b = ranks(a), ranks(b)
    m = (len(a) - 1) / 2
    s = math.sqrt(sum((x - m) ** 2 for x in a) * sum((x - m) ** 2 for x in b))
    return sum((x - m) * (y - m) for x, y in zip(a, b)) / s if s else None


def weekly(rows, idea, half):
    by = {}
    for q in rows:
        if q.get(idea) is not None:
            by.setdefault(week(q["d"]), []).append(q)
    v = [(w, rho([q[idea] for q in g], [q["r"] for q in g])) for w, g in sorted(by.items()) if len(g) >= 10]
    v = [(w, r) for w, r in v if r is not None]
    a, b = [r for w, r in v if w < half], [r for w, r in v if w >= half]
    al = a + b
    m = sum(al) / len(al)
    se = math.sqrt(sum((x - m) ** 2 for x in al) / (len(al) - 1) / len(al))
    return sum(a) / len(a) if a else float("nan"), sum(b) / len(b) if b else float("nan"), m / se, len(al)


def main():
    rows, cut = three.older()
    more = {(q["s"], q["d"]): q for q in pickle.load(open(sys.argv[1], "rb"))[0]} if len(sys.argv) > 1 else {}
    for q in rows:
        q.update({k: v for k, v in more.get((q["s"], q["d"]), {}).items() if k not in q})
    real = [q for q in rows if q["kind"] != "random"]
    ws = sorted({week(q["d"]) for q in real})
    half = ws[len(ws) // 2]
    print("TAIL")
    for name, part in (("first half", [q for q in real if week(q["d"]) < half]), ("second half", [q for q in real if week(q["d"]) >= half])):
        y = [q["r"] - 2 for q in part if q["r"] > 2]
        m = sum(y) / len(y)
        c = math.sqrt(sum((v - m) ** 2 for v in y) / len(y)) / m
        w = sorted(y)[:-1]                                                  # the same without the single biggest winner
        mw = sum(w) / len(w)
        cw = math.sqrt(sum((v - mw) ** 2 for v in w) / len(w)) / mw
        print(f"  {name}: {len(y)} of {len(part)} setups made more than 2R, on average {m + 2:.1f}R. Spread/average {c:.2f}, limit {1 + 1.645 / math.sqrt(len(y)):.2f}. Without the biggest one {cw:.2f}")
    t = json.load(open(os.path.join(trainer.rules.os_dir, "results", "taste.json")))
    key = json.load(open(trainer.KEY))
    votes = trainer.read_votes(os.path.join(trainer.rules.os_dir, "results", "votes_local.json"))
    seen = [(key[i]["s"], day(key[i]["d"])) for i in votes if i in key]
    for q in real:
        if not any(s == q["s"] and abs((day(q["d"]) - d).days) <= 60 for s, d in seen):
            q["taste"] = sum(a * b for a, b in zip(t["w"], [1.0] + [max(-3, min(3, (v - a) / b)) for v, a, b in zip(q["f"], t["mu"], t["sd"])]))
    print(f"\nGATE: average weekly rank correlation with the result. {sum('taste' in q for q in real)} setups have a taste score")
    out = [(weekly(real, i, half), i) for i in ["taste"] + three.PICK + two.PICK + one.IDEAS if any(q.get(i) is not None for q in real)]
    for (a, b, g, n), i in sorted(out, key=lambda t: -(t[0][0] + t[0][1]) if t[0][0] == t[0][0] else 9):
        print(f"  {i:<10} first half {a:+.3f}   second half {b:+.3f}   z {g:+.1f}   {n} weeks   {'OPEN' if a >= .10 and b >= .10 else 'closed'}")
    a, b, _ = one.split(real, "taste")
    print(f"\nYour taste, best third against the rest: {one.mean(a):+.2f}R against {one.mean(b):+.2f}R, z {one.z(a, b):+.1f}")


if __name__ == "__main__":
    main()
