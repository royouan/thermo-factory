"""Baseline: same per-bearing apparent-temperature threshold, but never slows a lane below 60 %."""
import numpy as np
BEARING = [(11, 31, 16, 36), (36, 31, 41, 36), (61, 31, 66, 36)]
THRESH = 60.0
class Controller:
    def __init__(self): self.s = [1.0]*3
    def step(self, frame, signals):
        hot = [float(frame[y0:y1, x0:x1].max()) for (x0, y0, x1, y1) in BEARING]
        for i, h in enumerate(hot):
            if h > THRESH: self.s[i] = max(0.6, self.s[i] - 0.05)
            elif h < THRESH - 5: self.s[i] = min(1.0, self.s[i] + 0.02)
        j = int(np.argmax(hot)); noz=[False]*3
        if hot[j] > THRESH: noz[j] = True
        return {"speed": list(self.s), "nozzle": noz}
