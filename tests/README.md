# tests

Tests that need more than one folder running. Unit tests stay beside the code they test.

| Planned folder | Checks |
|---|---|
| `integration/` | Simulator and importers, through the ingestion API, into the database |
| `e2e/` | Log in, view live state, enter a stop, confirm a warning, receive a test SMS |
| `load/` | An event reaches the dashboard within 2 seconds (NFR-01) and no records are lost (NFR-02) |

Use simulated or made-up data, never real KMC records.
