# deploy

What is needed to run the whole system on one Linux server.

- Docker Compose file for the database, `backend/`, `prediction/`, `simulator/` and `frontend/`
- HTTPS with Let's Encrypt
- Daily database backup to off-site storage
- `.env.example` listing the settings each service needs, without real values

Each service keeps its own `Dockerfile` in its own folder. This folder connects them.

**Requirements:** SRS 11.3, NFR-07, NFR-08, NFR-12.
