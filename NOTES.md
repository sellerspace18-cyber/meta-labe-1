# Meta Lab notes

## Implemented

- Replaced the Streamlit entry point with a FastAPI application in `api/` and a Next.js App Router dashboard in `frontend/`.
- Kept the configured default safety mode at `READ_ONLY`. Added an API emergency-stop action that latches on for the running process.
- Added API contracts and routes for health, safety, ads, overview, Meta discovery and sync, waste analysis, AI analysis, settings, and verified WhatsApp webhooks.
- Moved Meta data persistence and AI usage accounting into `services/`. Provider modules now handle their external API calls without importing MySQL code.
- Made `analysis/` calculations take their inputs instead of opening the database.
- Added pluggable AI provider adapters for Anthropic, Gemini, and OpenAI-compatible providers. AI analysis accepts no free text and sends aggregate report numbers only.
- Added an English light glass-style frontend with Overview, Ads & Insights, COD & Waste Radar, AI Analyst, and Settings & Info pages. Filtering, Meta sync, radar runs, and AI analysis require explicit button actions.
- Added a single frontend API client at `frontend/src/services/api.ts` using `NEXT_PUBLIC_API_URL`.
- Added safe `.env.example`, `frontend/.env.local.example`, `.gitignore`, `PROJECT_MAP.md`, and `PROJECT_VARIABLES.md`.
- Added `API_HOST`, `API_PORT`, and `CORS_ORIGINS` to the existing `.env` only because those non-secret values were absent. Existing values were preserved.
- Removed the inactive Streamlit UI and standalone webhook server so browser and webhook HTTP traffic enters through `api/`.

## Run commands

From the project root:

