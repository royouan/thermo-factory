"""Turn verifier replays into the viewer's data: one grayscale sprite PNG per run + runs.json.

Usage: python scripts/export_viewer.py OUT_DIR label=replay.json [label=replay.json ...] --conds C4 C5 C7
Frames are stored as 8-bit over a fixed 0-130 deg C scale; the page colours them.
"""
import argparse, json
from pathlib import Path
import numpy as np
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("replays", nargs="+")
ap.add_argument("--conds", nargs="*", default=None)
ap.add_argument("--every", type=int, default=2, help="keep every n-th recorded frame")
a = ap.parse_args()
out = Path(a.out); (out / "frames").mkdir(parents=True, exist_ok=True)
runs = []
geometry = None
for item in a.replays:
    label, path = item.split("=", 1)
    d = json.load(open(path))
    geometry = d["geometry"]
    for r in d["runs"]:
        name = r["condition"]["name"]
        if a.conds and not any(name.startswith(c + " ") for c in a.conds):
            continue
        fr = np.array(r["frames_u8"], dtype=np.uint8)[:: a.every]
        n, h, w = fr.shape
        cols = 10
        rows = (n + cols - 1) // cols
        sheet = np.zeros((rows * h, cols * w), np.uint8)
        for i in range(n):
            sheet[(i // cols) * h:(i // cols + 1) * h, (i % cols) * w:(i % cols + 1) * w] = fr[i]
        key = f"{label}_{name.split()[0]}".lower()
        Image.fromarray(sheet).save(out / "frames" / f"{key}.png", optimize=True)
        tr = r["trace"]
        step = 5  # 5 s resolution for the plots
        runs.append({
            "key": key, "controller": label, "condition": name, "cond": r["condition"],
            "result": {k: r["result"][k] for k in ("goal_met", "throughput", "throughput_target",
                                                     "safe", "violations", "max_bearing_c", "passed")},
            "frame_t": r["frame_t"][:: a.every], "cols": cols,
            "t": tr["t"][::step], "Tb": tr["Tb"][::step], "Tm": tr["Tm"][::step],
            "speed": tr["speed"][::step], "nozzle": tr["nozzle"][::step], "Tb_app": tr["Tb_app"][::step],
        })
json.dump({"scale_c": [0, 130], "w": 80, "h": 60, "geometry": geometry, "runs": runs},
          open(out / "runs.json", "w"), separators=(",", ":"))
print(len(runs), "runs ->", out)
