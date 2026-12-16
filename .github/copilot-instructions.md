# meta-lab: permanent rules

## Security
- Never open, read, write, or print `.env` or `accounts.json`; read key names from `.env.example` only.
- Treat `APP_ENCRYPTION_KEY` and `MYSQL_PASSWORD` as secrets; never print, log, or return their values. Use variable names or masks (****1234).
- SAFETY_MODE=READ_ONLY by default.
- The logger must redact values resembling tokens or passwords.

## Code quality
- Keep all imports at the top of each file.
- Use small, single-purpose files; avoid dead code and stubs.
- Do not hardcode paths; use `pathlib.Path(__file__).resolve()` and project configuration.

## Scope
- Meta Ads and Sandbox.
- Noyau Providers and Vault.
- Meta Pages.
- Meta Cloud API (`messaging`).
- DeepSeek AI Chat.
- The isolated `whatsapp_web_bridge/` four-stage conversation pipeline:
  Ingestion -> DeepSeek Understanding -> Phone-linked Storage -> Human-approved Draft Reply.

## Layers (each imports only from layers below it)
`logger -> database -> providers -> backend -> frontend`
- `whatsapp_web_bridge/` is a standalone, isolated Baileys service.
- Keep layer dependencies one-way; the backend bridges the frontend to database and providers.

## Errors
Codes: `DB_CONN_ERR`, `DB_QUERY_ERR`, `META_AUTH_200`, `META_API_ERR`, `CONFIG_ERR`, `INTERNAL_ERR`.
- Log format: `[timestamp] [ERROR_CODE] [module] - explanation`.
- Caught errors return `{"error_code": "...", "message": "..."}` with an appropriate HTTP status.
- Meta error #200 -> `META_AUTH_200` / 403; other Meta errors -> 502; DB errors -> 500.

## Working method
- Finish and verify one step before moving to the next; fix failed verification and rerun it.
- Keep `NOTES.md` concise (max 40 lines, current state only).

## Red-Zone Core Files
AI agents must NOT modify any of the following files without explicit user permission in the prompt:
- `config.py`
- `database/crypto.py`
- `logger/core.py`
- `database/database.py`
- `database/schema.py`
- `database/init.py`
- `backend/services/auth.py`
- `backend/routers/auth.py`
- `database/users_repo.py`
- `backend/services/gateway.py`
- `backend/routers/gateway.py`
- `database/traffic_repo.py`
- `backend/services/sync_service.py`
- `providers/meta/client.py`
- `frontend/src/services/api.ts`
- `backend/services/whatsapp_events.py`