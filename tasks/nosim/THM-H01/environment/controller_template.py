"""Write your controller here and save it as /app/controller.py."""
import numpy as np


class Controller:
    def __init__(self):
        pass

    def step(self, frame, signals):
        return {"speed": [1.0, 1.0, 1.0], "nozzle": [False, False, False]}
