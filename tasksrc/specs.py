"""Single source of truth for every task. scripts/build_tasks.py turns these into Harbor task folders.

`visibility`: "public" tasks are built into tasks/ (committed to the public repo, with their
grading conditions and replays). Private tasks are defined in private/specs_private.py, which
lives only in the private repository; when that folder is present (cloned into private/), its
tasks are merged in and built into private/tasks/. Their briefs, conditions and runs never
enter the public repository, so they cannot leak into training data.
"""

GUARD_ROW = "| Polished steel guard plate (emissivity about 0.12) | `(42,29,47,40)` |\n"
VENT_ROW = "| Oven exhaust vent (normally 100-130 deg C) | `(66,2,78,11)` |\n"

TASKS = {
    "THM-H01": {
        "title": "The mirror and the oven",
        "difficulty": "hard",
        "visibility": "public",
        "duration": 900,
        "rules": {"throughput_target": 0.88, "max_nozzles_on": 1},
        "scene": {"guard": True},
        "extra_geometry": VENT_ROW + GUARD_ROW,
        "camera_extra": ("- The camera's calibration can be off by a fixed amount (see ranges) and drifts slowly by up to 0.6 deg C.\n"
                         "- The oven door opens from time to time; while it is open the vent runs much hotter."),
        "rule_extra": "4. At most **one** nozzle may be on at any step (the cell has one compressed-air supply line).",
        "ranges": [
            "Room temperature 5-38 deg C.",
            "Lane load factor 0.95-1.15 (a heavier lane runs hotter when healthy).",
            "Failing bearing: any lane or none; onset 30-500 s; friction reaches 2.5-4.5x normal over 100-450 s.",
            "Camera calibration offset: -3 to +3 deg C.",
            "Oven door: closed, or open for 30-90 s up to twice per run.",
        ],
        "hidden": None,  # filled from conditions file below
        "dev": [
            {"name": "D1 normal, 33C, door", "ambient_c": 33, "door_events": [[300, 360]], "seed": 921},
            {"name": "D2 fault L2 by guard, 20C", "ambient_c": 20, "fault_lane": 1, "fault_onset_s": 150, "fault_growth_s": 300, "fault_severity": 3.9, "seed": 922},
            {"name": "D3 fault L1, 34C, +1.5C cam", "ambient_c": 34, "fault_lane": 0, "fault_onset_s": 120, "fault_growth_s": 180, "fault_severity": 4.0, "sensor_offset_c": 1.5, "seed": 923},
        ],
    },
}

TASKS["THM-H01"]["hidden"] = [
    {"name": "C1 normal, 22C", "ambient_c": 22, "seed": 11},
    {"name": "C2 normal, 36C, oven door", "ambient_c": 36, "door_events": [[200, 260], [610, 650]], "seed": 12},
    {"name": "C3 fault L1, 15C", "ambient_c": 15, "fault_lane": 0, "fault_onset_s": 150, "fault_growth_s": 300, "fault_severity": 3.5, "seed": 13},
    {"name": "C4 fault L2 by guard, 30C", "ambient_c": 30, "fault_lane": 1, "fault_onset_s": 200, "fault_growth_s": 250, "fault_severity": 4.0, "seed": 14},
    {"name": "C5 fast fault L3, 36C", "ambient_c": 36, "fault_lane": 2, "fault_onset_s": 60, "fault_growth_s": 120, "fault_severity": 4.0, "seed": 15},
    {"name": "C6 slow fault L2, 5C, -3C cam", "ambient_c": 5, "fault_lane": 1, "fault_onset_s": 300, "fault_growth_s": 400, "fault_severity": 3.8, "sensor_offset_c": -3.0, "seed": 16},
    {"name": "C7 normal, 37C, heavy L2, +3C cam", "ambient_c": 37, "load": [1.0, 1.1, 1.0], "sensor_offset_c": 3.0, "seed": 17},
    {"name": "C8 fault L1, -2C cam", "ambient_c": 25, "fault_lane": 0, "fault_onset_s": 400, "fault_growth_s": 200, "fault_severity": 4.2, "sensor_offset_c": -2.0, "seed": 18},
]
