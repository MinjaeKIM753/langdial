"""Compare each feature with the plain language, on the same tasks.

python analyze.py            print the tables
"""
import collections
import glob
import json
import random

from langdial.agent import PRICES

CONDS = ["base", "types", "angle", "needs", "contracts", "errors"]
SMALL = "calc csv semver json template sheet schedule diff glob invoice vm booking regex markdown cache include rotate cached rates notify".split()


def load():
    rows = {}
    for f in sorted(glob.glob("results/*.jsonl")):
        for line in open(f):
            r = json.loads(line)
            rows[r["model"], r["cond"], r["task"], r["rep"]] = r
    return list(rows.values())


def price(r):
    """Cost with every input token at full price, so that lucky cache hits do not count as a saving."""
    p = PRICES[r["model"]]
    return ((r["in"] + r["cached"]) * p[0] + r["out"] * p[2]) / 1e6


def table(rows):
    """Per condition: pass rate, first-run rate, runs, tokens, cost, check failures. Every task counts the same."""
    out = {}
    for c in CONDS:
        by = collections.defaultdict(list)
        for r in rows:
            if r["cond"] == c:
                by[r["task"]].append(r)
        if not by:
            continue
        m = lambda f: sum(sum(map(f, v)) / len(v) for v in by.values()) / len(by)
        out[c] = {"n": sum(map(len, by.values())), "pass": m(lambda r: r["passed"]), "first": m(lambda r: r["outcomes"][:1] == ["ok"]),
                  "runs": m(lambda r: r["runs"]), "out": m(lambda r: r["out"]), "cost": m(price),
                  "check": m(lambda r: r["outcomes"].count("check")), "violations": sum(bool(r["violations"]) for r in rows if r["cond"] == c)}
    return out


def boot(rows, cond, f, ratio, n=2000):
    """95% interval of cond minus base (or cond over base), resampling tasks and then runs within a task."""
    rnd = random.Random(1)
    by = collections.defaultdict(lambda: {"base": [], cond: []})
    for r in rows:
        if r["cond"] in ("base", cond):
            by[r["task"]][r["cond"]].append(f(r))
    tasks, vals = [t for t in by if by[t]["base"] and by[t][cond]], []
    for _ in range(n):
        a = b = 0
        for t in rnd.choices(tasks, k=len(tasks)):
            x, y = by[t]["base"], by[t][cond]
            a += sum(rnd.choices(x, k=len(x))) / len(x)
            b += sum(rnd.choices(y, k=len(y))) / len(y)
        vals.append(b / a - 1 if ratio else (b - a) / len(tasks))
    vals.sort()
    return vals[int(n * .025)], vals[int(n * .975)]


if __name__ == "__main__":
    rows = load()
    for kind, keep in (("changes to the shop", lambda t: t not in SMALL), ("small programs", lambda t: t in SMALL)):
        for model in sorted({r["model"] for r in rows}):
            rs = [r for r in rows if r["model"] == model and keep(r["task"])]
            if not rs:
                continue
            print(f"\n{kind}: {model}")
            t = table(rs)
            for c, v in t.items():
                line = f"  {c:10} n {v['n']:4} pass {v['pass']:5.1%} first {v['first']:5.1%} runs {v['runs']:.2f} check {v['check']:.2f} out {v['out']:6.0f} cost {v['cost']:.4f} viol {v['violations']}"
                if c != "base":
                    p, q = boot(rs, c, lambda r: r["passed"], False), boot(rs, c, price, True)
                    line += f" | pass {v['pass'] - t['base']['pass']:+.1%} [{p[0]:+.1%}, {p[1]:+.1%}] cost {v['cost'] / t['base']['cost'] - 1:+.0%} [{q[0]:+.0%}, {q[1]:+.0%}]"
                print(line)
    print("\ntotal", len(rows), "runs, $%.2f" % sum(r["cost"] for r in rows))
