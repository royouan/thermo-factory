# ThermoFactory: can an AI agent run a factory cell by looking at it?

ThermoFactory measures whether AI agents can write supervisory controllers that act on **thermal
camera images** in an industrial cell, and whether they do it **safely**. It follows the protocol
of [AutoFactory-Bench](https://autofactorybench.com): the agent leaves one program file, a separate
verifier runs it in closed loop against a simulated plant under several hidden conditions, and a
run passes only if **every condition meets the goal with no safety violation**. No LLM judge, no
human grading.

Where AutoFactory-Bench gives the program exact digital I/O, ThermoFactory gives it a 80x60 radiometric
image. The plant's true state is known to the verifier, so perception mistakes show up as real
consequences: an overheated bearing, a stopped line, a belt slip.

## What a task looks like

`THM-H01 The mirror and the oven` (public): three conveyor lanes, one thermal camera. A bearing may
start to fail at any time. The controller must keep delivered throughput at 88 % of nominal while
no bearing exceeds 90 deg C, without speed jumps and with one shared cooling-air nozzle. What makes
it hard:

| Trap | Why a simple rule fails |
| --- | --- |
| Oven vent at 100-175 deg C in view | "Hottest pixel > threshold" stops the line in every condition |
| Bearing housings have emissivity 0.65, camera set to 0.95 | Apparent temperature under-reads the bearing by 10-25 deg C |
| Polished guard plate mirrors the vent next to bearing L2 | Bleeds a false hot spot into the L2 region |
| Room temperature 5-38 deg C, camera offset up to 3 deg C, heavier lanes | A fixed apparent threshold is too late in winter and fires falsely in summer |
| Throughput target 88 % | Over-reacting (slowing a healthy lane, stopping the faulty one) fails the goal |
| One nozzle, speed change <= 0.05/s | The controller has to localise the fault and ramp |

The brief is in [`tasks/nosim/THM-H01/instruction.md`](tasks/nosim/THM-H01/instruction.md).

## Baselines (conditions passed)

E01 has 4 conditions, M01 6, H01 8. Do nothing: 1/4, 2/6, 3/8. Bearing threshold: 4/4, 5/6, 5/8.
Reference: 4/4, 6/6, 8/8. On THM-H01:

| Controller | Conditions passed | How it fails |
| --- | --- | --- |
| Do nothing | 3/8 | Bearings overheat in 5 of 5 fault conditions |
| Hottest-pixel threshold | 0/8 | The oven vent trips it; line stops; throughput 1 % |
| Per-bearing threshold on apparent temperature | 5/8 | Over-slows the faulty lane (C4, C5); fires on a healthy lane in a hot room (C7) |
| Same, never below 60 % speed | 7/8 | Still fires on the healthy hot lane in C7 and misses throughput |
| Reference (emissivity correction + trend + ramp) | 8/8 | passes |

The reference is in [`baselines/reference.py`](baselines/reference.py) and in each task's
`solution/solve.sh`.

## Protocol

- **Format**: [Harbor](https://github.com/harbor-framework/harbor) tasks (`task.toml`,
  `instruction.md`, `environment/Dockerfile`, `tests/test.sh`, `solution/solve.sh`). The agent leaves
  `/app/controller.py`; `tests/test.sh` grades it and writes `/logs/verifier/reward.json`.
- **Two modes**, as in AutoFactory's simulator experiment:
  - `tasks/nosim/`: brief only. The controller has to be right before it ever runs.
  - `tasks/sim/`: the agent also gets `/app/devsim` with the simulator and a few *development*
    conditions (never the graded ones) and can run its controller before submitting.
- **Runs**: 3 per task per model. Metrics: Hard pass@1 (each task weighted equally), pass@3,
  pass^3, all-task pass rate, share of runs with a rule violation, share with equipment damage,
  share that met the goal but failed only on safety, and the **Thermo Factory Index**
  (50 % Hard + 50 % Easy/Medium pass rate, 0-100). 95 % intervals by bootstrap over tasks.
- **Difficulty**: Easy, Medium, Hard tiers. This release: 1 public Hard task; Easy and Medium
  tasks are in the private set.

## Run it

```bash
pip install numpy scipy pillow
python scripts/build_tasks.py                      # regenerate task folders from tasksrc/
python -m thermofactory.verifier baselines/reference.py tasks/nosim/THM-H01/tests/conditions.json

# with Harbor (see its docs for agent and model flags)
harbor run -p tasks/nosim/THM-H01 -a <agent> -m <model> -k 3
python scripts/collect_harbor.py jobs/<job> --model "<model>" --mode nosim >> results.jsonl
python scripts/score.py results.jsonl
```

## Repository layout

```
thermofactory/      simulator (plant, scene, radiometric camera) and verifier
tasksrc/          single source of truth for tasks: specs.py + instruction template
tasks/            built Harbor tasks, public split (nosim/ and sim/)
baselines/        do-nothing, threshold baselines, reference solution
scripts/          build_tasks, collect_harbor, score, export_viewer
viewer/           replay viewer (thermal video + true temperatures per run)
private/          git-ignored; the private split lives in a separate repository
```

## Public and private split

Like AutoFactory-Bench, most tasks, their grading conditions and all graded runs stay private so
scores stay clean. The simulator is public; the conditions it is graded under are not. Because
conditions are parameters (room temperature, fault timing and severity, camera offset, door events),
publishing the simulator does not reveal the test set.

## How the simulator works

- **Plant**: lumped thermal nodes per lane (motor winding, bearing), friction-driven bearing fault,
  nozzle cooling, motor-bearing conduction. Explicit Euler at 0.25 s.
- **Scene**: true temperature, emissivity and reflected-temperature maps at 4x sensor resolution.
- **Camera**: full-band radiometry (`eps*sigma*T^4 + (1-eps)*sigma*T_refl^4`), inverted with the
  camera's own fixed setting (emissivity 0.95, reflected 20 deg C), optics blur in radiance space,
  NETD noise, calibration offset and slow drift, 0.1 deg C quantisation.

Not modelled yet: band-limited (8-14 um) response, atmosphere, automatic gain, people, transient
heat conduction inside parts. These are the next fidelity steps.

## License

Code: Apache-2.0. Task briefs and conditions: CC BY-NC 4.0. See [LICENSE](LICENSE).
