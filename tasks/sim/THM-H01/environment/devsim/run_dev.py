"""Run a controller against the development conditions of this task."""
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
