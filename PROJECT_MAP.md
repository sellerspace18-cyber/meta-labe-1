# Project map

## Architecture and ownership

```text
logger/ -> database/ -> providers/ -> backend/ -> frontend/
```

- `logger/`: redacted application/error logging.
- `database/`: MySQL schema, pooled connections, repositories, account/configuration data, traffic controls, and service error records.
- `providers/`: external API clients for Meta, DeepSeek, and the isolated WhatsApp bridge.
- `backend/`: FastAPI routers and services; bridges the frontend to repositories and providers.
- `frontend/`: Next.js dashboard; API calls are centralized in `frontend/src/services/api.ts` and use `NEXT_PUBLIC_API_URL`.
- `whatsapp_web_bridge/`: standalone Baileys service with its own session and media directories; backend ingestion stores messages/drafts in MySQL.
- `tests/`: active pytest suite. `archive/`: inactive legacy modules.

Keep dependencies one-way: persistence code does not import backend logic, providers do not import the database/backend, and the frontend communicates through the API. The WhatsApp bridge remains isolated.

## Current API surface

All routes below are under `/api`; use `/api/info` for the runtime-generated full endpoint inventory.

| Area | Current routes |
| --- | --- |
| Health and safety | `GET /health`, `GET /status`, `POST /emergency-stop` |
| Authentication | `POST /login`, `POST /logout`, `GET /me`, user and credential administration |
| Ads and sync | Accounts, campaigns, ad sets, insights, sync, and sync status |
| Pages and messaging | Page sync/read/publish, messaging webhooks, and WhatsApp Cloud API |
| WhatsApp Web | Sessions, customer threads, messages, media, drafts, webhook, and event stream |
| Gateway | `GET /gateway/summary`, `GET /gateway/logs`, rule updates, circuit reset, and log pruning |
| System operations | `GET /system/health`, error list/resolve/prune |
| Other authenticated features | Settings, info, snapshots, sandbox, providers, connections, AI chat, and Vault |

`/api/health`, Meta webhook verification/ingress, and the bridge webhook/event routes have their own route-level auth behavior; other application routes use the existing authentication dependency. `backend/main.py` is the source of truth for router registration and middleware.

## Local operations and safety

`open.bat` starts the API (`8001`), Baileys bridge (`8002`), and Next.js frontend (`3000`) in separate windows; `close.bat` closes those named windows. `backup_db.bat` and `restore_db.bat` use the local Python helper and `.env` MySQL settings; dumps are written to ignored `backups/`. Keep `SAFETY_MODE=READ_ONLY` unless a specific guarded write is intended.
