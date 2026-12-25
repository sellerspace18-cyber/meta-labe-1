# Meta Lab — current state

- Architecture: open plug-and-play Noyau, fault-isolated modules, sockets from `backend/services/capability_hub.py`, generic naming.
- Tenant isolation: `owner_user_id` is resolved through `resolve_workspace_owner_id`; alpha admin `bibich` may access configured workspaces and requires explicit write checks.
- Layer flow: `logger -> database -> providers -> backend -> frontend`; `whatsapp_web_bridge/` is isolated.
- Modules: registry = `backend/modules_registry.py`; frontend navigation = `frontend/src/config/navigation.ts`.
- Deploy-ready: use environment/config values; do not add hardcoded Windows paths, localhost, or `127.0.0.1`.
- SAFETY_MODE=READ_ONLY default; never open or print `.env`, `frontend/.env.local`, or `accounts.json`.
- Red-zone files: never edit without explicit permission: `config.py`, `database/crypto.py`, `logger/core.py`, `database/database.py`, `database/schema.py`, `database/init.py`, `backend/services/auth.py`, `backend/routers/auth.py`, `database/users_repo.py`, `backend/services/gateway.py`, `backend/routers/gateway.py`, `database/traffic_repo.py`, `backend/services/sync_service.py`, `providers/meta/client.py`, `frontend/src/services/api.ts`, `backend/services/whatsapp_events.py`.
- Verified: Meta Connect/OAuth; local hierarchy CRUD/snapshots/breakdowns; AI Chat + DeepSeek + `AskAIButton`; WhatsApp 4-view tinted UI, Bulk Send, admin phone commands, media+caption, Download, Quick Replies.
- WhatsApp auto-reply: MySQL-only settings; no handoff auto-pause or `WA_AUTO_ANALYZE` gate remains in runtime flow.
- Data: `0 = 0` and `"0E-8"` renders `0`; `NULL = —`; DECIMAL(20,8); never sum `reach`.
- Pending: live Auto-Reply end-to-end; reconcile `meta_extracted_nodes` with normalized `meta_*` tables; COD low-budget break-even/stop-loss guard; optional WhatsApp Cloud templates.
- Duplicate paths to preserve until usage/rollback review: `snapshot_*`, `ads_snapshot_items`, `ad_accounts_info`, and normalized Meta tables plus `meta_extracted_nodes`.
- Validation baseline: architecture, WhatsApp, hierarchy, tree CRUD, breakdown, and sync/analytics tests pass. Run requested frontend lint/build plus `git diff --check`.
