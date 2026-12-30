"""Turns a finished run into files: full stream, observed stream, labels, summary."""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .faults import COUNTERS, SIGNALS


def observe(tables, cal, seed):
    """Reduce a run to what the operator form and TubePro logs could really capture."""
    rng = np.random.default_rng([seed, 99])
    every = pd.Timedelta(minutes=cal.value("sampling.observed_minutes"))
    miss = cal.value("sampling.missing_reading_probability")

    r = tables["readings"]
    visible = [s for s in SIGNALS if cal.value(f"signals.{s}.observable")]
    times = pd.to_datetime(r["time"])
    # First available reading in each interval, as if the operator read the panel then.
    first = (r.assign(slot=times.dt.floor(every))[r["signal"].isin(visible)]
             .drop_duplicates(["slot", "signal"]).drop(columns="slot"))
    first = first[rng.random(len(first)) >= miss].copy()
    first["value"] = [round(v, SIGNALS[s][1]) for v, s in zip(first["value"], first["signal"])]

    s = tables["state_events"].copy()
    for col in ("start", "end"):
        s[col] = pd.to_datetime(s[col]).dt.floor("min").dt.strftime("%Y-%m-%dT%H:%M:%S")
    forgot = (rng.random(len(s)) < cal.value("sampling.missing_reason_probability"))
    s.loc[forgot & s["alarm_code"].isna() & ~s["planned"], "reason_code"] = None

    c = tables["cycles"]
    counts = (c.assign(time=pd.to_datetime(c["end"]).dt.ceil(every))
              .groupby(["time", "result"]).size().unstack(fill_value=0)
              .reindex(columns=["good", "scrap", "rework"], fill_value=0).reset_index())
    counts["time"] = counts["time"].dt.strftime("%Y-%m-%dT%H:%M:%S")

    hidden = [code for c, code in COUNTERS.items() if not cal.value(f"counters.{c}.observable")]
    e = tables["events"]
    return {"readings": first, "state_events": s, "output_counts": counts,
            "events": e[~e["code"].isin(hidden)]}


def shift_summary(tables, cal):
    """Dashboard figures per shift, using the formulas in SRS 9.2.6."""
    s = tables["state_events"].copy()
    s["start"], s["end"] = pd.to_datetime(s["start"]), pd.to_datetime(s["end"])
    c = tables["cycles"]
    cycle_day = pd.to_datetime(c["start"]).dt.date
    rows = []
    for day in sorted(set(s["start"].dt.date)):
        opens = pd.Timestamp(day) + pd.Timedelta(hours=cal.value("shift.start_hour"))
        closes = pd.Timestamp(day) + pd.Timedelta(hours=cal.value("shift.end_hour"))
        begin, end = s["start"].clip(lower=opens), s["end"].clip(upper=closes)
        minutes = ((end - begin).dt.total_seconds() / 60).clip(lower=0)
        planned_time = (closes - opens).total_seconds() / 60 - minutes[s["planned"]].sum()
        stopped = (s["state"] != "Running") & ~s["planned"]
        down = minutes[stopped].sum()
        run = planned_time - down
        today = c[cycle_day == day]
        total, good = len(today), int((today["result"] == "good").sum())
        a = run / planned_time if planned_time > 0 else np.nan
        p = today["ideal_cycle_s"].sum() / 60 / run if run > 0 else np.nan
        q = good / total if total else np.nan
        causes = minutes[stopped & (minutes > 0)].groupby(s["reason_code"]).sum().round(1)
        rows.append(dict(
            date=str(day), target=cal.value("shift.target_count"), total=total, good=good,
            scrap=int((today["result"] == "scrap").sum()),
            rework=int((today["result"] == "rework").sum()),
            downtime_min=round(down, 1), availability=round(a, 3), performance=round(p, 3),
            quality=round(q, 3), oee=round(a * p * q, 3),
            downtime_by_cause="; ".join(f"{k} {v}" for k, v in
                                        causes.sort_values(ascending=False).items())))
    return pd.DataFrame(rows)


def save_run(machine, folder, run_id, seed, scenario, settings, full=True):
    cal, folder = machine.cal, Path(folder) / run_id
    if folder.exists():
        raise FileExistsError(f"{folder} already exists. Use another --name or delete it.")
    tables = machine.tables()
    summary = shift_summary(tables, cal)
    streams = {"observed": observe(tables, cal, seed)}
    if full:
        streams["full"] = tables
    for stream, parts in streams.items():
        (folder / stream).mkdir(parents=True)
        for name, table in parts.items():
            table = table.assign(equipment=cal.equipment, source="simulator")
            table.to_csv(folder / stream / f"{name}.csv", index=False)
    summary.to_csv(folder / "shift_summary.csv", index=False)

    (folder / "labels").mkdir()
    (folder / "labels" / "ground_truth.json").write_text(
        json.dumps(machine.ground_truth(), indent=2))
    (folder / "run.json").write_text(json.dumps(dict(
        run_id=run_id, seed=seed, scenario=scenario, source="simulator",
        calibration=cal.name, calibration_sha256=cal.digest,
        placeholder_calibration=cal.placeholder, **settings), indent=2))
    return folder, summary
