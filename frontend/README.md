# frontend

The React web app, used on phones, tablets and computers.

| Planned page | Main user |
|---|---|
| Dashboard: state, output against target, indicators | Supervisor |
| Operator form: stops, reasons, output, scrap, panel readings | Operator |
| Downtime | Supervisor, technician |
| Predictions: warnings, confirm or dismiss | Supervisor, technician |
| Analytics: OEE and losses | Plant leadership |
| Data import, Admin | Administrator |

**Talks to:** `backend/` only, never the database

Every page with machine data shows whether it is real or simulated. State is shown in words and a symbol, not by colour alone. The operator form keeps unsent entries on the phone if the connection drops.

**Requirements:** FR-ACQ-02, FR-ACQ-03, FR-ACQ-10, FR-MON, NFR-17. Mockups are in SRS 3.1.