```powershell
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

The API uses `API_HOST` and `API_PORT` from `.env`; the default port is `8001`. Open `/docs` on the configured API address to inspect and try the JSON contracts.

In another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Use the following commands before a frontend release:

```powershell
npm run lint
npm run build
```

If MySQL's schema needs setup, configure a reachable MySQL server and run `python -m data.database` from the project root.

## Verification completed

- `python -m compileall -q config.py main.py api data meta analysis ai services bot tests` — passed.
- `python -m unittest discover -s tests -v` — 5 FastAPI `TestClient` smoke tests passed. They cover health and read-only status, the AI request contract and anonymization, the latched emergency stop, and signed webhook verification.
- Started the app with `python main.py` — Uvicorn listened on the configured port `8001`. Live requests to `/api/health`, `/api/status`, and `/docs` returned HTTP 200; the reported mode was `READ_ONLY`.
- `npm run lint` — passed with no lint errors.
- `npm run build` — passed. Next.js compiled, TypeScript checked, and generated the five dashboard routes.
- Python dependencies installed in the existing project virtual environment. Node dependencies are recorded in `frontend/package-lock.json`.

Live MySQL, Meta, and AI provider calls were not part of these checks. They depend on external services and configured credentials; dashboard filters and explicit action buttons are the entry points for those operations.

## Safe operating notes

- Do not copy actual `.env` values into notes, tickets, logs, UI, or examples. `.env.example` uses placeholders only.
- A Meta discovery or sync is read-only. Writes to Meta remain guarded by `SAFETY_MODE` and the emergency stop.
- AI analysis does not accept a user prompt. It receives only anonymized aggregate ad metrics and alert totals; customer messages, names, phone numbers, account IDs, and Meta credentials are not sent to AI.
- The COD view reports ad spend alerts. COD order tracking is marked unavailable until an order data source is added.
- Add future work in the layers described in `PROJECT_MAP.md`; keep frontend requests in the one API client.

## Requested build steps

### Step 1 — archive out-of-scope code

- Commands run: `New-Item -ItemType Directory -Force archive\providers\meta, archive\backend\routers, archive\backend\services, archive\tests | Out-Null; git mv analysis archive\analysis; git mv bot archive\bot; git mv ai archive\providers\ai; git mv meta\whatsapp.py archive\providers\meta\whatsapp.py; git mv api\routers\webhooks.py archive\backend\routers\webhooks.py; git mv api\routers\ai.py archive\backend\routers\ai.py; git mv api\routers\analysis.py archive\backend\routers\analysis.py; git mv services\whatsapp.py archive\backend\services\whatsapp.py; git mv services\ai_analysis.py archive\backend\services\ai_analysis.py; git mv tests\test_api_smoke.py archive\tests\test_api_smoke.py; git --no-pager status --short`.
- Result: `git mv` succeeded for all listed files/directories. No frontend files or dashboard-template files were moved or modified.
- COD extraction: moved the existing `cod_waste_radar()` implementation verbatim to `archive/backend/services/cod_waste.py`; removed that function from the active shared reporting module so ads reporting remains available.
- Import cleanup: removed archived routers from `api/main.py` and moved the ads-only summary/alert calculations out of the archived `analysis/` package into `services/reporting.py`.
- Verification command: `rg "(?:from|import) (?:analysis|bot|ai)(?:\.|\s|$)|(?:from|import) (?:meta\.whatsapp|services\.whatsapp|api\.routers\.(?:ai|analysis|webhooks)|services\.ai_analysis)" api services data meta main.py config.py -g "*.py"`.
- Verification result: no matches; no active source imports the archived package modules or the moved WhatsApp/webhook/AI/COD routers/services.
- Verification command: `git --no-pager status --short; git --no-pager ls-files archive analysis bot ai meta/whatsapp.py api/routers services tests`.
- Verification result: all intended move destinations are present; active ads reporting and remaining health/settings/ads routers remain in place.

### Step 2 — add file logger and redaction

- Files added: `logger/__init__.py` and `logger/core.py`. Log paths are derived from `Path(__file__).resolve()` and the `logs/` directory is created when the logger module loads.
- Commands run: `python -m compileall -q logger`; then a `python -` heredoc exercised redaction with synthetic labeled-token, bearer, and API-key-like sample strings, wrote one INFO and one DB_CONN_ERR event, and asserted the format, separate files, and absence of the synthetic values from both log files.
- Result: `logger redaction and app/errors routing: PASS`; Python compilation passed.
- Secret handling: synthetic test strings are intentionally not repeated in this file; no actual secret source was opened.

### Step 3 — move MySQL modules and update imports

- Commands run: `New-Item -ItemType Directory -Force database | Out-Null; git mv data\database.py database\database.py; git mv data\repo.py database\repo.py; git mv data\schema.py database\schema.py`.
- Import changes: updated `database.database`, `database.repo`, and the active `services/` imports to reference `database/`; added `database/__init__.py`. Imports remain at module tops.
- Verification command: `python -m compileall -q database`.
- Verification result: passed.
- Verification command: `git --no-pager grep -n -E 'from data\.(database|repo|schema)|import data\.(database|repo|schema)' -- ':!archive/**'`.
- Verification result: no active old `data/` imports.
- Verification command: `python -c "import importlib.util; names=('database.database','database.repo','database.schema','logger.core','meta.ads','api.main','services.reporting'); missing=[name for name in names if importlib.util.find_spec(name) is None]; print('active module resolution:', 'PASS' if not missing else 'FAIL'); print('missing:', ', '.join(missing) if missing else 'none')"`.
- Verification result: active module resolution passed; no missing modules. Pylance's workspace-wide import scan still reports legacy `ai` and `data` references in archived files (which remain intentionally unchanged); its `meta` result conflicts with the runtime module-spec check, where `meta.ads` resolves.
- Secret handling: no `.env` or `accounts.json` was opened.

### Step 4 — persist emergency-stop state

- Schema change: added MySQL `system_state` with the requested `key`, `value`, and `updated_at` columns. The inspected schema did not contain an `accounts` table, so added one with `account_id`, `name`, `enabled`, `rate_limit_per_hour`, and `updated_at` to support the requested account import while preserving enabled state.
- Repository helpers: added `get_system_state()` and `set_system_state()`.
- Verification command: `python -m compileall -q database`.
- Verification result: passed.
- Verification command: `rg '"accounts"|"system_state"|def get_system_state|def set_system_state|enabled BOOLEAN|`key`|`value`' database -g "*.py"`.
- Verification result: both schemas, the enabled column, and both helpers are present.
- Static verification: an initial AST check used an invalid `AnnAssign.targets` attribute and failed; corrected command `python -c "import ast, pathlib; s=ast.parse(pathlib.Path('database/repo.py').read_text(encoding='utf-8')); names={n.name for n in s.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}; assert {'get_system_state','set_system_state'} <= names; t=ast.parse(pathlib.Path('database/schema.py').read_text(encoding='utf-8')); assert any(isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name) and n.target.id=='TABLES' for n in t.body); print('system-state helpers and schema declarations: PASS')"` passed.
- Secret handling: no `.env` or `accounts.json` was opened.

### Step 5 — import account configuration once

- Added `_import_accounts_json_once()` to the database initializer. It only opens `config.ACCOUNTS_FILE` at runtime after confirming the `accounts` table is empty and the import marker is pending; imported values are limited to account ID, name, enabled state, and rate limit. A `system_state` marker prevents repeat imports, including when the source list is empty.
- Command run: `python -m compileall -q database`.
- Result: `database compile after account import: PASS`.
- Verification command: `rg 'accounts_json_imported|SELECT account_id FROM accounts|ACCOUNTS_FILE\.open|INSERT INTO accounts' database/database.py`.
- Verification result: the runtime importer checks the table before the account-file open and persists the marker and account rows.
- Secret handling: the importer implementation was written without inspecting the real file; no `.env` or `accounts.json` was opened.

### Step 6 — structured database errors and final verification

- Database connection/query/schema/import/upsert/cursor/rollback failures now log generic, redacted explanations through `logger/` and raise `DatabaseError`, whose `as_dict()` returns only `error_code` and `message`. Database exception causes are suppressed to prevent raw driver details from appearing in tracebacks. The settings repository no longer swallows MySQL errors as default values.
- Removed now-unused AI usage tables and repository functions because the AI analyst implementation was archived.
- Redaction follow-up: `python -m compileall logger; @' ... '@ | python -` tested labeled passwords, JSON password fields, API-key labels, bearer values, prefixed keys, and opaque strings with synthetic placeholders. Result: `logger redaction edge cases: PASS`.
- Required verification command: `python -m compileall database logger`.
- Required verification result: `PASS`.
- Syntax/type diagnostics: Pylance file syntax checks and diagnostics returned no errors for the database and logger modules.
- Import verification command: `git --no-pager grep -n -E '(from|import) archive\.|from (analysis|ai|bot)\.|from data\.(database|repo|schema)' -- ':!archive/**'`.
- Import verification result: no active source imports archive modules or the moved database modules.
- Formatting verification: an initial `git diff --check` found an extra blank line at EOF in `services/reporting.py`; removed it and reran `git diff --check`, which passed. Git emitted only line-ending normalization warnings.
- MySQL table-check script run: PowerShell here-string piped to `python -`; it imported `config`, `mysql.connector`, `DatabaseError`, `init_db`, `TABLES`, and `ErrorCode/log_error`, called `init_db()`, queried `information_schema.tables`, and printed a JSON error on failure. Result: failed before connecting because runtime configuration validation raised `CONFIG_ERR` with the safe message `MYSQL_DATABASE must be a simple database identifier.` The script also logged `DB_CONN_ERR` for its failed verification, as requested.
- Non-mutating connection verification: PowerShell here-string piped to `python -`; it connected without selecting a database and checked the configured schema in `information_schema`. Result: logged `DB_CONN_ERR` and printed only `{"error_code": "DB_CONN_ERR", "message": "MySQL schema verification failed."}`.
- Connection error serialization check: PowerShell here-string piped to `python -`, calling `database.database._connect()` and printing `DatabaseError.as_dict()`. Result: `{"error_code": "DB_CONN_ERR", "message": "MySQL connection failed."}`; exit status was success for this expected failure-path assertion.
- The runtime emitted a dotenv parse warning for line 14 while loading configuration; neither `.env` nor `accounts.json` was opened or displayed by the audit or verification commands. The MySQL server/table check remains unverified because configuration validation and the connection attempt failed.

#### MySQL verification commands

The table check command was:

```powershell
@'
import json

