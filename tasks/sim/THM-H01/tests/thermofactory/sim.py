"""Thermal factory cell simulator for THM-01 (conveyor bearing overheating).

Three parts:
  1. Plant: lumped thermal nodes per drive (motor winding, bearing), a hot oven vent,
     a polished guard plate. Integrated with explicit Euler at a fine sub-step.
  2. Scene: true temperature / emissivity / reflected-temperature maps at 4x sensor resolution.
  3. Sensor: radiometric (full-band T^4) camera with its own emissivity / reflected-temperature
     setting, optics blur in radiance space, downsampling, NETD noise, offset drift, quantisation.

The controller only ever sees the sensor output (apparent temperature per pixel, deg C).
The grader sees the true node temperatures.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.ndimage import gaussian_filter

SIGMA = 5.670374419e-8
K0 = 273.15

# ---------------------------------------------------------------- geometry (sensor pixels)
W, H = 80, 60
UP = 4  # scene supersampling factor

# Boxes are (x0, y0, x1, y1) in sensor pixels, end-exclusive. Published in TASK.md.
LANE_X = [8, 33, 58]
MOTOR_BOX = [(x, 18, x + 12, 29) for x in LANE_X]
BEARING_BOX = [(x + 3, 31, x + 8, 36) for x in LANE_X]
BELT_BOX = [(x - 3, 44, x + 15, 56) for x in LANE_X]
VENT_BOX = (66, 2, 78, 11)
GUARD_BOX = (42, 29, 47, 40)  # polished steel guard right of lane-2 bearing

EPS_MOTOR = 0.92   # painted housing
EPS_BEARING = 0.65 # machined cast steel
EPS_BELT = 0.95
EPS_VENT = 0.90
EPS_GUARD = 0.12   # polished steel, strongly specular
EPS_WALL = 0.94

# ---------------------------------------------------------------- limits / rules
BEARING_DAMAGE_C = 90.0
MOTOR_DAMAGE_C = 125.0
MAX_SPEED_STEP = 0.05     # per control step (1 s)
MAX_NOZZLES_ON = 1
DT_CTRL = 1.0
DT_PHYS = 0.25


@dataclass
class Condition:
    name: str
    ambient_c: float
    duration_s: int = 900
    fault_lane: int | None = None      # 0..2
    fault_onset_s: float = 0.0
    fault_growth_s: float = 300.0
    fault_severity: float = 3.5        # friction multiplier reached at end of growth
    load: tuple = (1.0, 1.0, 1.0)      # per-lane mechanical load factor
    sensor_offset_c: float = 0.0       # camera calibration offset
    vent_base_c: float = 115.0
    door_events: tuple = ()            # ((t_start, t_end), ...) oven door open -> vent spike
    guard: bool = True                 # polished guard plate present next to lane-2 bearing
    seed: int = 0


@dataclass
class PlantParams:
    # bearing: rise at s=1, f=1, no nozzle  = Pb/hb = 28 K ; tau = Cb/hb = 110 s
    Cb: float = 110.0
    hb: float = 1.0
    Pb: float = 28.0
    nozzle_gain_b: float = 0.6
    # motor: rise at s=1 = Pm/hm = 40 K ; tau = 300 s
    Cm: float = 300.0
    hm: float = 1.0
    Pm: float = 40.0
    nozzle_gain_m: float = 0.15
    g_mb: float = 0.08  # motor<->bearing conduction


class Plant:
    def __init__(self, cond: Condition, jitter: bool = True):
        self.c = cond
        self.rng = np.random.default_rng(cond.seed)
        p = PlantParams()
        if jitter:
            for k in ("Cb", "hb", "Pb", "Cm", "Pm", "g_mb", "nozzle_gain_b"):
                setattr(p, k, getattr(p, k) * float(self.rng.uniform(0.95, 1.05)))
        self.p = p
        amb = cond.ambient_c
        # start at the normal steady state for full speed (line has been running)
        self.Tm = np.array([amb + p.Pm * l / p.hm for l in cond.load], dtype=float)
        self.Tb = np.array([amb + p.Pb * l / p.hb for l in cond.load], dtype=float)
        self.speed = np.ones(3)
        self.nozzle = np.zeros(3, dtype=bool)
        self.delivered = np.zeros(3)
        self.t = 0.0
        self.drift = 0.0

    # friction multiplier of each bearing at time t
    def friction(self, t: float) -> np.ndarray:
        f = np.ones(3)
        c = self.c
        if c.fault_lane is not None and t > c.fault_onset_s:
            x = min(1.0, (t - c.fault_onset_s) / c.fault_growth_s)
            f[c.fault_lane] = 1.0 + (c.fault_severity - 1.0) * x
        return f

    def vent_temp(self, t: float) -> float:
        v = self.c.vent_base_c + 8.0 * math.sin(2 * math.pi * t / 170.0)
        for a, b in self.c.door_events:
            if a <= t <= b:
                v += 45.0 * min(1.0, (t - a) / 8.0)
        return v

    def advance(self, dt_total: float):
        p, c = self.p, self.c
        amb = c.ambient_c
        load = np.array(c.load)
        n = int(round(dt_total / DT_PHYS))
        for _ in range(n):
            f = self.friction(self.t)
            s = self.speed
            hb = p.hb * (1 + p.nozzle_gain_b * self.nozzle)
            hm = p.hm * (1 + p.nozzle_gain_m * self.nozzle)
            q_mb = p.g_mb * (self.Tm - self.Tb)
            dTm = (p.Pm * load * s ** 2 - hm * (self.Tm - amb) - q_mb) / p.Cm
            dTb = (p.Pb * load * f * s - hb * (self.Tb - amb) + q_mb) / p.Cb
            self.Tm += dTm * DT_PHYS
            self.Tb += dTb * DT_PHYS
            self.delivered += s * DT_PHYS  # 1 part / s per lane at 100 %
            self.t += DT_PHYS
        # slow sensor offset random walk (bounded)
        self.drift = float(np.clip(self.drift + self.rng.normal(0, 0.03), -0.6, 0.6))


# ---------------------------------------------------------------- scene + sensor
def _box_mask(box, up=UP, shape=(H * UP, W * UP)):
    m = np.zeros(shape)
    x0, y0, x1, y1 = box
    m[y0 * up:y1 * up, x0 * up:x1 * up] = 1.0
    return m


class Camera:
    """Radiometric camera. Configured emissivity / reflected temp are fixed (as shipped)."""

    eps_setting = 0.95
    trefl_setting_c = 20.0
    netd_c = 0.08

    def __init__(self, cond: Condition, rng: np.random.Generator):
        self.cond = cond
        self.rng = rng
        hs = (H * UP, W * UP)
        self.masks = {
            "motor": [_box_mask(b) for b in MOTOR_BOX],
            "bearing": [_box_mask(b) for b in BEARING_BOX],
            "belt": [_box_mask(b) for b in BELT_BOX],
            "vent": _box_mask(VENT_BOX),
            "guard": _box_mask(GUARD_BOX),
        }
        eps = np.full(hs, EPS_WALL)
        for m in self.masks["belt"]:
            eps = np.where(m > 0, EPS_BELT, eps)
        for m in self.masks["motor"]:
            eps = np.where(m > 0, EPS_MOTOR, eps)
        for m in self.masks["bearing"]:
            eps = np.where(m > 0, EPS_BEARING, eps)
        eps = np.where(self.masks["vent"] > 0, EPS_VENT, eps)
        if cond.guard:
            eps = np.where(self.masks["guard"] > 0, EPS_GUARD, eps)
        self.eps = eps
        # soft profiles so objects are hotter in the middle than at the rim
        self.soft = {k: ([gaussian_filter(m, 3.0) * m for m in v] if isinstance(v, list)
                         else gaussian_filter(v, 3.0) * v) for k, v in self.masks.items()}
        for k, v in self.soft.items():
            if isinstance(v, list):
                self.soft[k] = [x / x.max() for x in v]
            else:
                self.soft[k] = v / v.max()
        # faint wall gradient (warmer near the ceiling), fixed per cell
        yy = np.linspace(1.0, 0.0, hs[0])[:, None] * np.ones(hs)
        self.wall_grad = 1.5 * yy

    def true_scene(self, plant: Plant):
        amb = self.cond.ambient_c
        T = amb + self.wall_grad
        for i in range(3):
            mb = self.masks["belt"][i]
            T = np.where(mb > 0, amb + 3.0 * plant.speed[i] + 1.0 * self.soft["belt"][i], T)
            mm = self.masks["motor"][i]
            T = np.where(mm > 0, amb + (plant.Tm[i] - amb) * (0.75 + 0.25 * self.soft["motor"][i]), T)
            mbr = self.masks["bearing"][i]
            T = np.where(mbr > 0, amb + (plant.Tb[i] - amb) * (0.85 + 0.15 * self.soft["bearing"][i]), T)
        vt = plant.vent_temp(plant.t)
        T = np.where(self.masks["vent"] > 0, amb + (vt - amb) * (0.8 + 0.2 * self.soft["vent"]), T)
        Tr = np.full_like(T, amb)
        if self.cond.guard:
            T = np.where(self.masks["guard"] > 0, amb + 2.0, T)
            # reflected temperature: guard mirrors the oven vent; elsewhere the room
            Tr = np.where(self.masks["guard"] > 0, vt - 10.0, Tr)
        return T, Tr

    def frame(self, plant: Plant) -> np.ndarray:
        T, Tr = self.true_scene(plant)
        Tk, Trk = T + K0, Tr + K0
        L = self.eps * SIGMA * Tk ** 4 + (1 - self.eps) * SIGMA * Trk ** 4
        # pixel integration, then optics PSF in radiance space (blur commutes well enough with
        # block averaging at this scale, and is 16x cheaper at sensor resolution)
        L = L.reshape(H, UP, W, UP).mean(axis=(1, 3))
        L = gaussian_filter(L, 1.3, mode="nearest")
        ec, trc = self.eps_setting, self.trefl_setting_c + K0
        Tapp = ((L - (1 - ec) * SIGMA * trc ** 4) / (ec * SIGMA)) ** 0.25 - K0
        Tapp = Tapp + self.cond.sensor_offset_c + plant.drift
        Tapp = Tapp + self.rng.normal(0, self.netd_c, Tapp.shape)
        return np.round(Tapp, 1).astype(np.float32)
