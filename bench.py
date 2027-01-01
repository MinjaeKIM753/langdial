"""Run the experiment. Finished runs are skipped, so it can be stopped and started again.

python bench.py --models gpt-6-luna --reps 5 --out results/gpt-6-luna.jsonl --budget 5
"""
import argparse
import json
import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from langdial.agent import CONDITIONS, solve
from langdial.tasks import TASKS

a = argparse.ArgumentParser()
a.add_argument("--models", nargs="+", required=True)
a.add_argument("--conds", nargs="+", default=list(CONDITIONS))
a.add_argument("--tasks", nargs="+", default=[t.id for t in TASKS])
a.add_argument("--reps", type=int, default=5)
a.add_argument("--out", required=True)
a.add_argument("--budget", type=float, required=True, help="stop starting new runs after this many dollars")
a.add_argument("--workers", type=int, default=16)
a.add_argument("--minutes", type=float, default=1000, help="stop starting new runs after this long")
a = a.parse_args()

key = lambda r: (r["model"], r["cond"], r["task"], r["rep"])
done, spent, lock, t0, errors = set(), 0.0, threading.Lock(), time.time(), 0
if os.path.exists(a.out):
    for line in open(a.out):
        r = json.loads(line)
        done.add(key(r))
        spent += r["cost"]
jobs = [(m, c, t, n) for n in range(a.reps) for m in a.models for c in a.conds for t in a.tasks if (m, c, t, n) not in done]
random.Random(1).shuffle(jobs)
jobs.sort(key=lambda j: j[3])


def one(job):
    global spent, errors
    if spent >= a.budget or time.time() - t0 > a.minutes * 60 or errors >= 15:
        return
    try:
        r = solve(*job)
    except Exception as e:
        with lock:
            errors += 1
            print("failed", *job, type(e).__name__, str(e)[:200], flush=True)
        return
    with lock:
        spent += r["cost"]
        with open(a.out, "a") as f:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
with ThreadPoolExecutor(a.workers) as pool:
    list(pool.map(one, jobs))
n = sum(1 for _ in open(a.out)) if os.path.exists(a.out) else 0
print(f"{n} runs on file, ${spent:.2f} spent, {errors} failed, {time.time() - t0:.0f}s")
