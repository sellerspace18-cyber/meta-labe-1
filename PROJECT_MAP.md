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
- `tests/`: active pytest suite.

Keep dependencies one-way: persistence code does not import backend logic, providers do not import the database/backend, and the frontend communicates through the API. The WhatsApp bridge remains isolated.

## Service and endpoint map

All routes below are under `/api`; use `/api/info` for the runtime-generated full endpoint inventory.

| Service | Frontend Route | Backend Endpoint Prefix | Purpose |
| --- | --- | --- | --- |
| Meta Ads — Tree & Extract | `/meta-hierarchy/tree` | `/api/meta-hierarchy` | Extract Meta nodes and browse the stored hierarchy |
| Meta Ads — Explorer | `/meta-hierarchy` | `/api/meta-hierarchy` | Filter and inspect Meta performance data |
| Meta Ads — Breakdowns | `/meta-hierarchy/breakdowns` | `/api/meta-hierarchy` | Review and extract stored insight breakdowns |
| Noyau / Connections — Providers | `/ads-configuration` | `/api/providers` | Manage providers, credentials, readiness, and provider health |
| Noyau / Connections — Variables & Keys | `/ads-configuration/variables` | `/api/providers` | Manage provider variables and keys |
| Noyau / Connections — Traffic & Shield | `/ads-configuration/traffic` | `/api/gateway` | Inspect outbound traffic and configure gateway safeguards |
| Noyau / Connections — System Health | `/ads-configuration/health` | `/api/system` | Review system health and service errors |
| WhatsApp Web — Inbox & Chat | `/whatsapp-web` | `/api/whatsapp-web` | Review sessions, conversations, messages, and drafts |
| WhatsApp Web — Sessions & QR | `/whatsapp-web/sessions` | `/api/whatsapp-web` | Manage bridge sessions and QR connection state |
| Pages | `/pages` | `/api/pages` | Read, sync, and manage Meta Pages content |
| Messaging | `/messaging` | `/api/messaging` | Handle Meta Cloud API messaging and webhooks |
| AI Agent | `/ai-agent` | `/api/ai-agent` | Chat with the configured DeepSeek assistant |

`/api/health`, Meta webhook verification/ingress, and the bridge webhook/event routes have their own route-level auth behavior; other application routes use the existing authentication dependency. `backend/modules_registry.py` is the source of truth for feature router registration and `backend/main.py` for middleware.

## Local operations and safety

`open.bat` starts the API (`8001`), Baileys bridge (`8002`), and Next.js frontend (`3000`) in separate windows. `backup_db.bat` and `restore_db.bat` use the local Python helper and `.env` MySQL settings; dumps are written to ignored `backups/`. Keep `SAFETY_MODE=READ_ONLY` unless a specific guarded write is intended.
