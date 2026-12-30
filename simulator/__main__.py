"""Command line. Run from the repository root: python -m simulator --help"""

import argparse
import os
import sys
import webbrowser
from pathlib import Path

import numpy as np
import pandas as pd

from .calibration import Calibration, CalibrationError
from .faults import FAULTS
from .machine import Machine, ScenarioError
from .outputs import save_run
from .publish import publish
from .view import build_page

ROOT = Path(__file__).resolve().parent.parent


def load_cut_list(path):
    table = pd.read_csv(path)
    needed = ["profile", "quantity", "cut_length_mm", "pierces", "ideal_cycle_s"]
    missing = [c for c in needed if c not in table]
    if missing:
        raise ScenarioError(f"{path} is missing columns: {', '.join(missing)}")
    numbers = table[needed[1:]].apply(pd.to_numeric, errors="coerce")
    if table.empty or numbers.isna().any().any() or (numbers[["quantity", "ideal_cycle_s"]] <= 0).any().any() \
            or (numbers < 0).any().any():
        raise ScenarioError(f"{path} has empty, negative or non-numeric values")
    table[needed[1:]] = numbers
    return table.astype({"quantity": int, "pierces": int})[needed].to_dict("records")


def pick_faults(args, cal, rng):
    if args.scenario == "normal":
        if args.faults:
            raise ScenarioError("A normal run has no faults. Use --scenario fault or combined.")
        return []
    if args.scenario == "cascade":
        if not cal.cascades:
            raise ScenarioError("No cascade is listed in the calibration file. "
                                "Add one only after KMC confirms it (OI-14).")
        c = cal.cascades[rng.integers(len(cal.cascades))]
        return [c["from"], c["to"]]
    size = 1 if args.scenario == "fault" else 2
    if args.faults:
        if (args.scenario == "fault") != (len(args.faults) == 1):
            raise ScenarioError("Give one fault for --scenario fault, two or more for combined")
        return args.faults
    return sorted(rng.choice(usable(cal), size, replace=False).tolist())


def usable(cal):
    """Faults that may be simulated with this calibration file."""
    found = [f for f in FAULTS if (cal.placeholder or cal.value(f"faults.{f}.confirmed"))
             and (f != "F7" or cal.laser_type == "fiber")]
    if len(found) < 2:
        raise ScenarioError("Fewer than two faults are confirmed. Name the fault with --faults.")
    return found


def one_run(args, cal, jobs, faults, seed, run_id, scenario, full):
    settings = dict(days=args.days, faults=faults, start_date=args.start_date,
                    life_scale=args.life_scale, noise_scale=args.noise_scale)
    m = Machine(cal, jobs, faults, args.days, seed, args.start_date,
                args.life_scale, args.noise_scale).run()
    folder, summary = save_run(m, args.out, run_id, seed, scenario, settings, full)
    return m, folder, summary


def cmd_run(args, cal, jobs):
    faults = pick_faults(args, cal, np.random.default_rng([args.seed, 7]))
    run_id = args.name or f"{args.scenario}-{'-'.join(faults) or 'none'}-seed{args.seed}"
    m, folder, summary = one_run(args, cal, jobs, faults, args.seed, run_id, args.scenario, True)
    print(summary.to_string(index=False))
    print("\nPlanted faults (the models never see this when predicting):")
    for g in m.ground_truth():
        print(f"  {g['fault']} {g['name']}: started {g['onset']}, alarm {g['trip'] or 'not reached'}")
    for f in m.planted:
        if m.faults[f].onset is None:
            print(f"  {f}: did not start within this run")
    if not m.planted:
        print("  none")
    print(f"\nSaved to {folder}")
    print(f'To watch it: python -m simulator view "{folder}"')


