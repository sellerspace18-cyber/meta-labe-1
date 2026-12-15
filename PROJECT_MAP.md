# Meta Lab project map

## Architecture

The active layers, from foundational services up to the user interface, are:

```text
logger/ -> database/ -> providers/ -> backend/ -> frontend/
```

- `logger/` provides redacted application/error logging to `logs/app.log` and `logs/errors.log`.
- `database/` owns MySQL schema initialization, connections, repositories, account data, settings, ads data, and the persisted emergency-stop flag. It may use `logger/`; it contains no Meta or HTTP-client logic.
- `providers/` contains external API clients. The active `providers/meta/` package reads and normalizes Meta Marketing API data and provides a separate Sandbox-only ad-creation client; it does not import the database or backend.
- `backend/` is the FastAPI boundary on port `8001`. Its routers and services bridge the frontend to MySQL and providers. Manual and scheduled sync check emergency stop, call Meta, and store results and durable snapshots through `database/`; Sandbox creation is a separate explicitly enabled flow.
- `frontend/` is the Next.js App Router application. It calls the backend only through `frontend/src/services/api.ts`, configured by `NEXT_PUBLIC_API_BASE_URL`.
- `archive/` holds parked, out-of-scope AI, COD/analysis, bot, and WhatsApp/webhook code. Active modules must not import from it.
- `tests/` contains the active pytest API tests. External database/provider boundaries are mocked.
- `frontend/dashbord/` is retained as a style reference and is not the active application.

The allowed active dependencies are: database code may use the logger; providers may use the logger; backend may use the logger, database, and providers; frontend communicates only with the backend API. `archive/` is not part of the active dependency graph.

## Supported API

These are the 19 active API endpoints:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Basic service health |
| `GET` | `/api/status` | Safety mode, emergency-stop, and service status |
| `POST` | `/api/emergency-stop` | Persistently activate emergency stop |
| `GET` | `/api/accounts` | List MySQL-backed ad accounts |
| `PATCH` | `/api/accounts/{account_id}/toggle` | Enable or disable an account |
| `GET` | `/api/ads/campaigns` | Read stored campaigns |
| `GET` | `/api/ads/adsets` | Read stored ad sets |
| `GET` | `/api/ads/insights` | Read stored insights |
| `POST` | `/api/ads/sync` | Manually sync enabled accounts from Meta |
| `GET` | `/api/settings` | Read dashboard settings and safe status values |
| `PUT` | `/api/settings` | Update supported dashboard settings |
| `GET` | `/api/info` | Safe configuration, MySQL table counts, provider status, and endpoint inventory |
| `POST` | `/api/ai-agent/chat` | Existing AI agent chat endpoint |
| `GET` | `/api/snapshots` | List saved snapshot batches |
| `GET` | `/api/snapshots/compare` | Read snapshot items and metric deltas |
| `PATCH` | `/api/snapshots/items/{item_id}` | Edit a saved snapshot item or note |
| `DELETE` | `/api/snapshots/items/{item_id}` | Delete a saved snapshot item |
| `GET` | `/api/sandbox/status` | Read Sandbox token/configuration status without exposing credentials |
| `POST` | `/api/sandbox/ads` | Create paused test objects using only the dedicated Sandbox token |

MySQL is the source of truth for accounts; `accounts.json` is only a one-time import source. Auto-sync and Sandbox creation are disabled by default and controlled through MySQL `system_state`; auto-sync intervals are clamped to 20–60 minutes. Emergency stop is persisted in MySQL and blocks Meta calls and syncs while active. Normal syncs are read-only; explicit Sandbox creation uses only `META_SANDBOX_ADS_TOKEN` and creates paused objects. Structured errors include `{ "error_code": "...", "message": "...", "layer": "...", "endpoint": "...", "timestamp": "..." }`; Meta error `#200` maps to HTTP 403, other Meta errors to 502, database errors to 500, and emergency-stop refusal to 423.
