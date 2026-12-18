# Meta Lab — current state

- Layer flow: `logger/ -> database/ -> providers/ -> backend/ -> frontend/`.
- `whatsapp_web_bridge/` is a standalone Baileys service; outbound messages and drafts remain human-approved.
- MySQL uses a configurable connection pool (`MYSQL_POOL_SIZE`, default `10`) and additive WhatsApp query indexes.
- Authenticated system routes expose health status, service error tracking, resolution, and pruning.
- Service error messages are sanitized before persistence; `X-Request-ID` correlates API requests.
- WhatsApp thread/message deletion removes only unreferenced media inside the bridge media directory.
- `open.bat` manages local service windows; backup and restore scripts use `.env` and `backups/`.
- `SAFETY_MODE=READ_ONLY` is the default. Keep `NOTES.md` for current state only; future ideas belong in `IDEAS_BACKLOG.md`.
- Verify with the Python compile/test commands and frontend lint/build commands in `README.md`.
- Phase D modularizes database schemas, provider repositories, Pydantic schemas, frontend features, and service manifests.
- Backend modules are declared in `backend/modules_registry.py`; frontend navigation is declared in `frontend/src/config/navigation.ts`.
- New pages should use the reusable `frontend/src/components/ui/` Design System for consistent layout, disclosure, and copy controls.