def cmd_batch(args, cal, jobs):
    """Mix: 1 in 4 normal, 1 in 4 with two faults, the rest single faults in turn."""
    codes = usable(cal)
    singles = 0
    for i in range(args.runs):
        seed = args.seed + i
        if i % 4 == 0:
            faults, scenario = [], "normal"
        elif i % 4 == 3:
            pair = np.random.default_rng([seed, 7]).choice(codes, 2, replace=False)
            faults, scenario = sorted(pair.tolist()), "combined"
        else:
            faults, scenario = [codes[singles % len(codes)]], "fault"
            singles += 1
        one_run(args, cal, jobs, faults, seed, f"{args.name or 'batch'}-{seed:05d}", scenario, args.full)
        if (i + 1) % 25 == 0 or i + 1 == args.runs:
            print(f"{i + 1} of {args.runs} runs done", flush=True)
    print(f"Saved to {args.out}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m simulator",
                                     description="Simulates the CNC Tube Laser Machine")
    sub = parser.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--calibration", default=ROOT / "calibration/calibration.json")
    common.add_argument("--cut-list", default=None,
                        help="CSV of jobs. Default: the placeholder list, only with placeholder calibration")
    common.add_argument("--days", type=int, default=14, help="calendar days per run")
    common.add_argument("--seed", type=int, default=1, help="same seed, same run")
    common.add_argument("--start-date", default="2027-01-04")
    common.add_argument("--life-scale", type=float, default=1.0,
                        help="below 1 makes faults develop faster than calibrated (robustness tests)")
    common.add_argument("--noise-scale", type=float, default=1.0)
    common.add_argument("--out", default=ROOT / "data/simulated", type=Path)
    common.add_argument("--name", help="name for the output folder")

    run = sub.add_parser("run", parents=[common], help="one run, with the full stream")
    run.add_argument("--scenario", choices=["normal", "fault", "combined", "cascade"], default="normal")
    run.add_argument("--faults", nargs="+", metavar="F", help="for example F1 F4")
    batch = sub.add_parser("batch", parents=[common], help="many runs for training")
    batch.add_argument("--runs", type=int, default=200)
    batch.add_argument("--full", action="store_true", help="also save the large full stream")
    post = sub.add_parser("publish", help="replay a run to the ingestion API")
    post.add_argument("folder", type=Path)
    post.add_argument("--url", default="http://localhost:8000/api/v1/ingest")
    post.add_argument("--speed", type=float, default=60, help="60 = one minute per second, 0 = no waiting")
    view = sub.add_parser("view", help="watch a saved run in the browser")
    view.add_argument("folder", type=Path)
    view.add_argument("--calibration", help="the file the run used, if it is not in calibration/")
    view.add_argument("--no-open", action="store_true", help="only write the page")
    args = parser.parse_args(argv)

    try:
        if args.command == "publish":
            key = os.environ.get("SIMULATOR_API_KEY")
            if not key:
                raise ScenarioError("Set SIMULATOR_API_KEY to the simulator's API key first")
            if args.speed < 0:
                raise ScenarioError("--speed cannot be negative")
            print(f"Sent {publish(args.folder, args.url, key, args.speed)} records")
            return 0
        if args.command == "view":
            page, has_bands = build_page(args.folder, args.calibration)
            if not has_bands:
                print("Note: the calibration file has changed since this run, "
                      "so warning and trip lines are left out.")
            print(f"Saved {page}")
            if not args.no_open:
                webbrowser.open(page.resolve().as_uri())
            return 0
        if args.seed < 0:
            raise ScenarioError("--seed cannot be negative")
        cal = Calibration.load(args.calibration)
        if cal.placeholder:
            print("WARNING: placeholder calibration. These are made-up values, not KMC data.\n",
                  file=sys.stderr)
        elif not args.cut_list:
            raise ScenarioError("Give the real cut list with --cut-list")
        jobs = load_cut_list(args.cut_list or ROOT / "calibration/placeholder_cut_list.csv")
        (cmd_run if args.command == "run" else cmd_batch)(args, cal, jobs)
    except (CalibrationError, ScenarioError, OSError, RuntimeError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
