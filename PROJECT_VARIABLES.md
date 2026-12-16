# Project variables

Keep real credentials in the local `.env` file. Do not copy credential values into code, examples, logs, API responses, or notes. `.env.example` contains placeholders.

## API and browser

| Variable | Purpose |
| --- | --- |
| `API_HOST`, `API_PORT` | Uvicorn bind address and port; port defaults to `8001`. |
| `CORS_ORIGINS` | Comma-separated browser origins; local development origins are used if empty. |
| `NEXT_PUBLIC_API_URL` | Public frontend API base URL, consumed by `frontend/src/services/api.ts`; defaults to `http://127.0.0.1:8001`. |

## Current API paths

Routes are rooted at `/api`; `/api/info` reports the full runtime endpoint inventory. Core operational endpoints are `GET /api/health`, `GET /api/system/health`, `GET /api/system/errors`, `POST /api/system/errors/{error_id}/resolve`, `DELETE /api/system/errors/prune`, and the authenticated gateway family under `/api/gateway/`. Other active route families include `/api/auth`, `/api/ads`, `/api/pages`, `/api/messaging`, `/api/whatsapp-web`, `/api/settings`, `/api/snapshots`, `/api/sandbox`, `/api/providers`, `/api/connections`, `/api/ai-agent`, and `/api/vault`.

## Safety and database

| Variable | Purpose |
| --- | --- |
| `SAFETY_MODE`, `EMERGENCY_STOP` | Write guard configuration; the default mode is `READ_ONLY`. |
| `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_DATABASE` | MySQL connection settings. |
| `MYSQL_PASSWORD` | Private MySQL credential; never expose or change as part of routine configuration work. |
| `MYSQL_POOL_SIZE` | MySQL connection pool size; defaults to `10`, accepts `1`–`32`. |
| `APP_ENCRYPTION_KEY` | Private key material for stored credentials; never expose or change as part of routine configuration work. |
| `AUTH_SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD` | Authentication/session bootstrap settings. |

## Providers and integrations

| Variables | Purpose |
| --- | --- |
| `META_*` | Meta API version, endpoints, app/page/business identifiers, phone IDs, and private access/verification credentials. |
| `AI_PROVIDER`, `AI_MODEL`, `AI_MONTHLY_CAP_USD`, `AI_SYSTEM_INSTRUCTIONS` | Default AI provider/model and spend configuration. |
| `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `DEEPSEEK_API_KEY`, `QWEN_API_KEY` | Private provider credentials; configure only providers in use. |
| `ANTHROPIC_API_URL`, `GEMINI_API_URL`, `OPENAI_API_URL`, `DEEPSEEK_API_URL`, `QWEN_API_URL` | Provider endpoint overrides. |
| `WA_BRIDGE_URL`, `WA_BRIDGE_SECRET` | Backend connection to the isolated WhatsApp Web bridge. |
| `WA_MAX_SENDS_PER_HOUR`, `WA_AUTO_ANALYZE` | WhatsApp outbound limit and opt-in automatic analysis. |

## Reporting

`DEFAULT_DATE_PRESET`, `ALERT_MAX_CPA`, `ALERT_MIN_SPEND`, `ALERT_MAX_FREQUENCY`, and `LOW_DATA_CLICKS` configure dashboard reporting. Legacy compatibility thresholds remain loaded by `config.py`.

## Paths and derived configuration

`config.py` derives `BASE_DIR`, `LOGS_DIR`, `ACCOUNTS_FILE`, `REPLIES_FILE`, and `ENV_PATH` from its own location using `pathlib`. CORS origins, provider key maps, and effective safety mode are parsed in memory; do not print secret-bearing maps. Project code and runtime data live in `backend/`, `database/`, `providers/`, `frontend/`, `logger/`, and the standalone `whatsapp_web_bridge/`.
