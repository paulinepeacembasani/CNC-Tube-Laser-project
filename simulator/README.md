# simulator

The telemetry twin: a Python program that behaves like the tube laser machine and sometimes develops faults.

> `calibration/placeholder.json` holds made-up values so the program can be tested. Its results are not findings about the KMC machine.

## Run it

From the repository root, with Python 3.11 or newer:

```bash
pip install -r simulator/requirements.txt

# A normal two weeks
python -m simulator run --calibration calibration/placeholder.json

# One fault, or several together
python -m simulator run --calibration calibration/placeholder.json --scenario fault --faults F1
python -m simulator run --calibration calibration/placeholder.json --scenario combined --faults F2 F4

# Watch the simulated machine run, in the browser
python -m simulator view data/simulated/fault-F1-seed1

# Many runs for training
python -m simulator batch --calibration calibration/placeholder.json --runs 400 --days 21

# Replay a run to the backend, one simulated minute per second
# (needs the ingestion API, and the key in SIMULATOR_API_KEY)
python -m simulator publish data/simulated/fault-F1-seed1 --speed 60

# Tests
python -m pytest simulator
```

The same `--seed` always gives the same run. `--life-scale` and `--noise-scale` push faults and noise outside the training range, for the robustness test. See `--help` for the rest.

## What it produces for each part of the dashboard

| Dashboard | Comes from |
|---|---|
| State and time in state | `state_events.csv` |
| Output against target, scrap and rework | `cycles.csv` |
| Downtime by cause | `state_events.csv`, column `reason_code` |
| Indicator trends | `readings.csv`; warning and trip values are in the calibration file |
| Alarms and tip-touch events | `events.csv` |
| OEE | `shift_summary.csv`, to check the backend's own calculation against |
| Predicted fault | Not simulated. `prediction/` works it out |
| Cost of loss | Not simulated. The backend adds it once KMC gives the cost rates (OI-15) |

`full/` has every reading, once a minute. `observed/` has only what operators and the TubePro log could capture. `labels/ground_truth.json` is the answer sheet, and must never be given to a model as input.

## Files

| File | Job |
|---|---|
| `calibration.py` | Loads the calibration file and refuses it if anything is missing |
| `faults.py` | The seven faults and the readings each one moves |
| `machine.py` | Shifts, jobs, cycles, stops, fault development, readings, scrap |
| `outputs.py` | Full and observed streams, labels, shift summary |
| `publish.py` | Sends a run to the ingestion API |
| `view.py`, `view.html` | Builds the simulator's own page: the moving machine, its readouts and the raw stream it sends. It is not the dashboard; that is `frontend/`, fed by the backend |
| `__main__.py` | The commands above |

## How a fault develops

Each fault has a hidden damage level, 0 when healthy and about 1 at the alarm (the SRS health value is 1 minus damage). It starts at a random time and grows only while the machine runs. As it grows, it pushes its readings from normal towards the trip value. When the main reading crosses that value, the machine alarms, stops, waits for a technician, is repaired and starts healthy again.

| Fault | Growth | Raises the alarm | Also changes |
|---|---|---|---|
| F1 Chiller | Steady drift | Water temperature | Water flow |
| F2 Optics | Slow, then fast | Window temperature | Scrap and rework |
| F3 Head collision | More frequent events | Tip-touch count | Short stops |
| F4 Assist gas | Steady drift | Gas pressure | Scrap and rework |
| F5 Clamping | Slow, then fast | Clamp pressure | Clamp time, so cycles get longer |
| F6 Axis servo | Steady drift | Following error | Motor load, overdue lubrication |
| F7 Laser source | More frequent events | Back-reflection count | – |

## Simplifications

- Power outages count as Idle with the reason `POWER_OUTAGE`, and no readings are taken.
- Short stops, breaks and outages begin between cycles, not in the middle of one.
- One cutting speed is used for all profiles.
- Water and window temperatures follow a simple daily curve that peaks at 2 pm.
- A planted fault happens once per run.

**Requirements:** FR-SIM-01 to FR-SIM-12. With a real calibration file, a fault can be planted only once it is marked as confirmed by KMC (BR-06).
