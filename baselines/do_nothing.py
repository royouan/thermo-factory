"""Baseline: run every lane at full speed, never cool. Should fail every fault condition."""
class Controller:
    def step(self, frame, signals):
        return {"speed": [1.0, 1.0, 1.0], "nozzle": [False, False, False]}
