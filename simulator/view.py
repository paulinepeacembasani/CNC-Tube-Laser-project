"""Turns a saved run into one web page that replays the machine. Works offline.

This is the simulator's own window onto the machine. It deliberately shows no
OEE, downtime or output-against-target figures: those belong to the dashboard
in frontend/, which gets its data through the backend like any real machine."""

import hashlib
import json
from pathlib import Path

import pandas as pd

from .calibration import Calibration
from .faults import COUNTERS, FAULTS, SIGNALS

EVERY_MINUTES = 5       # how often the panel readouts change
LABELS = {
    "water_temp_c": "Chiller water temperature", "water_flow_lpm": "Chiller water flow",
    "window_temp_c": "Cutting-head window temperature", "gas_pressure_bar": "Assist-gas pressure",
    "clamp_time_s": "Clamp time", "clamp_pressure_bar": "Clamp pressure",
    "following_error_mm": "Axis following error", "motor_load_pct": "Axis motor load",
    "tip_touch_count": "Tip touches this shift", "back_reflection_count": "Back-reflections this shift",
}


def bands(folder, info, calibration=None):
    """Warning and trip values, only if the calibration file is the one the run used."""
    path = Path(calibration) if calibration else (
        Path(__file__).resolve().parent.parent / "calibration" / info["calibration"])
    if not path.exists():
        return {}
    if hashlib.sha256(path.read_bytes()).hexdigest()[:12] != info["calibration_sha256"]:
        return {}
    cal = Calibration.load(path)
    groups = {**{s: f"signals.{s}" for s in SIGNALS}, **{c: f"counters.{c}" for c in COUNTERS}}
    return {s: [cal.value(f"{g}.{k}") for k in ("normal", "warning", "trip")]
            for s, g in groups.items()}


def page_data(folder, calibration=None):
    folder = Path(folder)
    if not (folder / "full").exists():
        raise FileNotFoundError(f"{folder} has no full stream. Make one with: python -m simulator run")
    info = json.loads((folder / "run.json").read_text())
    states = pd.read_csv(folder / "full/state_events.csv", parse_dates=["start", "end"])
    cycles = pd.read_csv(folder / "full/cycles.csv", parse_dates=["start", "end"])
    events = pd.read_csv(folder / "full/events.csv", parse_dates=["time"])
    readings = pd.read_csv(folder / "full/readings.csv", parse_dates=["time"])
    truth = json.loads((folder / "labels/ground_truth.json").read_text())

    # The replay clock counts working seconds, so nights and days off are skipped.
    def of_day(t):
        return (t - t.normalize()).total_seconds()
    opens, closes = of_day(states["start"].iloc[0]), of_day(states["end"].iloc[-1])
    length = closes - opens
    dates = sorted(set(readings["time"].dt.date))
    index = {d: i for i, d in enumerate(dates)}

    def work(t):
        return round(index[t.date()] * length + min(max(of_day(t) - opens, 0), length), 1)

    def clean(x):
        return None if pd.isna(x) else x

    state_rows = [[work(a), work(b), s, clean(r), bool(p)] for a, b, s, r, p in
                  states[["start", "end", "state", "reason_code", "planned"]].itertuples(index=False)]
    grid = readings[readings["time"].dt.minute % EVERY_MINUTES == 0]
    table = grid.pivot_table(index="time", columns="signal", values="value", aggfunc="first")
    units = {s: u for s, (u, _) in SIGNALS.items()}
    places = {s: d for s, (_, d) in SIGNALS.items()}
    found = bands(folder, info, calibration)
    return dict(
        run=info["run_id"], placeholder=info["placeholder_calibration"], seed=info["seed"],
        dates=[str(d) for d in dates], opens=opens, length=length,
        states=[r for r in state_rows if r[1] > r[0]],
        cycles=[[work(a), work(b), p, i, r] for a, b, p, i, r in
                cycles[["start", "end", "profile", "ideal_cycle_s", "result"]].itertuples(index=False)],
        events=[[work(t), c] for t, c in events[["time", "code"]].itertuples(index=False)],
        times=[work(t) for t in table.index],
        signals=[dict(id=s, label=LABELS[s], unit=units.get(s, "").replace("degC", "°C"),
                      places=places.get(s, 0), band=found.get(s),
                      values=[clean(v) for v in table[s]])
                 for s in LABELS if s in table],
        faults={f: dict(name=x["name"], inspect=x["inspect"], primary=x["primary"])
                for f, x in FAULTS.items()},
        truth=[dict(fault=g["fault"], onset=work(pd.Timestamp(g["onset"])),
                    trip=work(pd.Timestamp(g["trip"])) if g["trip"] else None) for g in truth])


def build_page(folder, calibration=None):
    data = page_data(folder, calibration)
    template = Path(__file__).with_name("view.html").read_text(encoding="utf-8")
    page = template.replace("/*DATA*/null", json.dumps(data, allow_nan=False).replace("<", "\\u003c"))
    out = Path(folder) / "view.html"
    out.write_text(page, encoding="utf-8")
    return out, bool(data["signals"][0]["band"])
