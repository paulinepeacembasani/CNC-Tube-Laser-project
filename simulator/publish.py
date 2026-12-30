"""Replays a saved full stream to the ingestion API, as if it were happening live."""

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd


def records(folder):
    """Every record of a run in time order, in the common format (SRS 3.4)."""
    full = Path(folder) / "full"
    if not full.exists():
        raise FileNotFoundError(f"{folder} has no full stream")
    out = []
    # A state or cycle is only known once it starts or ends, so end times are not
    # sent early. Order at equal times: state, event, cycle, reading.
    for order, (name, kind, when) in enumerate([
            ("state_events", "state_event", "start"), ("events", "event", "time"),
            ("cycles", "cycle", "end"), ("readings", "reading", "time")]):
        for row in json.loads(pd.read_csv(full / f"{name}.csv").to_json(orient="records")):
            equipment, source = row.pop("equipment"), row.pop("source")
            stamp = row[when]
            if kind == "state_event":
                row.pop("end")
            out.append((stamp, order, dict(equipment=equipment, time=stamp, source=source,
                                           type=kind, payload=row)))
    out.sort(key=lambda r: r[:2])
    return [r[2] for r in out]


def send(url, key, batch, tries=5, wait=1.0):
    request = urllib.request.Request(
        url, json.dumps(batch).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-API-Key": key})
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(request, timeout=30):
                return
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise RuntimeError(f"The API refused the data: {e.code} {e.reason}") from e
            problem = e
        except OSError as e:
            problem = e
        if attempt < tries:
            time.sleep(wait * 2 ** (attempt - 1))
    raise RuntimeError(f"Could not reach {url} after {tries} tries: {problem}")


def publish(folder, url, key, speed=60.0, batch_size=500):
    """speed 60 plays one simulated minute per second. 0 sends without waiting."""
    items = records(folder)
    if not items:
        return 0
    first, began, sent, i = pd.Timestamp(items[0]["time"]), time.monotonic(), 0, 0
    while i < len(items):
        stamp, batch = items[i]["time"], []
        while i < len(items) and len(batch) < batch_size and (speed == 0 or items[i]["time"] == stamp):
            batch.append(items[i])
            i += 1
        if speed:
            due = (pd.Timestamp(stamp) - first).total_seconds() / speed
            time.sleep(max(due - (time.monotonic() - began), 0))
        try:
            send(url, key, batch)
        except RuntimeError as e:
            raise RuntimeError(f"{e}\nStopped after {sent} of {len(items)} records.") from e
        sent += len(batch)
    return sent
