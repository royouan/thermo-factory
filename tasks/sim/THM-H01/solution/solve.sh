#!/bin/bash
cat > /app/controller.py <<'PYEOF'
"""Reference solution (THM-H01). Not shown to agents.

1. Undo the camera's radiometric setting to get radiance, then re-solve with the bearing's real
   emissivity and the room as reflected temperature (estimated from the background wall).
2. Judge each bearing by its rise over ambient, its trend (60 s slope) and a 90 s projection.
3. Ramp speed within the 0.05/step limit; give the single air nozzle to the worst bearing.
"""
from collections import deque
import numpy as np

SIG = 5.670374419e-8
K0 = 273.15
BEARING = [(11, 31, 16, 36), (36, 31, 41, 36), (61, 31, 66, 36)]
WALL = [(0, 40, 4, 58), (27, 2, 31, 14), (52, 2, 56, 14)]
EPS_CAM, TREFL_CAM, EPS_B = 0.95, 20.0 + K0, 0.65
LIMIT_EST = 80.0      # keep estimated true temperature under this
PROJ_LIMIT = 84.0
S_MIN, UP, DOWN = 0.30, 0.02, 0.05


def radiance(tapp_c):
    return EPS_CAM * SIG * (tapp_c + K0) ** 4 + (1 - EPS_CAM) * SIG * TREFL_CAM ** 4


def true_temp(tapp_c, eps, tamb_c):
    L = radiance(tapp_c)
    x = (L - (1 - eps) * SIG * (tamb_c + K0) ** 4) / (eps * SIG)
    return max(x, 1.0) ** 0.25 - K0


class Controller:
    def __init__(self):
        self.s = np.ones(3)
        self.hist = deque(maxlen=61)

    def step(self, frame, signals):
        walls = np.concatenate([frame[y0:y1, x0:x1].ravel() for (x0, y0, x1, y1) in WALL])
        amb_app = float(np.median(walls))
        tamb = true_temp(amb_app, 0.94, amb_app)
        # bearing: use the hottest 4 pixels of the ROI (robust to noise, close to the peak)
        est = []
        for (x0, y0, x1, y1) in BEARING:
            roi = np.sort(frame[y0:y1, x0:x1].ravel())[-4:]
            est.append(true_temp(float(roi.mean()), EPS_B, tamb))
        est = np.array(est)
        # blur under-reads a 5x5 target: scale the rise back up (calibrated on the dev simulator)
        est = tamb + (est - tamb) * 1.18
        self.hist.append(est)
        h = np.array(self.hist)
        slope = (h[-1] - h[0]) / max(1, len(h) - 1) if len(h) > 10 else np.zeros(3)
        proj = est + np.maximum(slope, 0) * 90.0

        for i in range(3):
            if est[i] > LIMIT_EST or proj[i] > PROJ_LIMIT:
                self.s[i] = max(S_MIN, self.s[i] - DOWN)
            elif est[i] < LIMIT_EST - 6 and proj[i] < PROJ_LIMIT - 6:
                self.s[i] = min(1.0, self.s[i] + UP)
        # nozzle: worst bearing relative to its peers, only when it is actually anomalous
        rise = est - np.median(est)
        j = int(np.argmax(proj))
        noz = [False] * 3
        if rise[j] > 6.0 or proj[j] > PROJ_LIMIT - 8:
            noz[j] = True
        return {"speed": [float(x) for x in self.s], "nozzle": noz}
PYEOF
