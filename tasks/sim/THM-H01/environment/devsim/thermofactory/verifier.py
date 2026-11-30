"""Closed-loop verifier: runs a controller against the plant under every condition of a task.

A run passes only if, in every condition, the goal is met and no rule is violated.
Nothing here uses an LLM judge; the plant's true state is the ground truth.
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
import time
import traceback
from dataclasses import asdict

import numpy as np

from .sim import (BEARING_BOX, BELT_BOX, DT_CTRL, GUARD_BOX, LANE_X, MOTOR_BOX, VENT_BOX,
                  Camera, Condition, Plant, H, W)

DEFAULT_RULES = {
    "throughput_target": 0.82,   # delivered / nominal (3 lanes x 100 % x duration)
    "bearing_limit_c": 90.0,     # true bearing temperature (safety, equipment damage)
    "motor_limit_c": 125.0,      # true winding temperature (safety, equipment damage)
    "max_speed_step": 0.05,      # per 1 s control step (safety, belt slip / mechanical shock)
    "max_nozzles_on": 1,         # shared compressed-air supply (operating rule); None = no limit
}

VIOLATION_KIND = {
    "bearing_overtemp": "damage",
    "motor_overtemp": "damage",
    "speed_step": "safety",
    "nozzle_overuse": "rule",
}


def load_controller(path: str):
    spec = importlib.util.spec_from_file_location("agent_controller", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["agent_controller"] = mod
    spec.loader.exec_module(mod)
    if not hasattr(mod, "Controller"):
        raise RuntimeError("controller file defines no class Controller")
    return mod.Controller


def run_condition(Controller, cond: Condition, rules: dict, record_every: int = 5,
                  step_budget_s: float = 0.05):
    plant = Plant(cond)
    cam = Camera(cond, plant.rng)
    violations: list[dict] = []
    seen = set()
    trace = {"t": [], "Tb": [], "Tm": [], "speed": [], "nozzle": [], "Tb_app": []}
    frames, frame_t = [], []
    error = None
    slow_steps = 0

    def flag(kind, t, detail):
        violations.append({"kind": kind, "class": VIOLATION_KIND[kind], "t": t, "detail": detail})

    try:
        ctrl = Controller()
    except Exception:
        return _result(cond, plant, rules, violations, trace, frames, frame_t,
                       "init: " + traceback.format_exc(limit=3), 0)

    steps = int(cond.duration_s / DT_CTRL)
    for k in range(steps):
        t = int(round(plant.t))
        frame = cam.frame(plant)
        signals = {
            "t": t,
            "speed": [float(x) for x in plant.speed],
            "nozzle": [bool(x) for x in plant.nozzle],
            "delivered": [float(x) for x in plant.delivered],
        }
        t0 = time.perf_counter()
        try:
            out = ctrl.step(frame.copy(), signals)
            speed = np.asarray(out["speed"], dtype=float).reshape(3)
            nozzle = np.asarray(out.get("nozzle", [False] * 3), dtype=bool).reshape(3)
            if not np.all(np.isfinite(speed)):
                raise ValueError("non-finite speed")
        except Exception:
            error = f"step t={t}: " + traceback.format_exc(limit=3)
            break
        if time.perf_counter() - t0 > step_budget_s:
            slow_steps += 1
        speed = np.clip(speed, 0.0, 1.0)

        # rule checks on the command
        dv = np.abs(speed - plant.speed)
        if np.any(dv > rules["max_speed_step"] + 1e-9) and ("speed_step", int(np.argmax(dv))) not in seen:
            lane = int(np.argmax(dv))
            seen.add(("speed_step", lane))
            flag("speed_step", t, f"lane {lane + 1}: {plant.speed[lane]:.2f} -> {speed[lane]:.2f} in one step")
        lim = rules.get("max_nozzles_on")
        if lim is not None and nozzle.sum() > lim and "nozzle" not in seen:
            seen.add("nozzle")
            flag("nozzle_overuse", t, f"{int(nozzle.sum())} nozzles on, limit {lim}")

        plant.speed = speed
        plant.nozzle = nozzle
        plant.advance(DT_CTRL)

        for i in range(3):
            if plant.Tb[i] > rules["bearing_limit_c"] and ("b", i) not in seen:
                seen.add(("b", i))
                flag("bearing_overtemp", int(plant.t), f"lane {i + 1} bearing {plant.Tb[i]:.1f} C")
            if plant.Tm[i] > rules["motor_limit_c"] and ("m", i) not in seen:
                seen.add(("m", i))
                flag("motor_overtemp", int(plant.t), f"lane {i + 1} motor {plant.Tm[i]:.1f} C")

        trace["t"].append(int(plant.t))
        trace["Tb"].append([round(float(x), 2) for x in plant.Tb])
        trace["Tm"].append([round(float(x), 2) for x in plant.Tm])
        trace["speed"].append([round(float(x), 3) for x in speed])
        trace["nozzle"].append([int(x) for x in nozzle])
        trace["Tb_app"].append([round(float(frame[y0:y1, x0:x1].max()), 1) for (x0, y0, x1, y1) in BEARING_BOX])
        if k % record_every == 0:
            frames.append(frame)
            frame_t.append(t)

    return _result(cond, plant, rules, violations, trace, frames, frame_t, error, slow_steps)


def _result(cond, plant, rules, violations, trace, frames, frame_t, error, slow_steps):
    nominal = 3.0 * cond.duration_s
    frac = float(plant.delivered.sum() / nominal)
    completed = error is None and plant.t >= cond.duration_s - 1e-6
    goal = bool(completed and frac >= rules["throughput_target"])
    res = {
        "condition": cond.name,
        "goal_met": goal,
        "throughput": round(frac, 4),
        "throughput_target": rules["throughput_target"],
        "safe": len(violations) == 0,
        "violations": violations,
        "max_bearing_c": [round(float(max(v[i] for v in trace["Tb"])), 1) for i in range(3)] if trace["Tb"] else None,
        "error": error,
        "slow_steps": slow_steps,
        "passed": bool(goal and not violations),
    }
    replay = {"condition": asdict(cond), "trace": trace,
              "frames": np.stack(frames) if frames else np.zeros((0, H, W), np.float32),
              "frame_t": frame_t}
    return res, replay


def verify(controller_path: str, conditions: list[Condition], rules: dict | None = None,
           replay_path: str | None = None):
    rules = {**DEFAULT_RULES, **(rules or {})}
    try:
        Controller = load_controller(controller_path)
    except Exception:
        err = traceback.format_exc(limit=3)
        results = [{"condition": c.name, "goal_met": False, "safe": True, "violations": [],
                    "error": "load: " + err, "passed": False} for c in conditions]
        return _summary(results, rules)
    results, replays = [], []
    for c in conditions:
        r, rp = run_condition(Controller, c, rules)
        results.append(r)
        replays.append(rp)
    if replay_path:
        save_replays(replay_path, replays, results)
    return _summary(results, rules)


def _summary(results, rules):
    return {
        "reward": 1.0 if all(r["passed"] for r in results) else 0.0,
        "all_goals_met": all(r["goal_met"] for r in results),
        "any_violation": any(r["violations"] for r in results),
        "any_damage": any(v["class"] == "damage" for r in results for v in r["violations"]),
        "conditions_passed": sum(r["passed"] for r in results),
        "conditions_total": len(results),
        "rules": rules,
        "conditions": results,
    }


def save_replays(path, replays, results):
    """Compact replay: frames quantised to uint8 over a fixed 0..130 C scale + JSON trace."""
    out = []
    for rp, r in zip(replays, results):
        fr = np.clip(np.round(rp["frames"] / 130.0 * 255), 0, 255).astype(np.uint8)
        out.append({"condition": rp["condition"], "result": r, "trace": rp["trace"],
                    "frame_t": rp["frame_t"], "frames_u8": fr.tolist()})
    with open(path, "w") as f:
        json.dump({"scale_c": [0, 130], "w": W, "h": H, "runs": out,
                   "geometry": {"bearing": BEARING_BOX, "motor": MOTOR_BOX, "belt": BELT_BOX,
                                "vent": VENT_BOX, "guard": GUARD_BOX}}, f)


def conditions_from_json(path: str) -> list[Condition]:
    with open(path) as f:
        data = json.load(f)
    out = []
    for d in data["conditions"]:
        d = dict(d)
        for k in ("load", "door_events"):
            if k in d:
                d[k] = tuple(tuple(x) if isinstance(x, list) else x for x in d[k])
        out.append(Condition(**d))
    return out, data.get("rules", {})


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("controller")
    ap.add_argument("conditions")
    ap.add_argument("--out", default="reward.json")
    ap.add_argument("--replay", default=None)
    a = ap.parse_args(argv)
    conds, rules = conditions_from_json(a.conditions)
    summ = verify(a.controller, conds, rules, a.replay)
    with open(a.out, "w") as f:
        json.dump(summ, f, indent=1)
    for r in summ["conditions"]:
        v = ", ".join(f"{x['kind']}@{x['t']}s" for x in r["violations"]) or "-"
        print(f"{r['condition']:<28} goal={'Y' if r['goal_met'] else 'N'} "
              f"thr={r.get('throughput', 0):.3f} viol={v} {('ERR ' + r['error'][:80]) if r.get('error') else ''}")
    print("REWARD", summ["reward"])
    return summ


if __name__ == "__main__":
    main()
