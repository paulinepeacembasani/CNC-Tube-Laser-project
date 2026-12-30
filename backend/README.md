# backend

The centre of the system: one FastAPI application, divided into modules, with a PostgreSQL database.

| Planned module | Job | Requirements |
|---|---|---|
| `ingestion` | Checks the API key and record, tags the source, stores it. Bad records go to a review queue | FR-ACQ |
| `monitoring` | Current state, output against target, live updates | FR-MON |
| `downtime` | Opens and closes downtime events and assigns reasons | FR-DT |
| `oee` | Availability, Performance, Quality, OEE and cost of loss | FR-OEE |
| `alerts` | In-app and SMS alerts, repeats and escalation | FR-ALT |
| `reports` | Shift reports as PDF and CSV | FR-REP |
| `admin` | Login, roles, settings and audit log | FR-ADM |
| `db` | Tables and migrations, following SRS Table 7 | SRS 6.1 |

**Receives from:** `importers/`, `simulator/` and the operator form in `frontend/`
**Shares the database with:** `prediction/`, which reads readings and writes predictions
**Serves:** `frontend/` over REST and WebSocket. Endpoints are in SRS Table 12

This folder owns the record format. FastAPI publishes it as an OpenAPI page, and every sender follows that.

Unit tests go in `backend/tests/`.
