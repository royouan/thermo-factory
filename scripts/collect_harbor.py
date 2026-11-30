"""Collect graded runs from a Harbor job folder into results.jsonl for scripts/score.py.

Harbor writes one folder per trial; the verifier leaves verifier/reward.json inside it.
Trial folders are named after the task (e.g. THM-H01__a1b2c3). Cost is read from the trial's
result.json when the agent reported it; check the field names against your Harbor version.

Usage: python scripts/collect_harbor.py JOB_DIR --model "Opus 5.5" --mode nosim >> results.jsonl
"""
import argparse, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tasksrc import all_tasks  # noqa: E402

TASKS = all_tasks()

ap = argparse.ArgumentParser()
ap.add_argument("job_dir")
ap.add_argument("--model", required=True)
ap.add_argument("--mode", default="nosim", choices=["nosim", "sim"])
a = ap.parse_args()

trial_no = {}
for rw in sorted(Path(a.job_dir).rglob("verifier/reward.json")):
    trial = rw.parent.parent
    m = re.search(r"(THM-[EMH]\d+)", trial.name)
    if not m:
        continue
    task = m.group(1)
    trial_no[task] = trial_no.get(task, 0) + 1
    cost = None
    res = trial / "result.json"
    if res.exists():
        try:
            d = json.load(open(res))
            cost = (d.get("agent_result") or {}).get("cost_usd") or d.get("cost_usd")
        except Exception:
            pass
    print(json.dumps({"model": a.model, "mode": a.mode, "task": task,
                      "difficulty": TASKS[task]["difficulty"], "trial": trial_no[task],
                      "reward_json": str(rw), "cost_usd": cost}))
