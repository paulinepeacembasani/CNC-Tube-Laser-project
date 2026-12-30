"""Runs the simulated machine through its working days.

The five layers follow SRS 8.2: production, state machine, degradation,
signals and quality. Time is kept in seconds from midnight on the first day.
"""

import math
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from .faults import COUNTERS, FAULTS, ONLY_WHEN_RUNNING, SIGNALS

HOUR, DAY = 3600, 86400
MAX_DAMAGE = 3.0


class ScenarioError(Exception):
    pass


class Fault:
    """One fault's hidden development. damage is 0 when healthy and 1 near the alarm.
    The SRS health value is h = 1 - damage."""

    def __init__(self, code, cal, rng, onset, life_scale):
        self.code, self.spec = code, FAULTS[code]
        self.planned_onset = onset          # None means this fault is not planted
        self.onset = self.trip = None
        self.active = False
        self.life = cal.draw(f"faults.{code}.hours_to_trip", rng) * HOUR * life_scale
        self.variability = cal.value(f"faults.{code}.variability")
        self.curve = (cal.value(f"faults.{code}.curve")
                      if self.spec["shape"] == "exponential" else None)
        self.progress = cal.draw("variation.initial_wear", rng)
        self.overlapped = set()

    def develop(self, dt, rng, speed_up=1.0):
        step = dt / self.life * speed_up
        self.progress += step + self.variability * math.sqrt(step) * rng.normal()
        self.progress = min(max(self.progress, 0.0), MAX_DAMAGE)

    @property
    def damage(self):
        if self.curve:
            return math.expm1(self.curve * self.progress) / math.expm1(self.curve)
        return self.progress


