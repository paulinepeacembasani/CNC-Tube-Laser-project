"""Loads and checks the calibration file (FR-SIM-08, FR-SIM-12)."""

import hashlib
import json
from datetime import date
from pathlib import Path

from .faults import COUNTERS, FAULTS, SIGNALS

SOURCES = {"record", "measurement", "manual", "interview", "literature", "placeholder"}
CONFIDENCE = {"high", "medium", "low"}
SPREADS = {"uniform": ("min", "max"), "triangular": ("min", "mode", "max")}

# Parameters that must be one number, not a spread.
FIXED = [
    "shift.start_hour", "shift.end_hour", "shift.working_days_per_week",
    "shift.break_start_hour", "shift.target_count",
    "cycle.cut_speed_mm_s",
    "stops.z_alarm_probability", "stops.material_wait_per_shift",
    "stops.tooling_change_per_shift", "stops.power_outage_per_shift",
    "quality.base_scrap_rate", "quality.base_rework_rate",
    "maintenance.lubrication_interval_days",
    "sampling.full_seconds", "sampling.observed_minutes",
    "sampling.missing_reading_probability", "sampling.missing_reason_probability",
]
# Parameters that may be a number or a spread.
SPREAD = [
    "shift.break_minutes",
    "cycle.load_s", "cycle.pierce_s", "cycle.unload_s",
    "stops.startup_minutes", "stops.z_alarm_minutes", "stops.setup_minutes",
    "stops.material_wait_minutes", "stops.tooling_change_minutes",
    "stops.power_outage_minutes", "stops.tip_touch_reset_minutes",
    "maintenance.lubrication_minutes",
    "variation.onset_fraction", "variation.noise_scale",
    "variation.normal_offset", "variation.initial_wear",
]


def required_names():
    fixed, spread = list(FIXED), list(SPREAD)
    for s in SIGNALS:
        fixed += [f"signals.{s}.{k}" for k in
                  ("normal", "warning", "trip", "noise_sd", "daily_swing", "observable")]
    for c in COUNTERS:
        fixed += [f"counters.{c}.{k}" for k in ("normal", "warning", "trip", "observable")]
    for f, spec in FAULTS.items():
        fixed += [f"faults.{f}.confirmed", f"faults.{f}.variability"]
        spread += [f"faults.{f}.hours_to_trip", f"faults.{f}.response_minutes",
                   f"faults.{f}.repair_minutes"]
        if spec["shape"] == "exponential":
            fixed.append(f"faults.{f}.curve")
        fixed += [f"faults.{f}.effect_on.{s}" for s in spec["secondary"]]
        if "defect" in spec:
            fixed += [f"faults.{f}.extra_scrap", f"faults.{f}.extra_rework"]
    return fixed, spread


class CalibrationError(Exception):
    pass


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


