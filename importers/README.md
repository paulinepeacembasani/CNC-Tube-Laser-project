# importers

Turns transcribed KMC records into records the system can store.

1. Read a filled-in CSV from `data/raw/`.
2. Check each row.
3. Send valid rows to the ingestion API with `source = records` or `source = controller`.
4. List rejected rows with the reason.

**Reads:** `data/raw/`
**Sends to:** `backend/` ingestion API, with its own API key

Administrators can also upload the same CSV files through the web app (`POST /api/v1/import/{type}`). Put the checking code where both can use it, so the rules are written once.

**Requirements:** FR-ACQ-04, FR-ACQ-05, FR-ACQ-08.