class Machine:
    def __init__(self, cal, cut_list, faults=(), days=14, seed=0,
                 start_date="2027-01-04", life_scale=1.0, noise_scale=1.0):
        self._check_scenario(cal, faults, days, life_scale, noise_scale)
        self.cal, self.cut_list, self.days = cal, cut_list, days
        self.start = datetime.fromisoformat(start_date)
        self.planted = list(faults)
        # Separate random streams, so one part does not disturb another.
        self.ops, self.wear, self.noise = (
            np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(3))

        self.open_s = cal.value("shift.start_hour") * HOUR
        self.close_s = cal.value("shift.end_hour") * HOUR
        self.workdays = [d for d in range(days)
                         if (self.start + timedelta(days=d)).weekday()
                         < cal.value("shift.working_days_per_week")]
        if not self.workdays:
            raise ScenarioError("No working days in this period. Use more days.")
        self.faults = {f: Fault(f, cal, self.wear, self._onset(f), life_scale) for f in FAULTS}
        self.noise_scale = cal.draw("variation.noise_scale", self.noise) * noise_scale

        self.band, self.baseline = {}, {}
        for s in SIGNALS:
            n, w, t = (cal.value(f"signals.{s}.{k}") for k in ("normal", "warning", "trip"))
            offset = cal.draw("variation.normal_offset", self.noise) * (w - n)
            self.band[s], self.baseline[s] = (n, w, t), n + offset
        for c in COUNTERS:
            self.band[c] = tuple(cal.value(f"counters.{c}.{k}")
                                 for k in ("normal", "warning", "trip"))

        self.tick = cal.value("sampling.full_seconds")
        self.t = self.next_tick = 0.0
        self.powered, self.state = True, None
        self.counts = dict.fromkeys(COUNTERS, 0)
        self.lube_seconds, self.lube_due = 0.0, 0
        self.repair_left = None             # (fault, seconds) carried to the next shift
        self.job, self.job_no = None, 0
        self.readings, self.states, self.cycles, self.events = [], [], [], []

    @staticmethod
    def _check_scenario(cal, faults, days, life_scale, noise_scale):
        if days < 1 or life_scale <= 0 or noise_scale < 0:
            raise ScenarioError("days and life scale must be above 0; noise scale cannot be negative")
        if len(set(faults)) != len(faults):
            raise ScenarioError("Each fault can be planted once per run")
        for f in faults:
            if f not in FAULTS:
                raise ScenarioError(f"Unknown fault {f}. Choose from {', '.join(FAULTS)}")
            if not cal.placeholder and not cal.value(f"faults.{f}.confirmed"):
                raise ScenarioError(f"{f} is not confirmed for this machine by KMC (BR-06)")
        if "F7" in faults and cal.laser_type != "fiber":
            raise ScenarioError("F7 is built for a fiber laser. Confirm the laser type first (OI-01)")

    def _onset(self, f):
        """Pick a random moment, within a shift, for a planted fault to start."""
        if f not in self.planted:
            return None
        at = self.cal.draw("variation.onset_fraction", self.wear) * len(self.workdays)
        i = min(int(at), len(self.workdays) - 1)
        return (self.workdays[i] * DAY + self.open_s
                + min(at - i, 1) * (self.close_s - self.open_s))

    def clock(self, t):
        return (self.start + timedelta(seconds=round(t))).isoformat()

    # -- running the shifts -----------------------------------------------
    def run(self):
        for day in self.workdays:
            self._shift(day)
        self.states[-1]["end"] = self.clock(self.t)
        return self

    def _shift(self, day):
        cal, rng = self.cal, self.ops
        self.t = self.next_tick = day * DAY + self.open_s
        self.shift_end = day * DAY + self.close_s
        self.counts = dict.fromkeys(COUNTERS, 0)
        length = self.shift_end - self.t

        if self.repair_left:
            self._repair(*self.repair_left)
        if self.t < self.shift_end:
            self._pause("Setup", "SETUP", cal.draw("stops.startup_minutes", rng))
        if rng.random() < cal.value("stops.z_alarm_probability"):
            self._event("Z_POSITION")
            self._pause("Alarm", "OTHER", cal.draw("stops.z_alarm_minutes", rng), alarm="Z_POSITION")
        if day >= self.lube_due:
            self.lube_due = day + cal.value("maintenance.lubrication_interval_days")
            # An F6 fault goes with overdue lubrication, so the visit is missed.
            if not self.faults["F6"].active:
                self._pause("Maintenance", "PLANNED_MAINTENANCE",
                            cal.draw("maintenance.lubrication_minutes", rng), planned=True)
                self.lube_seconds = 0.0

        stops = {}
        for reason in ("material_wait", "tooling_change", "power_outage"):
            rate = cal.value(f"stops.{reason}_per_shift") / length
            stops[reason] = [rate, self.t + rng.exponential(1 / rate) if rate else math.inf]
        break_at = day * DAY + cal.value("shift.break_start_hour") * HOUR
        break_taken = False

        while self.t < self.shift_end:
            due = next((r for r in stops if self.t >= stops[r][1]), None)
            if not break_taken and self.t >= break_at:
                break_taken = True
                self._pause("Idle", "BREAK", cal.draw("shift.break_minutes", rng), planned=True)
            elif due:
                self.powered = due != "power_outage"
                self._pause("Idle", due.upper(), cal.draw(f"stops.{due}_minutes", rng))
                self.powered = True
                stops[due][1] = self.t + rng.exponential(1 / stops[due][0])
            elif self._new_job():
                self._pause("Setup", "SETUP", cal.draw("stops.setup_minutes", rng))
            else:
                self._cycle()
        self._set_state("Idle", "END_OF_SHIFT", planned=True)

    # -- state machine ----------------------------------------------------
    def _set_state(self, state, reason=None, planned=False, alarm=None):
        if self.state == (state, reason, alarm):
            return
        if self.states:
            self.states[-1]["end"] = self.clock(self.t)
        self.state = (state, reason, alarm)
        self.states.append(dict(state=state, start=self.clock(self.t), end=None,
                                reason_code=reason, planned=planned, alarm_code=alarm))

    def _pause(self, state, reason, minutes, planned=False, alarm=None):
        """Stay out of Running. Returns the seconds left over at the end of the shift."""
        if self.t >= self.shift_end:
            return minutes * 60
        self._set_state(state, reason, planned, alarm)
        end = self.t + minutes * 60
        self._advance(min(end, self.shift_end), running=False)
        return max(end - self.shift_end, 0)

    def _event(self, code):
        self.events.append(dict(time=self.clock(self.t), code=code))

    def _alarm(self, f):
        """The trip value was crossed: alarm, wait for a technician, repair."""
        fault, code = self.faults[f], self.cal.alarm_codes[f]
        fault.trip = self.t
        self._event(code)
        self._set_state("Alarm", f, alarm=code)
        wait = self.cal.draw(f"faults.{f}.response_minutes", self.ops)
        left = self._pause("Alarm", f, wait, alarm=code)
        self._repair(f, self.cal.draw(f"faults.{f}.repair_minutes", self.ops) * 60 + left)

    def _repair(self, f, seconds):
        self.repair_left = None
        left = self._pause("Maintenance", f, seconds / 60)
        if left:
            self.repair_left = (f, left)
            return
        fault = self.faults[f]
        fault.active, fault.progress = False, 0.0
        if f == "F6":
            self.lube_seconds = 0.0
        if FAULTS[f]["primary"] in self.counts:
            self.counts[FAULTS[f]["primary"]] = 0

    # -- production and quality -------------------------------------------
    def _new_job(self):
        """Take the next line of the cut list when a job is finished.
        True if the tube profile changed, which means a setup is needed."""
        if self.job and self.job["left"] > 0:
            return False
        row = self.cut_list[self.job_no % len(self.cut_list)]
        self.job_no += 1
        changed = self.job is None or self.job["profile"] != row["profile"]
        self.job = dict(row, left=row["quantity"])
        return changed

    def _cycle(self):
        cal, rng, job = self.cal, self.ops, self.job
        clamp = max(self._true_value("clamp_time_s"), 0)
        needed = (cal.draw("cycle.load_s", rng) + clamp
                  + job["cut_length_mm"] / cal.value("cycle.cut_speed_mm_s")
                  + sum(cal.draw("cycle.pierce_s", rng) for _ in range(job["pierces"]))
                  + cal.draw("cycle.unload_s", rng))
        if self.t + needed > self.shift_end:
            self._set_state("Idle", "END_OF_SHIFT", planned=True)
            self._advance(self.shift_end, running=False)
            return
        start, finish, tripped = self.t, self.t + needed, None
        while self.t < min(finish, self.shift_end):
            self._set_state("Running")
            what = self._advance(min(finish, self.shift_end), running=True)
            if what == "touch":
                paused = self.t
                self._pause("Alarm", "F3", cal.draw("stops.tip_touch_reset_minutes", rng),
                            alarm="TIP_TOUCH")
                finish += self.t - paused
            elif what:
                tripped = what
                break
        if tripped or finish > self.shift_end:
            result, defect = "scrap", "INTERRUPTED"
        else:
            result, defect = self._quality()
        self.cycles.append(dict(profile=job["profile"], start=self.clock(start),
                                end=self.clock(self.t), ideal_cycle_s=job["ideal_cycle_s"],
                                result=result, defect_code=defect))
        if result != "scrap":
            job["left"] -= 1
        if tripped:
            self._alarm(tripped)

    def _quality(self):
        """Scrap and rework get more likely as F2 and F4 develop. Effects add up."""
        causes = {("scrap", "DIMENSION"): self.cal.value("quality.base_scrap_rate"),
                  ("rework", "DIMENSION"): self.cal.value("quality.base_rework_rate")}
        for f, spec in FAULTS.items():
            if "defect" in spec:
                d = min(self.faults[f].damage, 1)
                for result in ("scrap", "rework"):
                    causes[(result, spec["defect"])] = (
                        d * self.cal.value(f"faults.{f}.extra_{result}"))
        roll = self.ops.random()
        for outcome, chance in causes.items():
            if roll < chance:
                return outcome
            roll -= chance
        return "good", None

    # -- degradation and signals ------------------------------------------
    def _advance(self, until, running):
        """Move time forward. Returns a fault code if one tripped, "touch" if the
        tip touched the tube, otherwise None."""
        while self.t < until:
            step_to = min(self.next_tick, until)
            what = self._wear_out(step_to - self.t) if running and step_to > self.t else None
            self.t = step_to
            if self.t >= self.next_tick:
                if self.powered:
                    self._read(running)
                self.next_tick += self.tick
            if running:
                what = self._happenings(what)
                if what:
                    return what
        return None

    def _wear_out(self, dt):
        self.lube_seconds += dt
        active = {f for f, x in self.faults.items() if x.active}
        for f, x in self.faults.items():
            if x.planned_onset is not None and x.onset is None and self.t >= x.planned_onset:
                x.onset, x.active = self.t, True
            if x.active:
                x.overlapped |= active - {f}
                speed_up = math.prod(c["speed_up"] for c in self.cal.cascades
                                     if c["to"] == f and c["from"] in active)
                x.develop(dt, self.wear, speed_up)
        new = {}
        shift = self.close_s - self.open_s
        for f, x in self.faults.items():
            if x.spec["shape"] == "events":
                c = x.spec["primary"]
                normal, _, trip = self.band[c]
                rate = (normal + (trip - normal) * x.damage) / shift
                new[c] = self.wear.poisson(rate * dt)
        return new

    def _happenings(self, new):
        """Record new events, then check whether any active fault has tripped."""
        for c, n in (new or {}).items():
            for _ in range(n):
                self.counts[c] += 1
                self._event(COUNTERS[c])
        for f, x in self.faults.items():
            if not x.active:
                continue
            s = x.spec["primary"]
            normal, _, trip = self.band[s]
            now = self.counts[s] if s in self.counts else self._true_value(s)
            if (now >= trip) if trip > normal else (now <= trip):
                return f
        return "touch" if (new or {}).get("tip_touch_count") else None

    def _true_value(self, s):
        """Normal value + daily warm-up + the effect of every fault, added together."""
        normal, _, trip = self.band[s]
        hour = (self.t % DAY) / HOUR
        value = self.baseline[s] + (self.cal.value(f"signals.{s}.daily_swing")
                                    * math.sin(math.pi * min(max((hour - 6) / 16, 0), 1)))
        for f, x in self.faults.items():
            if x.spec["primary"] == s:
                value += (trip - normal) * x.damage
            elif s in x.spec["secondary"]:
                value += (trip - normal) * x.damage * self.cal.value(f"faults.{f}.effect_on.{s}")
        return value

    def _read(self, running):
        now = self.clock(self.t)
        for s, (unit, _) in SIGNALS.items():
            if s in ONLY_WHEN_RUNNING and not running:
                continue
            sd = self.cal.value(f"signals.{s}.noise_sd") * self.noise_scale
            value = max(self._true_value(s) + self.noise.normal(0, sd), 0)
            self.readings.append((now, s, round(value, 4), unit))
        for c in COUNTERS:
            self.readings.append((now, c, self.counts[c], "per shift"))
        self.readings.append((now, "lubrication_hours", round(self.lube_seconds / HOUR, 2), "h"))

    # -- results ----------------------------------------------------------
    def tables(self):
        return {
            "readings": pd.DataFrame(self.readings, columns=["time", "signal", "value", "unit"]),
            "state_events": pd.DataFrame(self.states),
            "cycles": pd.DataFrame(self.cycles, columns=[
                "profile", "start", "end", "ideal_cycle_s", "result", "defect_code"]),
            "events": pd.DataFrame(self.events, columns=["time", "code"]),
        }

    def ground_truth(self):
        return [dict(fault=f, name=x.spec["name"], onset=self.clock(x.onset),
                     trip=self.clock(x.trip) if x.trip is not None else None,
                     concurrent=sorted(x.overlapped))
                for f, x in self.faults.items() if x.onset is not None]