import config
import mysql.connector
from database import DatabaseError
from database.database import init_db
from database.schema import TABLES
from logger import ErrorCode, log_error

try:
    init_db()
    connection = mysql.connector.connect(
        host=config.MYSQL_HOST,
        port=config.MYSQL_PORT,
        user=config.MYSQL_USER,
        password=config.MYSQL_PASSWORD,
        database=config.MYSQL_DATABASE,
        charset="utf8mb4",
    )
    try:
        cursor = connection.cursor()
        try:
            cursor.execute(
                "SELECT TABLE_NAME FROM information_schema.tables WHERE TABLE_SCHEMA = %s",
                (config.MYSQL_DATABASE,),
            )
            existing = {row[0] for row in cursor.fetchall()}
        finally:
            cursor.close()
    finally:
        connection.close()
    missing = sorted(set(TABLES) - existing)
    if missing:
        raise DatabaseError(ErrorCode.DB_QUERY_ERR, "One or more application tables are missing.")
    print(f"MySQL schema tables: PASS ({len(TABLES)} tables)")
except DatabaseError as error:
    log_error(ErrorCode.DB_CONN_ERR, "mysql_verify", "MySQL schema verification failed.")
    print(json.dumps(error.as_dict()))
    raise SystemExit(1)
except Exception:
    log_error(ErrorCode.DB_CONN_ERR, "mysql_verify", "MySQL schema verification failed.")
    print(json.dumps({"error_code": "DB_CONN_ERR", "message": "MySQL schema verification failed."}))
    raise SystemExit(1)
'@ | python -
```

The non-mutating connection/schema query command was:

```powershell
@'
import json

import config
import mysql.connector
from database.schema import TABLES
from logger import ErrorCode, log_error

try:
    connection = mysql.connector.connect(
        host=config.MYSQL_HOST,
        port=config.MYSQL_PORT,
        user=config.MYSQL_USER,
        password=config.MYSQL_PASSWORD,
        charset="utf8mb4",
    )
    try:
        cursor = connection.cursor()
        try:
            cursor.execute(
                "SELECT TABLE_NAME FROM information_schema.tables WHERE TABLE_SCHEMA = %s",
                (config.MYSQL_DATABASE,),
            )
            existing = {row[0] for row in cursor.fetchall()}
        finally:
            cursor.close()
    finally:
        connection.close()
    missing = sorted(set(TABLES) - existing)
    if missing:
        raise RuntimeError("One or more application tables are missing.")
    print(f"MySQL schema tables: PASS ({len(TABLES)} tables)")
except Exception:
    log_error(ErrorCode.DB_CONN_ERR, "mysql_verify", "MySQL schema verification failed.")
    print(json.dumps({"error_code": "DB_CONN_ERR", "message": "MySQL schema verification failed."}))
    raise SystemExit(1)
'@ | python -
```
