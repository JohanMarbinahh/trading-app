#!/usr/bin/env python3
"""Keeps the online chart trainer and this computer in step. The trainer online is the one in daily use.
python3 scanner/online.py answers FILE   take in the answers given online. FILE holds one document per line: {id, data, ...}
python3 scanner/online.py changed        print the trainer files that are newer here than online, ready for publishing
python3 scanner/online.py done           remember that those files are online now. Only after the publishing worked"""
import hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VOTES, SEEN = (os.path.join(HERE, "results", f) for f in ("votes_local.json", "online.json"))


def save(path, text):
    with open(path + ".tmp", "w") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def clean(row):
    """Only the fields the trainer writes, in the form it writes them. Anything else is dropped."""
    d = row["data"]
    if not re.fullmatch(r"[pc][0-9a-f]{10}(-2)?", row["id"]) or d["a"] not in ("yes", "no", "skip"):
        raise ValueError
    at = str(d.get("at", ""))
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT[\d:.]{5,15}Z", at):
        raise ValueError
    return dict(id=row["id"], data=dict(a=d["a"], ms=int(d.get("ms", 0)), at=at, set="practice" if d.get("set") == "practice" else "deck",
                **({"p": int(d["p"])} if d.get("p") is not None else {}), **{k: True for k in ("force", "open") if d.get(k) is True}))


def answers(path):
    mine = {r["id"]: r for r in json.load(open(VOTES))} if os.path.exists(VOTES) else {}
    before, new, bad = len(mine), 0, 0
    for line in open(path):
        if not line.strip():
            continue
        try:
            r = clean(json.loads(line))
        except (ValueError, KeyError, TypeError):
            bad += 1
            continue
        old = mine.get(r["id"])
        if old is None or r["data"]["at"] > old["data"]["at"] or (r["data"]["at"] == old["data"]["at"] and r != old):
            new += old is None or old["data"]["a"] != r["data"]["a"]
            mine.pop(r["id"], None)
            mine[r["id"]] = r
    if bad and not new and len(mine) == before == 0:
        sys.exit("Nothing in the file could be read as answers.")
    rows = sorted(mine.values(), key=lambda r: r["data"]["at"])
    save(VOTES, "[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]")
    real = sum(r["id"][0] == "c" and not r["id"].endswith("-2") and r["data"]["a"] != "skip" for r in rows)
    print(f"{new} new or changed answers, {real} yes and no answers in all" + (f", {bad} lines could not be read" if bad else ""))


def files():
    t = os.path.join(ROOT, "trainer")
    out = {f: os.path.join(t, f) for f in sorted(os.listdir(t)) if re.fullmatch(r"index\.(html|json)|[cp]\d\d+\.json", f)}
    out["chart.js"] = os.path.join(ROOT, "page", "chart.js")
    return {k: (p, hashlib.sha256(open(p, "rb").read()).hexdigest()) for k, p in out.items()}


def main():
    job = sys.argv[1:2]
    if job == ["answers"] and len(sys.argv) == 3:
        return answers(sys.argv[2])
    if job == ["changed"]:
        seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}
        now = files()
        save(SEEN + ".next", json.dumps({k: h for k, (_, h) in now.items()}))
        print(json.dumps([{"as": k, "path": p} for k, (p, h) in now.items() if seen.get(k) != h], indent=1))
        return
    if job == ["done"]:
        os.replace(SEEN + ".next", SEEN)                # what "changed" listed, not what may have been added since
        return print("Noted.")
    sys.exit(__doc__)


if __name__ == "__main__":
    main()
