import copy
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pandas as pd
import pytest

from simulator.__main__ import load_cut_list, main
from simulator.calibration import Calibration, CalibrationError
from simulator.faults import FAULTS
from simulator.machine import Machine, ScenarioError
from simulator.outputs import observe, shift_summary
from simulator.publish import publish, records

ROOT = Path(__file__).resolve().parents[2]
RAW = json.loads((ROOT / "calibration/placeholder.json").read_text())
JOBS = load_cut_list(ROOT / "calibration/placeholder_cut_list.csv")
CAL = Calibration(RAW)


def run(faults=(), seed=1, days=14, cal=CAL, **kw):
    return Machine(cal, JOBS, faults, days, seed, **kw).run()


def edited(**changes):
    raw = copy.deepcopy(RAW)
    raw.update(changes)
    return raw


def test_same_seed_same_run():
    a, b, c = run(["F1"], 5).tables(), run(["F1"], 5).tables(), run(["F1"], 6).tables()
    assert all(a[k].equals(b[k]) for k in a)
    assert not a["readings"].equals(c["readings"])


def test_refuses_and_names_missing_parameters():
    raw = edited()
    del raw["parameters"]["cycle.load_s"]
    raw["parameters"]["cycle.unload_s"]["source"] = "guess"
    with pytest.raises(CalibrationError) as e:
        Calibration(raw)
    assert "cycle.load_s: missing" in str(e.value) and "cycle.unload_s: source" in str(e.value)


def test_placeholders_cannot_pass_as_real_values():
    with pytest.raises(CalibrationError, match="still a placeholder"):
        Calibration(edited(placeholder=False))


def test_unconfirmed_fault_refused_with_real_calibration():
    raw = edited(placeholder=False)
    for entry in raw["parameters"].values():
        entry["source"] = "manual"
    with pytest.raises(ScenarioError, match="not confirmed"):
        run(["F1"], cal=Calibration(raw))


def test_healthy_machine_never_trips():
    for seed in range(5):
        m = run(seed=seed)
        assert m.ground_truth() == []
        assert not m.tables()["events"]["code"].str.startswith("SIM-").any()


@pytest.mark.parametrize("code", FAULTS)
def test_each_fault_starts_trips_and_is_repaired(code):
    m = run([code], days=28, life_scale=0.6)
    (label,) = m.ground_truth()
    assert label["onset"] < label["trip"]
    t = m.tables()
    assert (t["events"]["code"] == f"SIM-{code}").sum() == 1
    s = t["state_events"]
    alarm = s.index[s["alarm_code"] == f"SIM-{code}"][0]
    assert s.loc[alarm, "start"] == label["trip"]
    assert (s.loc[alarm:, ["state", "reason_code"]] == ["Maintenance", code]).all(axis=1).any()
    r = t["readings"]
    for signal in [FAULTS[code]["primary"], *FAULTS[code]["secondary"]]:
        x = r[r["signal"] == signal]
        normal, warning, _ = m.band[signal]
        before = x[(x["time"] < label["trip"])]["value"].tail(5).mean()
        assert (before > warning) == (warning > normal), signal


def test_combined_faults_are_both_labelled():
    labels = run(["F1", "F4"], days=28).ground_truth()
    assert [x["fault"] for x in labels] == ["F1", "F4"]
    assert labels[0]["concurrent"] == ["F4"] and labels[1]["concurrent"] == ["F1"]


def test_cascade_speeds_up_second_fault_only_while_first_is_active():
    def f2(cascades, seed):
        m = run(["F4", "F2"], seed=seed, days=60, cal=Calibration(edited(cascades=cascades)))
        f = m.faults["F2"]
        return f.trip - f.onset, "F4" in f.overlapped
    link = [{"from": "F4", "to": "F2", "speed_up": 4, "source": "test"}]
    seen = set()
    for seed in range(8):
        plain, overlapped = f2([], seed)
        linked, _ = f2(link, seed)
        assert linked < plain if overlapped else linked == plain
        seen.add(overlapped)
    assert seen == {True, False}


def test_states_are_valid_and_leave_no_gaps():
    s = run(["F5", "F3"]).tables()["state_events"]
    assert set(s["state"]) <= {"Running", "Idle", "Alarm", "Maintenance", "Setup"}
    assert (s["end"].iloc[:-1].values == s["start"].iloc[1:].values).all()
    hours = pd.to_datetime(s.loc[s["state"] == "Running", "start"]).dt.hour
    assert hours.between(6, 17).all()


def test_oee_against_hand_calculation():
    """12 h shift, 60 min break, 66 min stopped: planned 660, run 594 min.
    A = 0.9; P = 200 x 148.5 s / 594 min = 0.833; Q = 190 / 200 = 0.95."""
    day = "2027-01-04T"
    states = pd.DataFrame([
        ("Running", "06:00:00", "12:00:00", None, False),
        ("Idle", "12:00:00", "13:00:00", "BREAK", True),
        ("Alarm", "13:00:00", "14:06:00", "F1", False),
        ("Running", "14:06:00", "18:00:00", None, False),
    ], columns=["state", "start", "end", "reason_code", "planned"])
    states[["start", "end"]] = day + states[["start", "end"]]
    cycles = pd.DataFrame(dict(start=day + "07:00:00", ideal_cycle_s=148.5,
                               result=["good"] * 190 + ["scrap"] * 10))
    row = shift_summary({"state_events": states, "cycles": cycles}, CAL).iloc[0]
    assert (row.availability, row.performance, row.quality) == (0.9, 0.833, 0.95)
    assert row.oee == pytest.approx(0.9 * 0.8333 * 0.95, abs=0.001)


def test_observed_stream_has_only_what_kmc_can_see():
    full = run(["F2"]).tables()
    seen = observe(full, CAL, 1)
    assert "window_temp_c" not in set(seen["readings"]["signal"])
    assert len(seen["readings"]) < len(full["readings"]) / 100
    assert not {"onset", "fault"} & {c for t in seen.values() for c in t}


def test_command_line_saves_labels_apart_from_data(tmp_path, capsys):
    args = ["run", "--calibration", str(ROOT / "calibration/placeholder.json"), "--scenario",
            "fault", "--faults", "F1", "--days", "3", "--out", str(tmp_path), "--name", "x"]
    assert main(args) == 0
    assert (tmp_path / "x/labels/ground_truth.json").exists()
    assert json.loads((tmp_path / "x/run.json").read_text())["placeholder_calibration"] is True
    assert main(args) == 1 and "already exists" in capsys.readouterr().err


def test_publish_loses_nothing_and_retries(tmp_path, monkeypatch):
    monkeypatch.setattr("simulator.publish.time.sleep", lambda s: None)
    main(["run", "--calibration", str(ROOT / "calibration/placeholder.json"),
          "--days", "1", "--out", str(tmp_path), "--name", "x"])
    got, calls = [], []

    class Api(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(self.headers["X-API-Key"])
            ok = len(calls) != 2            # the second call fails once
            if ok:
                got.extend(body)
            self.send_response(200 if ok else 503)
            self.end_headers()

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        sent = publish(tmp_path / "x", f"http://127.0.0.1:{server.server_port}", "k", speed=0)
    finally:
        server.shutdown()
    assert got == records(tmp_path / "x") and sent == len(got)
    assert {r["source"] for r in got} == {"simulator"} and set(calls) == {"k"}
    assert [r["time"] for r in got] == sorted(r["time"] for r in got)
