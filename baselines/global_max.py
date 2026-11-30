"""Baseline: 'hottest pixel in the image' threshold -> ramp the whole line down.
This is what a naive thermal alarm does. The oven vent alone is above the threshold."""
import numpy as np
THRESH = 85.0
class Controller:
    def __init__(self):
        self.s = 1.0
    def step(self, frame, signals):
        if float(np.max(frame)) > THRESH:
            self.s = max(0.0, self.s - 0.05)
        return {"speed": [self.s] * 3, "nozzle": [False] * 3}
