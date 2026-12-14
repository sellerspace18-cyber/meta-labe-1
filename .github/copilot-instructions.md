# meta-lab: permanent rules

## Security
- Never print, log, return or write raw tokens, passwords or .env values. Use variable names or masks (****1234).
- Never open .env or accounts.json. Read key names from .env.example only.
- SAFETY_MODE=READ_ONLY by default.
- The logger must redact anything resembling a token or password.

## Code quality
- All imports at the top of the file. Never inside functions.
- No dead code, no stubs, no obvious comments. Small single-purpose files.
- No hardcoded paths. Use pathlib.Path(__file__).resolve() and config.py / .env.
- Only implement what the task names. No extra pages or features.

## Scope
Only: health and safety status (READ-ONLY + emergency stop), accounts list and
toggle, Meta ads/insights read from MySQL plus manual Sync from Meta, settings.
Out-of-scope code (AI analyst, COD, WhatsApp, webhooks, analysis, bot) goes to
archive/ and is not rebuilt in the new layers.

## Layers (each imports only from layers below it)
logger -> database -> providers -> backend -> frontend
- logger/: logging only. Writes logs/app.log and logs/errors.log, defines error codes, redacts secrets.
- database/: MySQL only. No Meta, no HTTP, no UI.
- providers/: external APIs only (providers/meta/, providers/ai/). No DB, no HTTP server code.
- backend/: FastAPI on port 8001. The only bridge between frontend and database+providers.
  Sync flow lives in backend/services/sync_service.py: call providers/meta, then store via database/.
- frontend/: Next.js App Router, TypeScript, Tailwind. Talks only to backend through src/services/api.ts using NEXT_PUBLIC_API_URL.
- archive/: parked out-of-scope code. Nothing imports from it.
- logs/: app.log and errors.log.

## Decisions
- MySQL is the source of truth for accounts. accounts.json is only a one-time import.
- Emergency stop sets a flag persisted in MySQL. While set, all Meta calls and syncs are refused.
- Keep frontend/dashbord/ until the new frontend is built and verified. Use it only as a style reference.

## Errors
Codes: DB_CONN_ERR, DB_QUERY_ERR, META_AUTH_200, META_API_ERR, CONFIG_ERR, INTERNAL_ERR.
Log format: [timestamp] [ERROR_CODE] [module] - explanation.
Every caught error returns {"error_code": "...", "message": "..."} with a proper HTTP status
(Meta #200 -> META_AUTH_200 / 403, other Meta errors -> 502, DB -> 500).

## Working method
- Finish and verify the current step before touching the next.
- After each step, append the exact commands run and their results to NOTES.md.
- If a verification fails, fix it and re-run. Do not move on.