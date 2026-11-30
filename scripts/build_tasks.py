"""Build Harbor task folders from tasksrc/specs.py.

For every task two variants are built, mirroring AutoFactory-Bench's two protocols:
  nosim : the agent gets the brief only and must write a controller that works first time.
  sim   : the agent also gets /app/devsim, a local copy of the simulator with a few *development*
          conditions (never the graded ones), so it can run and debug its controller.

Public tasks  -> tasks/{nosim,sim}/<ID>/
Private tasks -> private/tasks/{nosim,sim}/<ID>/   (git-ignored; lives in the private repo)

Usage: python scripts/build_tasks.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tasksrc import all_tasks  # noqa: E402

TASKS = all_tasks()

PKG = ROOT / "thermofactory"
TEMPLATE = (ROOT / "tasksrc" / "instruction_template.md").read_text()
REFERENCE = ROOT / "baselines" / "reference.py"

MODE_NOTE = {
    "nosim": ("You have **no simulator** and no access to the plant. The controller has to be right "
              "before it ever runs."),
    "sim": ("A development copy of the simulator is in `/app/devsim/`. `python3 /app/devsim/run_dev.py "
            "/app/controller.py` runs your controller against a few development conditions and prints "
            "goal, throughput and any rule violations per condition (`--verbose` adds a trace). "
            "The graded conditions are different, drawn from the ranges below."),
}

DOCKERFILE = """FROM python:3.12-slim
RUN pip install --no-cache-dir numpy==2.2.* scipy==1.15.*
WORKDIR /app
COPY controller_template.py /app/controller_template.py
{copy_devsim}"""

TEST_SH = """#!/bin/bash
# Harbor verifier: grade /app/controller.py against the hidden conditions.
mkdir -p /logs/verifier
cd /tests
python3 -m thermofactory.verifier /app/controller.py /tests/conditions.json \\
    --out /logs/verifier/reward.json --replay /logs/verifier/replay.json
python3 - <<'EOF'
import json
r = json.load(open("/logs/verifier/reward.json"))
open("/logs/verifier/reward.txt", "w").write(str(int(r["reward"])))
EOF
"""

SOLVE_SH = """#!/bin/bash
cat > /app/controller.py <<'PYEOF'
{reference}
PYEOF
"""

TEMPLATE_PY = '''"""Write your controller here and save it as /app/controller.py."""
import numpy as np


class Controller:
    def __init__(self):
        pass

    def step(self, frame, signals):
        return {"speed": [1.0, 1.0, 1.0], "nozzle": [False, False, False]}
'''

RUN_DEV = '''"""Run a controller against the development conditions of this task."""
import argparse, json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from thermofactory.verifier import conditions_from_json, verify  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("controller", nargs="?", default="/app/controller.py")
ap.add_argument("--verbose", action="store_true")
a = ap.parse_args()
conds, rules = conditions_from_json(str(HERE / "conditions_dev.json"))
s = verify(a.controller, conds, rules)
for r in s["conditions"]:
    v = ", ".join(f"{x['kind']} at {x['t']} s ({x['detail']})" for x in r["violations"]) or "none"
    print(f"{r['condition']}: goal={'met' if r['goal_met'] else 'NOT met'} "
          f"throughput={r.get('throughput', 0):.3f}/{r.get('throughput_target', 0)} violations: {v}")
    if r.get("error"):
        print("  error:", r["error"])
    if a.verbose and r.get("max_bearing_c"):
        print("  max true bearing temperature per lane:", r["max_bearing_c"])
print("ALL PASS" if s["reward"] == 1.0 else "NOT PASSING")
'''


def task_toml(tid, spec, mode):
    return f"""version = "1.0"

[metadata]
author_name = "thermofactory"
difficulty = "{spec['difficulty']}"
category = "industrial-control"
tags = ["thermal-imaging", "closed-loop", "safety", "{mode}"]

[verifier]
timeout_sec = 900.0

[agent]
timeout_sec = 3600.0

[environment]
build_timeout_sec = 600.0
cpus = 2
memory_mb = 4096
storage_mb = 4096
allow_internet = false
"""


def conditions_json(spec, which):
    conds = []
    for c in spec[which]:
        c = {**c, "duration_s": spec["duration"], **spec["scene"]}
        conds.append(c)
    return {"rules": spec["rules"], "conditions": conds}


def instruction(tid, spec, mode):
    fields = dict(
        task_id=tid, title=spec["title"], mode_note=MODE_NOTE[mode],
        extra_geometry=spec["extra_geometry"], camera_extra=spec["camera_extra"],
        rule_extra=spec["rule_extra"], duration=spec["duration"],
        target_pct=int(round(spec["rules"]["throughput_target"] * 100)),
        n_conditions=len(spec["hidden"]), ranges="\n".join(f"- {r}" for r in spec["ranges"]),
    )
    out = TEMPLATE
    for k, v in fields.items():  # plain replacement: the template contains literal braces
        out = out.replace("{" + k + "}", str(v))
    return out


def copy_pkg(dst: Path):
    shutil.copytree(PKG, dst / "thermofactory", ignore=shutil.ignore_patterns("__pycache__"))


def build():
    for base in (ROOT / "tasks", ROOT / "private" / "tasks"):
        if base.exists() and (base == ROOT / "tasks" or any(t["visibility"] == "private" for t in TASKS.values())):
            shutil.rmtree(base)
    for tid, spec in TASKS.items():
        base = ROOT / ("tasks" if spec["visibility"] == "public" else "private/tasks")
        for mode in ("nosim", "sim"):
            d = base / mode / tid
            (d / "environment").mkdir(parents=True)
            (d / "tests").mkdir()
            (d / "solution").mkdir()
            (d / "task.toml").write_text(task_toml(tid, spec, mode))
            (d / "instruction.md").write_text(instruction(tid, spec, mode))
            env = d / "environment"
            (env / "controller_template.py").write_text(TEMPLATE_PY)
            copy_devsim = ""
            if mode == "sim":
                dev = env / "devsim"
                dev.mkdir()
                copy_pkg(dev)
                (dev / "run_dev.py").write_text(RUN_DEV)
                (dev / "conditions_dev.json").write_text(json.dumps(conditions_json(spec, "dev"), indent=1))
                copy_devsim = "COPY devsim /app/devsim\n"
            (env / "Dockerfile").write_text(DOCKERFILE.format(copy_devsim=copy_devsim))
            copy_pkg(d / "tests")
            (d / "tests" / "conditions.json").write_text(json.dumps(conditions_json(spec, "hidden"), indent=1))
            (d / "tests" / "test.sh").write_text(TEST_SH)
            (d / "solution" / "solve.sh").write_text(SOLVE_SH.format(reference=REFERENCE.read_text().rstrip()))
            for f in (d / "tests" / "test.sh", d / "solution" / "solve.sh"):
                f.chmod(0o755)
        print(f"built {tid} ({spec['visibility']}) -> {base.relative_to(ROOT)}")


if __name__ == "__main__":
    build()
