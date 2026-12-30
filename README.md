# CNC Tube Laser Monitoring

Real-time monitoring, downtime tracking and fault prediction for the CNC Tube Laser Cutting Machine in the machine shop at Kiira Motors Corporation (KMC).

The system shows supervisors the live machine state, logs every stop by cause, computes OEE, and warns of likely faults (F1 to F7) before they stop the machine. It uses real KMC records together with a calibrated simulator, because the machine does not stream sensor data and KMC has no digital fault history.

Final year project, BSc. Software Engineering, Makerere University (group BSE27-38).
Team: Baingana Abisha, Mbasani Pauline Peace. Supervisor: Dr. Odongo Steven Eyobu.

**Status:** the simulator works, using made-up placeholder values until KMC data is collected. The other folders contain only a plan. To try it, see [`simulator/`](simulator/).

> **Keep this repository private.** It contains KMC information, which may not be published without KMC's consent (SRS 6.2).

## Folders

| Folder | What it does | Technology |
|---|---|---|
| [`docs/`](docs/) | SRS, implementation plan, simulation plan, later the user guides | Word, Markdown |
| [`data/`](data/) | CSV templates, raw KMC records and simulated runs. Only the templates are committed | CSV |
| [`calibration/`](calibration/) | The one file holding every simulator parameter with its source and confidence | JSON |
| [`importers/`](importers/) | Checks transcribed KMC records and sends them to the backend | Python, pandas |
| [`simulator/`](simulator/) | The telemetry twin: imitates the machine and develops faults F1 to F7 | Python, NumPy, pandas |
| [`backend/`](backend/) | Ingestion API, database, downtime, OEE, alerts, reports, login | FastAPI, PostgreSQL |
| [`prediction/`](prediction/) | Trains the fault models and runs them on new readings | scikit-learn, lifelines |
| [`frontend/`](frontend/) | Supervisor dashboard and the operator phone form | React |
| [`deploy/`](deploy/) | Runs everything on the server, with HTTPS and backups | Docker, Let's Encrypt |
| [`tests/`](tests/) | Tests that cross folders: integration, end-to-end, load | pytest |
| [`.github/`](.github/) | Pull request checklist, later the automated tests | GitHub Actions |

## How the folders interact

```mermaid
flowchart TD
    raw["data/raw<br/>KMC records"] --> importers
    raw -->|values worked out by the team| calibration
    calibration -->|settings| simulator
    importers -->|"source = records or controller"| ingest
    simulator -->|"source = simulator"| ingest
    form["frontend<br/>operator form"] -->|"source = operator"| ingest

    subgraph backend
        ingest["ingestion API"] --> db[("PostgreSQL")]
        db --> services["downtime, OEE, alerts"]
        services --> api["REST + WebSocket API"]
        db --> api
    end

    simulator -->|observed stream + fault labels| sim["data/simulated"]
    sim -->|training| prediction
    db -->|latest readings| prediction
    prediction -->|predictions| db
    api --> dash["frontend<br/>dashboard"]
    services --> sms["SMS<br/>Africa's Talking"]
```

1. **Collect.** KMC records are transcribed into the CSV templates and kept in `data/raw/`.
2. **Import.** `importers/` checks each file and posts it to the ingestion API in `backend/`. Operators post live entries from the form in `frontend/`.
3. **Calibrate.** The team works out parameter values from those records, the manual and the time study, and writes them in `calibration/`.
4. **Simulate.** `simulator/` reads the calibration file, posts readings to the same ingestion API, and saves training data and fault labels to `data/simulated/`.
5. **Process.** `backend/` stores everything in PostgreSQL and computes downtime and OEE.
6. **Predict.** `prediction/` trains on `data/simulated/`. When live, it reads new readings from the database and writes predictions back.
7. **Show.** `frontend/` displays results from the backend API. The backend sends SMS alerts.

`deploy/` runs steps 4 to 7 as containers, and `tests/` checks that they work together.

## Rules that hold the design together

1. **One way in.** All machine data, real or simulated, enters through the ingestion API. Importers and the simulator never write to the database directly (FR-ACQ-01).
2. **Every record has a source**: `controller`, `operator`, `cctv`, `records` or `simulator`. Real and simulated data are never mixed in a figure unless it is labelled as combined (BR-05).
3. **No guessed numbers.** Simulator parameters live only in the calibration file, each with its source. If one is missing, the simulator does not start (FR-SIM-12).
4. **Models see only what the real system could see.** They train on the observed stream, not the full stream. Fault labels are never sent to the API.
5. **Read-only towards the machine.** Nothing here writes to the machine or its controller (NFR-04).

## Build order

| Step | Work | Folders |
|---|---|---|
| 1 | Site visit: collect records and run the time study | `data/` |
| 2 | Database tables and a basic ingestion API | `backend/` |
| 3 | CSV templates and importers | `data/templates/`, `importers/` |
| 4 | Calibration file | `calibration/` |
| 5 | Simulator | `simulator/` |
| 6 | Operator form; downtime and OEE | `frontend/`, `backend/` |
| 7 | Train and evaluate the models | `prediction/` |
| 8 | Dashboard, predictions and alerts together | `frontend/`, `backend/`, `deploy/` |
| 9 | Compare with real events; supervisor evaluation | `tests/`, `docs/` |

This follows Section 8 of the implementation plan with one change: a basic ingestion API comes first, because the importers and the simulator both need it.

## Working together

- Work on a branch such as `simulator/f1-chiller`, then open a pull request. The other person reviews it before it goes into `main`.
- Mention the requirement in the commit, for example `Add downtime event opening (FR-DT-01)`.
- Python follows PEP 8.
- Never commit KMC records, passwords or API keys. `.gitignore` blocks the usual files, but check before you push.