class Calibration:
    def __init__(self, data, name="calibration", digest=""):
        self.name, self.digest = name, digest
        self.placeholder = data.get("placeholder") is True
        self.equipment = data.get("equipment")
        self.laser_type = data.get("laser_type")
        self.alarm_codes = data.get("alarm_codes", {})
        self.cascades = data.get("cascades", [])
        self.p = data.get("parameters", {})
        problems = self._problems()
        if problems:
            raise CalibrationError(
                f"{name} has {len(problems)} problem(s):\n  - " + "\n  - ".join(problems))

    @classmethod
    def load(cls, path):
        path = Path(path)
        if not path.exists():
            raise CalibrationError(
                f"{path} does not exist. To try the simulator with made-up values, use "
                "--calibration calibration/placeholder.json")
        raw = path.read_bytes()
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as e:
            raise CalibrationError(f"{path} is not valid JSON: {e}") from e
        return cls(data, path.name, hashlib.sha256(raw).hexdigest()[:12])

    # -- checking ---------------------------------------------------------
    def _problems(self):
        out = []
        if not self.equipment:
            out.append("equipment: missing")
        fixed, spread = required_names()
        for name in fixed + spread:
            if name not in self.p:
                out.append(f"{name}: missing")
                continue
            out += self._entry_problems(name, self.p[name], name in fixed)
        for f in FAULTS:
            if f not in self.alarm_codes:
                out.append(f"alarm_codes.{f}: missing")
        for c in self.cascades:
            if not (isinstance(c, dict) and c.get("from") in FAULTS and c.get("to") in FAULTS
                    and _number(c.get("speed_up")) and c["speed_up"] > 0 and c.get("source")):
                out.append(f"cascades: {c} needs from, to, speed_up and source")
        if out:
            return out
        # Values that must make sense together.
        for group in [f"signals.{s}" for s in SIGNALS] + [f"counters.{c}" for c in COUNTERS]:
            n, w, t = (self.value(f"{group}.{k}") for k in ("normal", "warning", "trip"))
            if not (n < w < t or n > w > t):
                out.append(f"{group}: warning must lie between normal and trip")
        if not 0 <= self.value("shift.start_hour") < self.value("shift.end_hour") <= 24:
            out.append("shift: start_hour must be before end_hour")
        if not 1 <= self.value("shift.working_days_per_week") <= 7:
            out.append("shift.working_days_per_week: must be 1 to 7")
        for name in ("cycle.cut_speed_mm_s", "sampling.full_seconds",
                     "sampling.observed_minutes", "maintenance.lubrication_interval_days"):
            if self.value(name) <= 0:
                out.append(f"{name}: must be above 0")
        for f in FAULTS:
            if self.low(f"faults.{f}.hours_to_trip") <= 0:
                out.append(f"faults.{f}.hours_to_trip: must be above 0")
            curve = f"faults.{f}.curve"
            if curve in self.p and self.value(curve) <= 0:
                out.append(f"{curve}: must be above 0")
        for name in self.p:
            if name.endswith(("probability", "_rate", "extra_scrap", "extra_rework")):
                if not 0 <= self.value(name) <= 1:
                    out.append(f"{name}: must be between 0 and 1")
        return out

    def _entry_problems(self, name, e, fixed):
        if not isinstance(e, dict):
            return [f"{name}: must be an entry with value, unit, source, confidence and date"]
        out = []
        if "spread" in e and not fixed:
            keys = SPREADS.get(e["spread"])
            if not keys:
                out.append(f"{name}: spread must be uniform or triangular")
            elif not all(_number(e.get(k)) for k in keys):
                out.append(f"{name}: {e['spread']} needs numbers for {', '.join(keys)}")
            elif [e[k] for k in keys] != sorted(e[k] for k in keys):
                out.append(f"{name}: {', '.join(keys)} must be in increasing order")
        elif not _number(e.get("value")):
            out.append(f"{name}: value is missing or not a number")
        if "unit" not in e:
            out.append(f"{name}: unit is missing")
        if e.get("source") not in SOURCES:
            out.append(f"{name}: source must be one of {', '.join(sorted(SOURCES))}")
        elif e["source"] == "placeholder" and not self.placeholder:
            out.append(f"{name}: still a placeholder; replace it with a real value")
        if e.get("confidence") not in CONFIDENCE:
            out.append(f"{name}: confidence must be high, medium or low")
        try:
            date.fromisoformat(e.get("date", ""))
        except (TypeError, ValueError):
            out.append(f"{name}: date must look like 2026-12-30")
        return out

    # -- reading values ---------------------------------------------------
    def value(self, name):
        return self.p[name]["value"]

    def low(self, name):
        e = self.p[name]
        return e["value"] if "value" in e else e["min"]

    def draw(self, name, rng):
        e = self.p[name]
        if "value" in e:
            return e["value"]
        if e["min"] == e["max"]:
            return e["min"]
        if e["spread"] == "uniform":
            return rng.uniform(e["min"], e["max"])
        return rng.triangular(e["min"], e["mode"], e["max"])
