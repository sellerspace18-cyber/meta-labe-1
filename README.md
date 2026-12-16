# Meta Lab

Meta Lab is a Windows-friendly dashboard and API for Meta Ads, Pages, Vault, provider configuration, DeepSeek chat, the traffic gateway, and human-approved WhatsApp workflows. MySQL is the application datastore; `SAFETY_MODE` defaults to `READ_ONLY`.

## Architecture

```text
logger/ -> database/ -> providers/ -> backend/ -> frontend/
```

- `logger/` provides redacted application and error logging.
- `database/` owns MySQL schema, pooled connections, and repositories.
- `providers/` contains external API clients. `whatsapp_web_bridge/` is a separate Baileys service.
- `backend/` exposes the authenticated FastAPI API and bridges frontend requests to storage/providers.
- `frontend/` is the Next.js dashboard; `NEXT_PUBLIC_API_URL` configures its API base.
- `archive/` contains inactive legacy code; `tests/` contains active pytest coverage.

## Run locally

Create `.env` from `.env.example`, configure MySQL, and install the Python and frontend dependencies. Then run `open.bat` from the repository root to start the backend, WhatsApp Web bridge, and frontend in separate windows. Run `close.bat` to close those three named service windows. The dashboard is served by Next.js; the API listens on port `8001` and the bridge on port `8002`.

## Database backups

Ensure MySQL's `mysqldump` and `mysql` commands are available on `PATH`. `backup_db.bat` reads connection settings from the local `.env` through Python and writes a timestamped full-database dump under the ignored root `backups/` directory. `restore_db.bat` restores the latest dump, or a supplied `.sql` path; it requires typing the configured database name to confirm the destructive restore. Keep backups private and outside version control.

## API

The API is rooted at `/api`. `/api/health` is a public liveness check; application, gateway, WhatsApp, and system administration routes require authentication unless explicitly documented otherwise. `/api/info` returns the live endpoint inventory. Operational system routes include:

- `GET /api/system/health`
- `GET /api/system/errors?service_name=...&resolved=...&limit=...`
- `POST /api/system/errors/{error_id}/resolve`
- `DELETE /api/system/errors/prune?days=14`

## Verification

```powershell
.\venv\Scripts\python.exe -m compileall -q backend database providers logger config.py tests
.\venv\Scripts\python.exe -m pytest -q
cd frontend
npm.cmd run lint
npm.cmd run build
```
