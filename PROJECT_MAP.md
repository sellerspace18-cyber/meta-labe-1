# Meta Lab project map

## Layer boundaries

```text
logger/ -> database/ -> providers/meta/ -> backend/ -> frontend/
```

- `logger/` redacts and writes application and error logs.
- `database/` owns MySQL connections, schema, and repository operations.
- `providers/meta/` reads and normalizes Meta data. It does not import the database or backend.
- `backend/` contains the FastAPI application, API schemas, routes, and services that bridge providers and MySQL.
- `frontend/` talks to the backend through its existing API client.
- `archive/` holds parked code. Active modules must not import from it.

## Backend responsibilities

- `backend/main.py` registers the API and structured error handlers.
- `backend/routers/` exposes health, safety, accounts, ads/insights, sync, and settings endpoints only.
- `backend/services/sync_service.py` refuses work when the persistent `system_state` emergency-stop flag is set, calls `providers/meta/`, then stores results through `database/`.
- `backend/services/reporting.py` contains only `load_ads_data`.
- `database/repo.py` owns account toggles, settings, and emergency-stop persistence. MySQL is the source of truth for accounts; `accounts.json` is only a one-time import.
- Settings responses include non-secret operational values and boolean token-configuration status, never token values.

The supported routes are:

- `GET /api/health`, `GET /api/status`, `POST /api/emergency-stop`
- `GET /api/accounts`, `PATCH /api/accounts/{account_id}/toggle`
- `GET /api/ads/campaigns`, `GET /api/ads/adsets`, `GET /api/ads/insights`
- `POST /api/ads/sync`
- `GET /api/settings`, `PUT /api/settings`

Errors use `{ "error_code": "...", "message": "..." }`. Meta error #200 maps to 403, other Meta errors to 502, and database errors to 500. Emergency-stop refusal returns 423.

## Run and test

From the project root:

```powershell
uvicorn backend.main:app --port 8001
```

Run the API tests with:

```powershell
pytest
```

Configuration keys and safe example values are documented in `.env.example`; do not put credentials in the frontend or logs.
