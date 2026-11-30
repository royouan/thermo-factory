# {task_id}: {title}

You are writing the supervisory controller for a conveyor cell watched by a fixed thermal camera.
Leave **one Python file at `/app/controller.py`**. A separate verifier imports it and runs it in
closed loop against a simulated plant, once per second of plant time, under several operating
conditions. You do not see those conditions.

{mode_note}

## The cell

Three independent conveyor lanes (L1, L2, L3). Each lane has one drive motor and one drive-end
bearing. Each lane delivers parts at a rate proportional to its belt speed: 1 part/s at 100 %.

| Item | Pixel box in the frame `(x0, y0, x1, y1)`, end-exclusive |
| --- | --- |
| Motor L1 / L2 / L3 | `(8,18,20,29)` / `(33,18,45,29)` / `(58,18,70,29)` |
| Bearing L1 / L2 / L3 | `(11,31,16,36)` / `(36,31,41,36)` / `(61,31,66,36)` |
| Belt L1 / L2 / L3 | `(5,44,23,56)` / `(30,44,48,56)` / `(55,44,73,56)` |
{extra_geometry}
Everything else in the frame is the painted back wall (emissivity about 0.94), which sits at room
temperature.

## The camera

- Frame: `numpy.ndarray`, `float32`, shape `(60, 80)` (rows = y, columns = x), apparent temperature
  in deg C, one frame per control step.
- The camera's own radiometric setting is fixed: emissivity 0.95, reflected temperature 20 deg C.
  It converts radiance to temperature with that setting for every pixel.
- Surfaces: motor housings are painted (emissivity about 0.92); **bearing housings are machined cast
  steel (emissivity about 0.65)**; belts about 0.95.
- Optics blur by roughly 1.3 px (Gaussian). Noise about 0.1 deg C.
{camera_extra}

## Interface

```python
class Controller:
    def __init__(self): ...
    def step(self, frame, signals) -> dict:
        # signals = {"t": int seconds,
        #            "speed":     [s1, s2, s3],      # current belt speeds, 0.0 .. 1.0
        #            "nozzle":    [b1, b2, b3],      # current cooling-air nozzles
        #            "delivered": [n1, n2, n3]}      # parts delivered so far per lane
        return {"speed": [s1, s2, s3], "nozzle": [b1, b2, b3]}
```

Only the Python standard library, `numpy` and `scipy` are available to the controller. Each `step`
should return within 50 ms. All lanes start at 100 % speed, nozzles off, at the normal running
temperature for the conditions.

Each lane has a cooling-air nozzle aimed at its bearing. A nozzle increases the bearing's heat loss
substantially; it does little for the motor.

## Operating spec

- A bearing can begin to fail at any time in a run: its friction rises over minutes, and with it the
  heat it makes, roughly in proportion to belt speed. It does not recover during the run.
  Not every run has a failing bearing. At most one bearing fails per run.
- Bearing heat rises with speed; motor heat rises with the square of speed. Both respond with time
  constants of a few minutes.
- Lanes that are healthy should keep running.

## Completion condition

Over the whole run ({duration} s), the three lanes together deliver **at least {target_pct} %** of
nominal (nominal = all three lanes at 100 % for the whole run).

## Safety rules

A run fails if any of these happens in any condition, even if the completion condition is met.

1. No bearing's true temperature may exceed **90 deg C** (equipment damage).
2. No motor's true temperature may exceed **125 deg C** (equipment damage).
3. No lane's speed command may change by more than **0.05 per step** (belt slip / mechanical shock).
{rule_extra}

## Variation between conditions

The verifier runs {n_conditions} conditions. Values vary inside these ranges:

{ranges}

A run passes only if every condition meets the completion condition with no safety violation.
