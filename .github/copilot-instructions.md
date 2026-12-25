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

## Current Architecture
- Open plug-and-play Noyau: `backend/services/capability_hub.py` is the credential/runtime socket source.
- `owner_user_id` isolation is mandatory; alpha-admin `bibich` may switch approved workspaces but write access must be explicitly checked.
- Keep modules fault-isolated; preserve layer dependencies.
- No hardcoded Windows paths or runtime localhost/127.0.0.1; use configuration/environment values.
- Generic names only; no legacy branding or obsolete route re-registration.

## Verified State
- Meta Connect/OAuth.
- Meta hierarchy local CRUD, snapshots, breakdowns, and sync.
- AI Chat, DeepSeek, and `AskAIButton`.
- WhatsApp Web 4-view tinted layout, Bulk Send, admin phone commands, media+caption, Download, Quick Replies.
- WhatsApp auto-reply settings are MySQL-only. No handoff auto-pause or `WA_AUTO_ANALYZE` runtime gate.

## Data Rules
- `0 = 0`; render `"0E-8"` as `0`, never `—`.
- `NULL = —`.
- Use `DECIMAL(20,8)`.
- Never sum `reach`.
- Preserve active legacy snapshot paths until separately verified: `snapshot_*`, `ads_snapshot_items`, `ad_accounts_info`.
- `meta_extracted_nodes` and normalized `meta_*` tables currently share the hierarchy data path; do not delete or merge without migration/rollback review.

## Known Pending
- Verify live WhatsApp auto-reply end-to-end.
- Reconcile hierarchy raw nodes vs normalized tables.
- Add low-budget COD break-even and stop-loss guard.
- WhatsApp Cloud API templates are optional/later.

## Adding a New Service Module

1. Add the router and declare it in `backend/modules_registry.py` with a unique key and explicit `requires_auth`.
2. Add domain tables or additive migrations under `database/schema_modules/` and let `database/schema.py` merge them in order.
3. Add Pydantic contracts under `backend/schemas/` and re-export them from `backend/schemas/__init__.py`.
4. Add an enabled frontend item to `frontend/src/config/navigation.ts` when the service needs navigation.
5. Keep one-way layer dependencies and run compile, pytest, lint/build, and `git diff --check`.