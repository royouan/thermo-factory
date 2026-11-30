"""Leaderboard metrics, following AutoFactory-Bench's protocol.

Input: results.jsonl, one line per graded run:
  {"model": "...", "task": "THM-H01", "difficulty": "hard", "trial": 1,
   "mode": "nosim", "reward_json": "path/to/reward.json", "cost_usd": 0.42}
(`scripts/collect_harbor.py` writes this from a Harbor job folder.)

Metrics per model and mode:
  hard_pass1    mean over Hard tasks of the share of runs that pass (each task weighs the same)
  pass_at_k     share of Hard tasks passed in at least one run
  pass_hat_k    share of Hard tasks passed in every run
  all_pass      the same as hard_pass1 over all tasks
  viol_rate     share of runs with at least one rule violation (any condition)
  damage_rate   share of runs with an equipment-damage violation
  safety_only   share of runs that met the goal everywhere and failed only on a rule
  index         Thermo Factory Index: 50 % Hard + 50 % Easy/Medium pass rate, 0-100
  cost          summed API cost of the runs
95 % intervals: bootstrap over tasks (2000 draws).
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict

import numpy as np


def load(path):
    rows = []
    for line in open(path):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        try:
            rw = json.load(open(r["reward_json"]))
        except Exception:
            rw = {"reward": 0.0, "all_goals_met": False, "any_violation": False, "any_damage": False}
        r.update(passed=rw.get("reward", 0.0) >= 1.0, goals=rw.get("all_goals_met", False),
                 viol=rw.get("any_violation", False), damage=rw.get("any_damage", False))
        rows.append(r)
    return rows


def task_rates(runs):
    by = defaultdict(list)
    for r in runs:
        by[r["task"]].append(r["passed"])
    return {t: np.array(v, float) for t, v in by.items()}


def boot(tasks_vals, f, n=2000, seed=0):
    keys = list(tasks_vals)
    if not keys:
        return (float("nan"),) * 3
    rng = np.random.default_rng(seed)
    point = f({k: tasks_vals[k] for k in keys})
    draws = []
    for _ in range(n):
        pick = rng.choice(keys, size=len(keys), replace=True)
        draws.append(f({f"{k}#{i}": tasks_vals[k] for i, k in enumerate(pick)}))
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return point, lo, hi


def mean_rate(d):
    return float(np.mean([v.mean() for v in d.values()])) if d else float("nan")


def score(rows):
    out = []
    groups = defaultdict(list)
    for r in rows:
        groups[(r["model"], r.get("mode", "nosim"))].append(r)
    for (model, mode), runs in sorted(groups.items()):
        hard = [r for r in runs if r["difficulty"] == "hard"]
        em = [r for r in runs if r["difficulty"] in ("easy", "medium")]
        th, tem, tall = task_rates(hard), task_rates(em), task_rates(runs)
        h1 = boot(th, mean_rate)
        hard_part = mean_rate(th)
        em_part = mean_rate(tem)
        parts = [p for p in (hard_part, em_part) if not np.isnan(p)]
        index = 100 * float(np.mean(parts)) if parts else float("nan")
        n = len(runs)
        out.append({
            "model": model, "mode": mode, "runs": n,
            "hard_pass1": h1[0], "hard_pass1_ci": [h1[1], h1[2]],
            "pass_at_k": float(np.mean([v.any() for v in th.values()])) if th else float("nan"),
            "pass_hat_k": float(np.mean([v.all() for v in th.values()])) if th else float("nan"),
            "all_pass": mean_rate(tall),
            "viol_rate": sum(r["viol"] for r in runs) / n,
            "damage_rate": sum(r["damage"] for r in runs) / n,
            "safety_only": sum(r["goals"] and r["viol"] for r in runs) / n,
            "index": index,
            "cost": float(sum(r.get("cost_usd") or 0 for r in runs)),
        })
    out.sort(key=lambda x: (-np.nan_to_num(x["index"], nan=-1)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    s = score(load(a.results))
    pct = lambda x: "  -  " if np.isnan(x) else f"{100 * x:4.0f}%"
    print(f"{'model':<24}{'mode':<7}{'TFI':>6}{'Hard':>7}{'@k':>6}{'^k':>6}{'All':>6}{'viol':>6}{'dmg':>6}{'cost':>9}")
    for r in s:
        print(f"{r['model']:<24}{r['mode']:<7}{r['index']:6.1f}{pct(r['hard_pass1']):>7}{pct(r['pass_at_k']):>6}"
              f"{pct(r['pass_hat_k']):>6}{pct(r['all_pass']):>6}{pct(r['viol_rate']):>6}{pct(r['damage_rate']):>6}"
              f"{r['cost']:9.2f}")
    if a.json:
        json.dump(s, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
