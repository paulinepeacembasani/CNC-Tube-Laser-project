# calibration

One JSON file holding every number the simulator uses: cycle times, normal ranges, alarm limits, stop frequencies, fault rates.

Each entry records:

| Field | Meaning |
|---|---|
| name | Parameter name |
| value or distribution | The number, or its range or spread |
| unit | Unit of measurement |
| source | Interview, manual, record, measurement or literature |
| confidence | How sure we are |
| date | When it was recorded |

| File | Status |
|---|---|
| `placeholder.json`, `placeholder_cut_list.csv` | Made-up values for testing. Only the shift hours come from KMC |
| `calibration.json` | To be written from KMC data. The simulator uses this one by default |

To make the real file, copy `placeholder.json` to `calibration.json`, set `"placeholder": false`, and replace every value and its source. The simulator lists any that are still placeholders.

**Input from:** KMC records in `data/raw/`, the machine manual, the time study and interviews.
**Used by:** `simulator/`, which refuses to start if a value is missing or invalid.

Do not fill a gap with a guess. Where KMC has no value, use a manufacturer or literature value and mark it as such.

**Requirements:** FR-SIM-08, FR-SIM-12.
