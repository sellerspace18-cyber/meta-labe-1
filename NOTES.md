# Meta Lab notes

## Current project status

- The active stack is `logger/ -> database/ -> providers/ -> backend/ -> frontend/`, with parked features in `archive/` and active API tests in `tests/`. See `PROJECT_MAP.md` for layer boundaries and the 19 registered API endpoints.
- The application supports health/safety status, emergency stop, MySQL-backed account listing/toggling, stored ads and insights, manual and optional scheduled Meta sync, durable snapshots, settings, and guarded Sandbox ad creation.
- `SAFETY_MODE=READ_ONLY` is the default. Sync reads Meta data only; Sandbox ad creation is separately opt-in, uses its dedicated token, and creates paused objects. The emergency-stop flag is persisted in MySQL and blocks Meta calls and syncs while active.
- MySQL is the source of truth for accounts. `accounts.json` is only a one-time import source.
- `.env.example` and `frontend/.env.local.example` contain safe placeholders/local URLs only. Never copy real credentials into docs, logs, UI, or examples.
- `frontend/dashbord/` remains in place as a style reference; do not remove it until the replacement frontend receives visual sign-off.

## Setup and run

From the project root in PowerShell, create and activate a virtual environment and install Python dependencies:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Set local MySQL connection values and (when testing live sync) a Meta Ads token in `.env`. Initialize the configured MySQL database and tables:

```powershell
python -m database.database
```

Start the backend from the project root:

```powershell
uvicorn backend.main:app --port 8001
```

In a second terminal, set up and start the frontend:

```powershell
Set-Location frontend
if (-not (Test-Path .env.local)) { Copy-Item .env.local.example .env.local }
npm ci
npm run dev
```

Run the backend tests from the project root with the virtual environment active:

```powershell
pytest
```

## Safety and verification

- Keep `SAFETY_MODE=READ_ONLY` for normal operation. Manual and optional scheduled sync read Meta data; only explicit, enabled Sandbox ad creation writes paused test objects.
- Emergency stop is a MySQL-persisted flag. While active, Meta calls and syncs are refused.
- Never open or publish `.env`, `frontend/.env.local`, or `accounts.json` when reviewing configuration. The example files are the safe source for configuration names.
- Final required verification commands are recorded in the Final Report below. Tests mock the external database/provider boundaries; they do not prove live service access.

The implementation history below records the staged cleanup and prior checks. For current setup, architecture, and final verification status, use this section and the Final Report.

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

### Step 9 — restrict reporting to database ads loading

- Removed `build_summary`, `detect_alerts`, `report_bundle`, their helper, and the dependent legacy overview route.
- Verification command: `python -m compileall -q backend\services\reporting.py backend\routers\ads.py; if ($?) { Write-Output 'reporting and dependent route compilation: PASS' }; python -c "import ast, pathlib; tree=ast.parse(pathlib.Path('backend/services/reporting.py').read_text(encoding='utf-8')); functions=[node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]; assert functions == ['load_ads_data'], functions; print('reporting function surface: PASS')"`.
- Verification result: compilation passed and AST inspection found only `load_ads_data`.
- Verification command: `rg 'def (build_summary|detect_alerts|report_bundle)|report_bundle\(' backend -g "*.py"`.
- Verification result: no active backend reporting references to the deleted functions.
- Secret handling: no `.env` or `accounts.json` was opened.

### Step 10 — restrict FastAPI routes and add structured error handling

- Implemented only `GET /api/health`, `GET /api/status`, `POST /api/emergency-stop`, `GET /api/accounts`, `PATCH /api/accounts/{account_id}/toggle`, `GET /api/ads/campaigns`, `GET /api/ads/adsets`, `GET /api/ads/insights`, `POST /api/ads/sync`, `GET /api/settings`, and `PUT /api/settings`. Disabled the generated docs routes.
- Error handlers now return the required `{error_code, message}` body; database errors map to 500, Meta auth error #200 to 403, other Meta errors to 502, and emergency-stop refusal to 423. API errors are logged through `logger/`.
- Verification command: `venv\Scripts\python.exe -m compileall -q backend; if ($?) { Write-Output 'backend compilation: PASS' }`.
- Verification result: backend compilation passed. The system `python` does not have FastAPI; subsequent API validation used the existing project `venv`.
- Verification command: `venv\Scripts\python.exe -c "from backend.routers import ads, health, settings; routers=(health.router, ads.router, settings.router); routes=sorted((method, '/api'+route.path) for router in routers for route in router.routes for method in route.methods if method not in {'HEAD','OPTIONS'}); expected=sorted([('GET','/api/health'),('GET','/api/status'),('POST','/api/emergency-stop'),('GET','/api/accounts'),('PATCH','/api/accounts/{account_id}/toggle'),('GET','/api/ads/campaigns'),('GET','/api/ads/adsets'),('GET','/api/ads/insights'),('POST','/api/ads/sync'),('GET','/api/settings'),('PUT','/api/settings')]); assert routes == expected, routes; print('active route inventory: PASS')"`.
- Verification result: route inventory exactly matches the requested 11 endpoints; FastAPI's included routers are lazy, so inventory was read from the three registered routers.
- Verification command: `venv\Scripts\python.exe -c "from fastapi.testclient import TestClient; from backend.main import app; response=TestClient(app).get('/api/health'); assert response.status_code == 200 and response.json() == {'status':'ok','service':'meta-lab-api'}, response.text; print('FastAPI TestClient health: PASS (200)')"`.
- Verification result: health endpoint returned the expected HTTP 200 response.
- Verification command: `git diff --check; if ($?) { Write-Output 'git diff --check: PASS' }`.
- Verification result: passed; only Git line-ending normalization warnings were reported.
- Secret handling: no `.env` or `accounts.json` was opened.

### Step 11 — verify structured API error mapping

- Verification command: a PowerShell here-string piped to `venv\Scripts\python.exe -` used FastAPI `TestClient` and mocks for `/api/ads/sync` (Meta auth error #200 and other Meta error), `/api/accounts` (database query error), and `/api/settings` (invalid secret-setting field).
- Verification result: all four responses matched the required `{error_code, message}` shape and mapped to 403 `META_AUTH_200`, 502 `META_API_ERR`, 500 `DB_QUERY_ERR`, and 422 `CONFIG_ERR`.
- The first test mock targeted the service symbol after the router had imported its alias and did not intercept the request; corrected the mock target to `backend.routers.ads.list_accounts`. The corrected verification passed.
- Secret handling: verification used synthetic error messages only; no `.env` or `accounts.json` was opened.

### Step 12 — reconcile imports and entry point

- Updated root `main.py` to launch `backend.main:app` and refreshed `PROJECT_MAP.md` for the moved layers, supported routes, and run command.
- Verification command: `venv\Scripts\python.exe -m compileall -q database logger providers backend main.py; if ($?) { Write-Output 'moved application compilation: PASS' }; venv\Scripts\python.exe -c "from backend.main import app; from main import main; print('backend application and root launcher imports: PASS')"`.
- Verification result: compilation and imports passed.
- Verification command: `rg '^[ \t]+(from|import) ' backend database logger providers tests main.py config.py -g "*.py"`.
- Verification result: no imports were found inside functions or blocks.
- Verification command: `rg '^(from|import) (api|services|meta|data|ai|analysis|bot)(\.|\s|$)' backend database logger providers tests main.py config.py -g "*.py"`.
- Verification result: no stale active imports were found.
- Verification command: `git diff --check; if ($?) { Write-Output 'git diff --check: PASS' }; rg 'backend\.main:app' main.py`.
- Verification result: whitespace check passed and root launcher points to `backend.main:app`.
- Secret handling: no `.env` or `accounts.json` was opened.

### Step 13 — add endpoint and error-path tests

- Added `tests/test_api.py` with TestClient coverage for all 11 supported endpoints, account/settings validation, structured database and Meta errors, and the persisted emergency-stop sync refusal. External provider and DB boundaries are mocked.
- Added `pytest>=8.0` to `requirements.txt` because the requested test runner was absent from the existing project environment; installed it with `venv\Scripts\python.exe -m pip install "pytest>=8.0"`.
- Added `pytest.ini` with `testpaths = tests` so archived legacy tests are not collected as active tests. The initial `venv\Scripts\python.exe -m pytest -q` run collected an archived smoke test with obsolete imports and failed; after limiting discovery to `tests/`, the suite passed.
- Verification command: `venv\Scripts\python.exe -m compileall -q database logger providers backend; if ($?) { Write-Output 'requested compileall modules: PASS' }`.
- Verification result: `requested compileall modules: PASS`.
- Verification command: `venv\Scripts\python.exe -m pytest -q`.
- Verification result: `17 passed in 4.73s`.
- Secret handling: tests use synthetic values and mocks; no `.env` or `accounts.json` was opened.

### Step 14 — final required verification

- The first `venv\Scripts\pytest.exe` invocation could not import `backend`; added `pythonpath = .` to `pytest.ini` and reran the executable successfully.
- Command run: `venv\Scripts\python.exe -m compileall database logger providers backend; if ($?) { Write-Output 'python -m compileall database logger providers backend: PASS'; venv\Scripts\pytest.exe }`.
- Result: compileall passed; `18 passed in 4.33s`.
- Command run: `venv\Scripts\uvicorn.exe backend.main:app --port 8001`.
- Result: Uvicorn started successfully on `127.0.0.1:8001`.
- Health request command: `$response = Invoke-WebRequest -Uri 'http://127.0.0.1:8001/api/health' -UseBasicParsing; if ($response.StatusCode -ne 200 -or $response.Content -ne '{"status":"ok","service":"meta-lab-api"}') { throw 'Health response did not match expected output.' }; Write-Output ('Live health request: HTTP ' + $response.StatusCode + ' ' + $response.Content); (Get-NetTCPConnection -LocalPort 8001 -State Listen | Select-Object -First 1 -ExpandProperty OwningProcess)`.
- Health result: `HTTP 200 {"status":"ok","service":"meta-lab-api"}`.
- Stop command: `Stop-Process -Id 79312; Start-Sleep -Seconds 1; $listener = Get-NetTCPConnection -LocalPort 8001 -State Listen -ErrorAction SilentlyContinue; if ($listener) { throw 'API port remained in use.' }; Write-Output 'Final Uvicorn process stopped after successful health verification.'`.
- Stop result: verification server stopped and port 8001 was released.
- Secret handling: no `.env` or `accounts.json` was opened.

### Step 2 — add metrics, durable snapshots, and snapshot maintenance

- Added normalized campaign/ad-set/ad conversions from Meta `actions` and ROAS from `purchase_roas`. Sync writes one new `sync_snapshots` batch per enabled account without removing older batches.
- Added isolated snapshot listing, comparison with metric deltas, and item edit/delete service and routes. Read routes use only `database/snapshots_repo.py`.
- Verification command: `.\venv\Scripts\python.exe -m compileall -q providers\meta\ads.py backend\services\sync_service.py backend\services\snapshots.py backend\routers\snapshots.py backend\schemas.py`.
- Verification result: passed.
- Verification command: `.\venv\Scripts\pytest.exe -q tests\test_snapshots_db.py tests\test_api.py`.
- Verification result: `30 passed in 20.71s`.
- Secret handling: no `.env`, `frontend/.env.local`, or `accounts.json` was opened.

### Step 2 — persist controls and schedule automatic sync

- Added MySQL `system_state`-backed auto-sync, interval, sandbox-enable, and emergency-stop controls. Intervals are bounded to 20–60 minutes; account toggles remain MySQL-backed.
- Added the async auto-sync loop to FastAPI lifespan and registered snapshot routes. The scheduler records automatic batches with source `auto`, checks emergency stop, and never invokes Meta during read endpoints.
- Verification command: `.\venv\Scripts\python.exe -m compileall -q backend\services\settings.py backend\services\scheduler.py backend\routers\settings.py backend\main.py backend\schemas.py`.
- Verification result: passed.
- Verification command: `.\venv\Scripts\pytest.exe -q tests\test_api.py`.
- Verification result: `27 passed in 17.07s`.
- Secret handling: no `.env`, `frontend/.env.local`, or `accounts.json` was opened.

### Step 2 — isolate and guard Sandbox ad creation

- Added `/api/sandbox/status` and explicit `/api/sandbox/ads` creation backed only by `META_SANDBOX_ADS_TOKEN`, `META_SANDBOX_AD_ACCOUNT_ID`, and `META_SANDBOX_PAGE_ID`. The campaign, ad set, and ad are created paused; emergency stop and the persisted Sandbox-enable flag are checked before every request.
- Updated `PROJECT_MAP.md` and `.env.example` with the new API surface and safe Sandbox configuration keys.
- Verification command: `.\venv\Scripts\python.exe -m compileall database logger providers backend`.
- Verification result: passed.
- Verification command: `.\venv\Scripts\pytest.exe`.
- Verification result: `38 passed in 17.38s`.
- Verification command: `git diff --check`.
- Verification result: passed; Git reported only existing LF-to-CRLF normalization warnings.
- Route inventory command: `.\venv\Scripts\python.exe -c "from backend.routers import ads, ai_agent, health, info, sandbox, settings, snapshots; routers=(health.router, ads.router, settings.router, snapshots.router, sandbox.router, info.router, ai_agent.router); routes=sorted((method, '/api'+route.path) for router in routers for route in router.routes for method in route.methods if method not in {'HEAD','OPTIONS'}); assert len(routes) == 19, routes; print('registered router inventory: PASS (19 endpoints)')"`
- Route inventory result: passed; all 19 declared endpoints were accounted for, including the existing AI-agent route.
- Meta call-boundary command: `rg "fetch_ad_account\(|requests\.post\(" backend providers -g "*.py"`.
- Meta call-boundary result: ad reads are called by sync service only; the only Meta POST is the isolated Sandbox provider.
- A direct `app.routes` inventory probe encountered FastAPI's lazy `_IncludedRouter` wrappers and returned no route entries; the corrected declared-router inventory above passed.
- Final validation used mocked provider/database boundaries. No live Meta calls were made; no `.env`, `frontend/.env.local`, or `accounts.json` was opened.

### Step 15 — final source invariants

- Verification command: `venv\Scripts\python.exe -c "import ast, pathlib; from backend.routers import ads, health, settings; routers=(health.router, ads.router, settings.router); routes=sorted((method, '/api'+route.path) for router in routers for route in router.routes for method in route.methods if method not in {'HEAD','OPTIONS'}); assert len(routes)==11, routes; tree=ast.parse(pathlib.Path('backend/services/reporting.py').read_text(encoding='utf-8')); functions=[node.name for node in tree.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))]; assert functions == ['load_ads_data'], functions; print('final route and reporting invariants: PASS')"`.
- Verification result: exactly 11 API routes and only `load_ads_data` in the reporting service.
- Verification command: `git diff --check; if ($?) { Write-Output 'final whitespace check: PASS' }; git --no-pager status --short`.
- Verification result: whitespace passed. Worktree contains the requested Python/backend/database/documentation/test changes; no `frontend/` files changed.
- Verification command: `rg '^[ \t]+(from|import) |^(from|import) (api|services|meta|data|ai|analysis|bot)(\.|\s|$)' backend database logger providers tests main.py config.py -g "*.py"`.
- Verification result: no nested imports or stale active package imports.

### Step 8 — move API and sync service into backend

- Command run: `git mv api backend; git mv services backend\services; git mv backend\services\meta_sync.py backend\services\sync_service.py; git --no-pager status --short; Get-ChildItem backend -Name; Get-ChildItem backend\services -Name`.
- Result: the FastAPI package moved to `backend/`, service modules moved to `backend/services/`, and `meta_sync.py` was renamed `sync_service.py`.
- Implementation: sync now reads the persistent emergency-stop state, refuses stopped syncs, calls `providers.meta`, and persists provider results via `database/`. Account repository operations now use MySQL; status and stop operations use `get_system_state`/`set_system_state`.
- Verification command: `python -m compileall -q database providers backend\services; if ($?) { Write-Output 'database, providers, and backend service compilation: PASS' }; python -c "from backend.services.sync_service import sync_enabled_accounts; from database.repo import get_system_state, set_system_state; print('moved service imports: PASS')"`.
- Verification result: compilation and moved service imports passed.
- Verification command: `git diff --check; if ($?) { Write-Output 'git diff --check: PASS' }`.
- Verification result: passed after removing an extra blank line found on the first check. Git emitted line-ending normalization warnings only.
- Secret handling: no `.env` or `accounts.json` was opened.

### Step 4 — persist emergency-stop state

- Schema change: added MySQL `system_state` with the requested `key`, `value`, and `updated_at` columns. The inspected schema did not contain an `accounts` table, so added one with `account_id`, `name`, `enabled`, `rate_limit_per_hour`, and `updated_at` to support the requested account import while preserving enabled state.
- Repository helpers: added `get_system_state()` and `set_system_state()`.
- Verification command: `python -m compileall -q database`.
- Verification result: passed.
- Verification command: `rg '"accounts"|"system_state"|def get_system_state|def set_system_state|enabled BOOLEAN|`key`|`value`' database -g "*.py"`.
- Verification result: both schemas, the enabled column, and both helpers are present.

### Step 16 — build the English glassmorphic frontend

- Removed the active `frontend/src/app/ai-analyst/` and `frontend/src/app/cod-waste/` pages and their navigation entries. The reference directory `frontend/dashbord/` was not modified.
- Updated `frontend/src/services/api.ts` to use `NEXT_PUBLIC_API_BASE_URL` with a `http://127.0.0.1:8001` fallback. It now contains only the 11 approved backend endpoints and parses `{error_code, message}` bodies into `ApiError`.
- Updated the dashboard shell, safety bar, Ads & Insights page, Settings page, shared UI components, and global glass-style CSS.
- Added live API and DB status polling, the persistent Emergency Stop control, MySQL account selection and toggles, campaign/ad-set/daily-insight views, manual Meta sync, and read-only settings status.
- Changed the `lint` script to `eslint src` and excluded `dashbord` from ESLint and TypeScript discovery so the untouched style reference is not type-checked or linted.

- Command run: `npm.cmd run lint` from `frontend/`.
- Result: passed with no lint errors or warnings.
- Command run: `npm.cmd run build` from `frontend/`.
- Result: passed. Next.js compiled successfully, TypeScript completed, and static routes were generated for `/`, `/ads`, `/settings`, and `/_not-found`.
- Route output:

```text
┌ ○ /
├ ○ /_not-found
├ ○ /ads
└ ○ /settings
```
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

### Step 7 — move Meta providers

- Command run: `New-Item -ItemType Directory -Force providers | Out-Null; git mv meta providers\meta; git --no-pager status --short; Get-ChildItem providers\meta -Name`.
- Result: `git mv` moved `meta/__init__.py`, `ads.py`, `client.py`, and `limits.py` under `providers/meta/`.
- Provider updates: added `providers/__init__.py`; moved all active provider imports to `providers.meta`; added typed `MetaAuthError`/`MetaAPIError` with logger reporting; removed the unused discovery and Meta write methods.
- Verification command: `python -m compileall -q providers; if ($?) { Write-Output 'provider compilation: PASS' }`.
- Verification result: `provider compilation: PASS`.
- Verification commands: `rg 'from (database|backend)(\.|\s|$)|import (database|backend)(\.|\s|$)' providers -g "*.py"` and `rg 'from meta\.|import meta\.' providers -g "*.py"`.
- Verification results: no provider imports of database/backend or the old top-level `meta` package.
- Secret handling: no `.env` or `accounts.json` was opened.

## Final Report

### What works and was verified

- The active layered architecture and all 12 supported API endpoints are documented in `PROJECT_MAP.md`.
- The root environment example contains only safe local settings and obvious replacement placeholders. The frontend example points to `NEXT_PUBLIC_API_BASE_URL`, matching the API client, and is explicitly allowed by `.gitignore`.
- The active Python packages compile successfully. The active pytest suite passes all 21 tests, including API behavior with external DB/provider boundaries mocked.
- Required final checks:
  - Command: `.\venv\Scripts\python.exe -m compileall database logger providers backend` — **PASS**.
  - Command: `.\venv\Scripts\pytest.exe` — **PASS**, 21 passed in 5.94s.
  - Command: `git diff --check` — **PASS**, no whitespace errors.
- The requested AI chat route is not included; `/api/info` reports AI configuration and availability without exposing key material.
- A safe-template consistency assertion passed. PowerShell script activation was blocked by the machine execution policy, so the existing virtual-environment executables were used directly; no execution policy was changed.

### Step 17 — modular backend updates

- Baseline command: `.\venv\Scripts\python.exe -m pytest tests/test_api.py -q`.
- Baseline result: **PASS**, 18 passed in 1.72s.
- Initial worktree inspection: `git status --short` reported one pre-existing change, `frontend/next-env.d.ts`; it is unrelated and will be preserved.
- An initial endpoint-inventory assertion failed because this FastAPI version lazily registers included routers. `.\venv\Scripts\python.exe -c "from backend.main import app; print(sorted((path, sorted(method.upper() for method in methods)) for path, methods in app.openapi()['paths'].items()))"` confirmed the complete route list; `/api/info` now reads the registered paths from the generated OpenAPI schema.
- Focused API test command: `.\venv\Scripts\pytest.exe tests/test_api.py -q`.
- Focused API test result after the inventory fix: **PASS**, 20 passed in 2.52s.
- Implemented the idempotent account import, structured error trace fields, and safe `/api/info` diagnostics; updated `PROJECT_MAP.md` for the additional endpoint and response contract.
- Final verification commands and results:
  - `.\venv\Scripts\python.exe -m compileall database logger providers backend` — **PASS**.
  - `.\venv\Scripts\pytest.exe` — **PASS**, 21 passed in 5.94s.
  - `git diff --check` — **PASS**. An earlier check found one blank line at the end of `backend/schemas.py`; it was removed and the final check passed.
- Secret handling: `.env`, `frontend/.env.local`, and `accounts.json` were not opened.

### Blocked or requiring manual verification

- Live MySQL connectivity/schema initialization has not been verified in this pass; configure a reachable server and local credentials before using the app against MySQL.
- Live Meta sync has not been verified; it requires valid local Meta credentials, enabled account records, and appropriate API permissions.
- Review the replacement frontend visually before removing the retained `frontend/dashbord/` style reference.
- `.env`, `frontend/.env.local`, and `accounts.json` were not opened.
## 2026-12-15

- Ran `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed (exit code 0).
- Ran `.\venv\Scripts\pytest.exe`
- Result: 27 tests passed in 8.37 seconds.
- Ran `git diff --check`
- Result: passed (exit code 0); Git reported an LF-to-CRLF warning for NOTES.md only.

### Step 18 — redesign and modularize the frontend

- Preserved `frontend/dashbord/` completely untouched.
- Replaced the active frontend shell and route entrypoints with an English dark SaaS design and strict feature folders under `frontend/src/features/`.
- Added a thin shared request helper and trace emitter in `frontend/src/services/api.ts`; feature-specific API clients own their endpoints.
- Added notifications, toast alerts, copyable trace records, Ads & Insights, AI Agent chat, App Info diagnostics, and Settings features.
- Did not open `.env`, `frontend/.env.local`, or `accounts.json`.
- Command run: `Set-Location 'C:\Users\pc\OneDrive\Desktop\HELPER\meta-lab\frontend'; npm.cmd run lint`
- Result: passed, `npm notice run eslint src`, no errors or warnings.
- Command run: `Set-Location 'C:\Users\pc\OneDrive\Desktop\HELPER\meta-lab\frontend'; npm.cmd run build`
- Result: passed. Next.js compiled successfully, TypeScript completed, all 7 static pages/prerequisite routes were collected, and `/`, `/ads`, `/ai-agent`, `/info`, and `/settings` were generated.

### Step 1 - database snapshots

- Ran `.\venv\Scripts\pytest.exe tests\test_snapshots_db.py tests\test_api.py -q`
- Result: passed, 30 tests in 9.15s.
- Ran `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed (exit code 0); all requested packages compiled.
- Ran `.\venv\Scripts\pytest.exe`
- Result: passed, 30 tests in 2.84s.
- Ran `git diff --check`
- Result: passed (exit code 0); Git reported LF-to-CRLF working-copy warnings only.

### Step 19 — make notification traces opt-in for successful actions

- Updated the shared frontend API helper so successful responses are recorded only when the caller marks an explicit user action; failures still produce structured traces and error toasts.
- Routine status, account, snapshot, and chat reads no longer add success notifications.
- Command run: `npx.cmd eslint src\services\api.ts src\features\notifications\NotificationProvider.tsx src\features\ads\api.ts src\features\ads\types.ts`
- Result: failed because it ran from the repository root and ESLint could not find paths under `src/`.
- Command run: `Set-Location frontend; npm.cmd run lint`
- Result: passed (`eslint src`, exit code 0).
- No `.env`, `frontend/.env.local`, or `accounts.json` was opened.

### Step 20 — deliver the four-page frontend control center

- Added the dark SaaS shell and focused navigation for Ads & Compare, Sandbox Ads, AI Agent, and Settings; `/` continues to redirect to `/ads`.
- Implemented confirmed snapshot comparison, nine KPI deltas, MySQL item edits/notes/deletes, and manual Meta sync in the ads feature.
- Added the schema-aligned, bodyless `POST /api/sandbox/ads` flow and explicit token/settings/emergency-stop readiness feedback.
- Added pending settings and account-toggle state with one `Confirm & Save` action. Updated the frontend API environment key to `NEXT_PUBLIC_API_URL`.
- Removed the obsolete App Info page and feature. `frontend/dashbord/` was not modified.
- First TypeScript build after adding the emergency-stop filter failed with `TS2304` because `chooseNewSnapshot` was placed outside the component. Moved the helper into `AdsFeature`, then reran validation successfully.
- Command run: `Set-Location frontend; npm.cmd run lint`
- Result: passed (`eslint src`, exit code 0); repeated after the final edits.
- Command run: `Set-Location frontend; npm.cmd run build`
- Result: the first check after the final filters reported the helper placement error; subsequent runs passed compilation and TypeScript, generated all 7 static pages, and reported `/`, `/ads`, `/ai-agent`, `/sandbox`, and `/settings`.
- Command run: `git --no-pager status --short; git --no-pager diff --check; git --no-pager diff --name-status; git --no-pager diff --stat`
- Result: `git diff --check` passed; only LF-to-CRLF working-copy warnings were reported. No `frontend/dashbord/` path appeared in the worktree.
- Secret handling: did not open `.env`, `frontend/.env.local`, or `accounts.json`; only read the safe `frontend/.env.local.example`.
- Step A - Classified 4-Level Meta Data Extraction, Storage, and Date Presets
- Command: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed (exit code 0).
- Command: `.\venv\Scripts\pytest.exe`
- Result: passed; 43 tests passed in 26.34s.
- Command: `git diff --check`
- Result: passed (exit code 0); Git emitted only an LF-to-CRLF working-copy warning for the pre-existing `frontend/next-env.d.ts` change.

### Step 21 — rebuild the Ads analytics drill-down UI

- Rebuilt only `frontend/src/features/ads/` and appended scoped analytics styling to `frontend/src/app/globals.css`.
- Added confirmed date/account/snapshot/baseline filtering, manual date-preset sync refresh, executive KPIs, creative-format performance, four local-only tabs, campaign drill-down, classified campaign/ad edit/delete actions, and demographics/placement breakdown panels.
- Did not modify `frontend/dashbord/` or any other feature folders.
- Command run: `Set-Location 'C:\Users\pc\OneDrive\Desktop\HELPER\meta-lab\frontend'; npm.cmd run lint`
- Result: first run found a React set-state-in-effect error and completed with exit code 1; removed the effect-driven defaulting and reran successfully. Final lint passed with exit code 0 and no warnings.
- Command run: `Set-Location 'C:\Users\pc\OneDrive\Desktop\HELPER\meta-lab\frontend'; npm.cmd run build`
- Result: passed with exit code 0. Next.js compiled successfully, TypeScript finished successfully, all 7 static pages were generated, and `/ads` was prerendered.
- Secret handling: did not open `.env`, `frontend/.env.local`, or `accounts.json`.

### Step 25 - single-owner/admin authentication and shared sessions

- Added the MySQL users table and repository with salted PBKDF2-SHA256 password hashes, first-user-only environment admin seeding, and credential operations.
- Added signed HMAC-SHA256 HttpOnly cookie sessions, login/logout/current-user endpoints, admin-only user listing/creation, and own/admin-target credential updates. Protected all API routers except health, login, and logout, and enabled credentialed localhost CORS.
- Added the shared frontend auth provider, login page, cookie-enabled API requests with 401 redirect, user identity/logout controls, and user/access management in Settings. `frontend/dashbord/` was left untouched.
- Added authenticated API test setup and auth tests for sessions, unauthenticated access, non-admin denial, credential updates, and admin seeding.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed (exit code 0).
- Command run: `.\venv\Scripts\pytest.exe tests\test_auth.py`
- Result: first run exposed a missing concrete 204 logout response status; fixed and reran successfully (4 passed).
- Command run: `.\venv\Scripts\pytest.exe`
- Result: passed; 61 tests passed in 20.06s.
- Command run: `Set-Location frontend; & $env:ComSpec /c 'npm.cmd run lint && npm.cmd run build'`
- Result: first lint run flagged synchronous state updates in effects; fixed and reran successfully. ESLint and production build passed, including TypeScript checks and `/login` static output.
- Command run: `git diff --check`
- Result: passed; only Git LF-to-CRLF working-copy warnings were reported.
- Secret handling: did not open `.env`, `frontend/.env.local`, or `accounts.json`.

### Step 22 — add sync progress and duplicate-sync protection

- Added a thread-safe in-memory sync lock and progress state, with status-only `GET /api/ads/sync/status`, five-stage updates, and a 409 response for overlapping manual syncs. Automatic sync skips rather than overlapping an active sync.
- Added the progress popup and 700 ms status polling to the Ads feature. Polling stops at terminal status, the sync button stays disabled while the request is active, and the classified view refreshes after success or failure.
- Added API tests for final stage reporting, a database/Meta-free status read, and duplicate-sync rejection. Updated the Meta provider callback to mark the start of audience/placement retrieval.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend; if ($?) { Write-Output 'compileall database logger providers backend: PASS'; .\venv\Scripts\pytest.exe }`
- Result: compileall passed; `45 passed in 35.94s`.
- Command run: `Set-Location 'C:\Users\pc\OneDrive\Desktop\HELPER\meta-lab\frontend'; cmd.exe /c "npm.cmd run lint && npm.cmd run build"`
- Result: lint passed and production build passed; TypeScript completed and all 7 static pages were generated.
- Command run: `git diff --check`
- Result: passed.
- `frontend/dashbord/` was left untouched. The pre-existing `frontend/next-env.d.ts` edit was preserved after Next.js build generation.

### Step 23 — add encrypted Meta connections and explicit verification

- Added the `meta_connections` and `meta_events_log` schemas, deterministic Fernet key derivation (APP_ENCRYPTION_KEY with MYSQL_PASSWORD fallback), and MySQL CRUD/event operations that never expose encrypted or decrypted credentials to API responses.
- Added isolated `/api/connections` CRUD, explicit `/verify`, and filtered `/events` endpoints. Verification calls Meta only after the explicit POST, updates permission/status timestamps, and records health/error events.
- Updated sync and sandbox orchestration to resolve enabled DB connections before falling back to environment tokens, keep Meta provider code independent of MySQL, and record Meta errors #190, #200, #80000, #4, and #613.
- Added the Ads Configuration frontend page, write-only credential form, masked connection cards, manual Verify action, account actions, and a confirm-to-apply events filter. `frontend/dashbord/` was not modified.
- Command run: `..\meta-lab\venv\Scripts\python.exe -m pip install "cryptography>=43.0"`
- Result: installed cryptography 51.0.1 and its required cffi/pycparser packages.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed (exit code 0).
- Command run: `.\venv\Scripts\pytest.exe tests\test_connections.py`
- Result: passed; 7 tests passed in 13.33s.
- Secret handling: did not open `.env`, `frontend/.env.local`, or `accounts.json`.

### Step 24 — verify Ads Configuration and Meta health/events

- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed (exit code 0), including the connection routes, token resolution, and Meta providers.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: the first full run reported 55 passed and one failed because token rotation also resets `last_verified_at`, which was missing from the repository's internal update allowlist. Added that internal field and reran the suite; final result: 56 passed in 16.52s.
- Command run: `Set-Location frontend; cmd.exe /c "npm.cmd run lint && npm.cmd run build"`
- Result: passed; ESLint and TypeScript checks succeeded, production build generated 8 static pages including `/ads-configuration`.
- Command run: `git diff --check`
- Result: passed; Git reported only LF-to-CRLF working-copy warnings.
- Worktree review: only requested database/backend/provider/configuration/frontend files, the focused tests, and directly related documentation are changed. `frontend/dashbord/` remains untouched.
- Secret handling: did not open `.env`, `frontend/.env.local`, or `accounts.json`.

### Step 25 - create the encrypted configuration vault and history

- Added the `config_vault` and `config_vault_history` tables, plus a transaction helper so previous versions are archived before rotation updates commit.
- Added encrypted vault persistence, explicit decrypt helpers, masked listings/history, status changes with error history, and environment fallback for internal reads.
- Added focused tests for encryption/reveal, rotation archive ordering, and plaintext-free listings.
- Command run: `.\venv\Scripts\python.exe -m compileall database`
- Result: passed; database modules compiled successfully.
- Command run: `.\venv\Scripts\pytest.exe tests\test_vault.py`
- Result: passed; 3 tests passed in 0.12s.
- Secret handling: did not open `.env`, `frontend/.env.local`, or `accounts.json`.

### Step 26 - add authenticated vault and explicit reveal APIs

- Added authenticated `/api/vault` list/save/reveal/history/status endpoints and an authenticated Meta connection token reveal endpoint.
- Added vault-backed AI provider/model/key resolution while retaining the read-only MySQL summary response mode.
- Added authenticated reveal, unauthenticated 401, Meta reveal, and vault-precedence AI settings tests.
- Command run: `.\venv\Scripts\python.exe -m compileall database backend`
- Result: passed; database and backend modules compiled successfully.
- Command run: `.\venv\Scripts\pytest.exe tests\test_vault.py tests\test_connections.py`
- Result: passed; 18 tests passed in 0.74s, including explicit reveal and unauthenticated 401 coverage.
- Secret handling: did not open `.env`, `frontend/.env.local`, or `accounts.json`.

### Step 27 - add the configuration tabs and reveal controls

- Added the Meta Connections & Events and Config Vault & AI Keys tabs, connection-token reveal/mask, vault save/reveal/copy/history controls, and responsive styling.
- The vault form confirms saves and clears the value input after a successful save; hidden values remain masked in the listing.
- Command run: `Set-Location frontend; cmd.exe /c "npm.cmd run lint && npm.cmd run build"`
- Result: passed; ESLint, TypeScript, and the production build succeeded, including `/ads-configuration`.
- Secret handling: did not open `.env`, `frontend/.env.local`, or `accounts.json`; `frontend/dashbord/` remains untouched.

### Step 28 - verify the complete vault integration

- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed; all requested Python packages compiled.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: passed; 68 tests passed in 25.70s.
- Command run: `Set-Location frontend; cmd.exe /c "npm.cmd run lint && npm.cmd run build"`
- Result: passed; ESLint and TypeScript succeeded and Next.js built all 9 static pages, including `/ads-configuration`.
- Command run: `git diff --check`
- Result: passed; only Git's LF-to-CRLF working-copy notices were emitted.
- Pylance syntax checks: no syntax errors in the 11 changed Python files.
- `frontend/dashbord/` was not changed. `.env`, `frontend/.env.local`, and `accounts.json` were not opened.

### Step 29 - extend Meta connection credentials and history

- Added `token_name`, `api_version`, Meta credential history, and a production/sandbox composite account index migration. Meta updates, verification changes, and Meta error status changes archive the encrypted previous state transactionally.
- Added authenticated reveal data support and idempotent imports for `META_ACCESS_TOKEN` and `META_SANDBOX_ADS_TOKEN`, using the requested account/app/page/version environment settings.
- Command run: `.\venv\Scripts\python.exe -m compileall database\schema.py database\database.py database\connections_repo.py tests\test_connections.py; if ($?) { .\venv\Scripts\pytest.exe -q tests\test_connections.py }`
- Result: compilation passed; initial targeted tests had 1 failure and 12 passes because the test cursor returned a stale mock row after update.
- Command run: `.\venv\Scripts\pytest.exe -q tests\test_connections.py`
- Result: passed; 13 tests passed in 13.05s after correcting the mock cursor to return the current row.
- `.env`, `frontend/.env.local`, and `accounts.json` were not opened; no frontend files were modified.

### Step 30 - wire Meta connection APIs and provider settings

- Added authenticated Meta history/import/reveal routes, included `app_secret` in explicit reveal only, and passed stored `api_version` and `app_id` from sync/verification/Sandbox into Meta providers. Graph requests now use the selected API version; the app ID is provided as request User-Agent metadata.
- Command run: `.\venv\Scripts\python.exe -m compileall backend\services\connections.py backend\routers\connections.py backend\schemas.py backend\services\sync_service.py backend\services\sandbox.py providers\meta\client.py providers\meta\ads.py providers\meta\sandbox.py tests\test_connections.py tests\test_vault.py; if ($?) { .\venv\Scripts\pytest.exe -q tests\test_connections.py tests\test_vault.py tests\test_step2_features.py tests\test_classified_snapshots.py tests\test_api.py }`
- Result: compilation passed; initial targeted tests had 5 expectation failures because error-status archival now forwards `last_error` and `change_reason`.
- Command run: `.\venv\Scripts\python.exe -m compileall backend\services\connections.py backend\routers\connections.py backend\schemas.py backend\services\sync_service.py backend\services\sandbox.py providers\meta\client.py providers\meta\ads.py providers\meta\sandbox.py tests\test_connections.py tests\test_vault.py tests\test_step2_features.py tests\test_api.py; if ($?) { .\venv\Scripts\pytest.exe -q tests\test_connections.py tests\test_vault.py tests\test_step2_features.py tests\test_classified_snapshots.py tests\test_api.py }`
- Result: compilation passed; 63 tests passed in 13.64s after updating assertions and adding API-version/app-ID forwarding coverage.
- `.env`, `frontend/.env.local`, and `accounts.json` were not opened; no frontend files were modified.

### Step 31 - add AI provider connections and MySQL-first agent resolution

- Added encrypted AI connection CRUD, transactional history on update/delete, single-default handling, idempotent environment import, masked metadata, authenticated reveal/history routes, and default-active database-first resolution in the AI agent.
- Command run: `.\venv\Scripts\python.exe -m compileall database\ai_connections_repo.py backend\services\ai_connections.py backend\routers\ai_connections.py backend\services\ai_agent.py backend\main.py backend\schemas.py tests\test_ai_connections.py; if ($?) { .\venv\Scripts\pytest.exe -q tests\test_ai_connections.py }`
- Result: compilation passed; 6 tests passed in 1.86s.
- Command run: `.\venv\Scripts\python.exe -m compileall database\ai_connections_repo.py database\connections_repo.py backend\services\ai_connections.py backend\routers\ai_connections.py backend\services\ai_agent.py backend\routers\connections.py backend\services\connections.py backend\main.py backend\schemas.py providers\meta\client.py tests\test_ai_connections.py tests\test_connections.py tests\test_vault.py tests\test_api.py tests\test_step2_features.py; if ($?) { .\venv\Scripts\pytest.exe -q tests\test_ai_connections.py tests\test_connections.py tests\test_vault.py tests\test_api.py tests\test_step2_features.py tests\test_classified_snapshots.py }`
- Result: compilation passed; first combined test run had 1 assertion failure because the safe metadata field `has_api_key` contains the substring `api_key`.
- Command run: `.\venv\Scripts\pytest.exe -q tests\test_ai_connections.py tests\test_connections.py tests\test_vault.py tests\test_api.py tests\test_step2_features.py tests\test_classified_snapshots.py`
- Result: passed; 71 tests passed in 20.98s after correcting the assertion to check for encrypted/plaintext credential leakage.
- `.env`, `frontend/.env.local`, and `accounts.json` were not opened; no frontend files were modified.

### Step 32 - preserve manual state during credential imports

- Made Meta environment imports preserve manually controlled enabled/rate-limit state and optional app secrets. AI default switches now transactionally archive any previous default before clearing it.
- Command run: `.\venv\Scripts\python.exe -m compileall database\ai_connections_repo.py database\connections_repo.py tests\test_ai_connections.py tests\test_connections.py; if ($?) { .\venv\Scripts\pytest.exe -q tests\test_ai_connections.py tests\test_connections.py }`
- Result: compilation passed; 23 targeted tests passed in 4.38s.
- Pylance syntax checks: no syntax errors in `database/ai_connections_repo.py`, `database/connections_repo.py`, `backend/routers/ai_connections.py`, or `providers/meta/client.py`.
- `.env`, `frontend/.env.local`, and `accounts.json` were not opened; no frontend files were modified.

### Step 33 - final required verification

- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend; if ($?) { .\venv\Scripts\pytest.exe }`
- Result: compileall passed; all 80 tests passed in 35.50s.
- Command run: `git diff --check`
- Result: passed; only Git's LF-to-CRLF working-copy notices were reported.
- `.env`, `frontend/.env.local`, and `accounts.json` were not opened; no frontend files were modified.

### Step 34 - import Meta tokens without configured account IDs

- Updated environment imports to skip only empty tokens, resolve a missing production account ID from the first enabled MySQL account, and allow sandbox imports without an account ID while checking the supported sandbox account-ID variables.
- Added a regression test that clears all account-ID environment variables and verifies sandbox token, app ID, and app secret import.
- Command run: `.\venv\Scripts\pytest.exe tests\test_connections.py -q`
- Result: 16 tests passed in 1.99s.
- `.env` and `accounts.json` were not opened.

### Step 35 - isolate sync API test credentials

- The first full-suite run reached MySQL from `test_sync_persists_provider_data` through its unmocked credential resolver. Added a test-local resolver mock so the API contract test remains independent of MySQL, as its module docstring specifies.
- Command run: `.\venv\Scripts\pytest.exe tests\test_api.py::test_sync_persists_provider_data -q`
- Result: 1 test passed in 0.76s.
- Initial full-suite command: `.\venv\Scripts\pytest.exe`
- Initial result: 80 passed, 1 failed because the sync API test attempted a real MySQL connection.

### Step 36 - final required verification

- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.

- Command run: `.\venv\Scripts\pytest.exe tests\test_deepseek.py -q`
- Result: 4 tests passed in 0.54s.

- Final rerun command: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: 94 tests passed in 7.10s.
- Command run: `git diff --check`
- Result: passed; Git reported only an LF-to-CRLF working-copy notice for `NOTES.md`.

### Noyau provider presets and auth-variable validation

- Added the authenticated `/api/providers/presets` catalog, including required variable metadata for Meta Production, Meta Sandbox, Meta Pages, WhatsApp Cloud API, and DeepSeek AI.
- Provider create/update now reject raw-looking `auth_var_key` values with a redacted-log-safe `CONFIG_ERR` 400 response that explains the field expects a variable key name.
- Commands run: `python -m pytest tests/test_providers_registry.py -q`; `.\venv\Scripts\python.exe -m pytest tests/test_providers_registry.py -q`.
- Results: system Python did not have pytest installed (`No module named pytest`); project-venv pytest passed (15 tests).
- Initial project-venv test result: 5 failures exposed the test fixture's default authenticated override and the global HTTP error handler's generic message. Updated the auth test to remove/restore the fixture override and returned an explicit 400 error response from the provider routes; rerun passed.
- Pylance file syntax checks for `database/providers_repo.py`, `backend/routers/providers_registry.py`, and `tests/test_providers_registry.py`: no syntax errors.
- Command run: `git --no-pager diff --check`.
- Result: passed.

### Noyau provider setup UI

- Extended the `/ads-configuration` feature with the provider preset selector, key-reference dropdown/custom-key choice, and preset schema checklist. The checklist shows configured masked values and guarded reveal/copy/rotate/edit/delete actions, or a required/optional badge with a prefilled add-variable form.
- Commands run: `Set-Location frontend; npm.cmd run lint`; `Set-Location frontend; npm.cmd run build`; `.\venv\Scripts\python.exe -m pytest tests/test_providers_registry.py -q`; `git --no-pager diff --check`.
- Results: frontend lint passed with no warnings; Next.js production build passed and generated `/ads-configuration`; provider registry tests passed (15 tests); diff check passed (only Git LF-to-CRLF notices for `NOTES.md` and generated `frontend/next-env.d.ts`).

### Final provider presets verification

- Aligned environment imports with the catalog's production auth key and API-version/model defaults; imported Meta and DeepSeek providers now use the same defaults as Quick Preset.
- Command run: `.\venv\Scripts\python.exe -m pytest tests/test_providers_registry.py -q`
- Result: 15 tests passed in 2.57s.
- Command run: `.\venv\Scripts\python.exe -m compileall -q database backend providers logger tests config.py main.py`
- Result: passed.
- Command run: `.\venv\Scripts\python.exe -m pytest -q`
- Result: 120 tests passed in 6.97s.
- Command run: `Set-Location frontend; npm.cmd run lint`
- Result: passed with no warnings.
- Command run: `Set-Location frontend; npm.cmd run build`
- Result: production build passed; `/ads-configuration` was generated. Restored the build-generated `frontend/next-env.d.ts` changes so the generated file is not part of this feature diff.
- Command run: `git --no-pager diff --check`
- Result: passed; Git emitted only LF-to-CRLF working-copy notices for `NOTES.md`.

### Meta sandbox diagnostics and campaign payload

- Added `is_adset_budget_sharing_enabled: "false"` to the campaign creation payload in `providers/meta/sandbox.py`.
- Updated `_post()` to include the requested endpoint, Meta `error_user_msg` or `message`, code, and `error_subcode` in API errors while redacting the token.
- Added regression coverage in `tests/test_step2_features.py` for the campaign flag and Meta 400 diagnostics.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed; exit code 0.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: 114 tests passed in 11.82s.
- Command run: `git diff --check`
- Result: passed; exit code 0.

### Phase 6 - Noyau Control Center

- Command run: `Set-Location frontend; npm.cmd run lint`
- Result: passed (exit code 0).
- Command run: `Set-Location frontend; npm.cmd run build`
- Result: passed; production build and TypeScript check completed, including `/ads-configuration`.
- Command run: `git diff --check`
- Result: passed (exit code 0).

### Noyau Unified Error/Risk Log and Credential Rotation

- Added the `noyau_events` schema and repository APIs for event recording/listing, provider-history listing, health/risk counts, and transactional encrypted credential rotation. Rotation archives prior encrypted state and metadata in `provider_history` without returning its encrypted value.
- Added authenticated provider rotation, events, global history, and summary routes, plus automatic Meta/DeepSeek error event recording in provider tests and the sync, sandbox, Pages, messaging, and AI Agent services.
- Added tests for rotation archival and masking, the new routes, and automatic Meta/DeepSeek error tracking.
- Command run: `.\venv\Scripts\pytest.exe tests\test_providers_registry.py -q`
- Result: initial run had 7 passed and 1 failed because the shared logger redacted the benign reason `Key rotation`; reason sanitization was narrowed and the tests were rerun.
- Command run: `.\venv\Scripts\pytest.exe tests\test_providers_registry.py -q`
- Result: 8 passed.
- Command run: `.\venv\Scripts\pytest.exe tests\test_providers_registry.py -q`
- Result: 9 passed.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed (exit code 0).
- Command run: `.\venv\Scripts\pytest.exe`
- Result: 113 passed in 5.89s.
- Command run: `git diff --check`
- Result: passed (exit code 0; Git emitted only an LF-to-CRLF working-copy warning for `NOTES.md`).

- Command run: `.\venv\Scripts\pytest.exe`
- Result: 81 tests passed in 12.40s.
- Command run: `git diff --check`
- Result: passed; Git reported only its LF-to-CRLF working-copy notice for `NOTES.md`.

### Phase 1 - clean connection core and strict MySQL runtime resolution

- Expanded the environment import registry for Meta Production, Meta Sandbox, Meta Pages, Meta WhatsApp, DeepSeek AI, and the existing AI provider; imports now skip provider variables already present in MySQL.
- Switched Meta sync and Sandbox runtime credentials to enabled provider registry values only. AI-agent external-provider availability now comes only from the provider registry. Removed environment token fallbacks from Meta ads and Sandbox providers and made token redaction use the request token.
- Command run: `.\venv\Scripts\pytest.exe tests\test_providers_registry.py tests\test_connections.py tests\test_ai_connections.py tests\test_step2_features.py tests\test_classified_snapshots.py tests\test_api.py -q`
- Result: 74 tests passed in 5.07s.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: 89 tests passed in 5.05s.
- Command run: `git diff --check`
- Result: passed; Git reported an LF-to-CRLF working-copy notice for `providers/meta/client.py`.
- `.env`, `frontend/.env.local`, and `accounts.json` were not opened. No frontend files were modified.

### Step 38 - unified external providers registry

- Added MySQL tables and repository support for `external_providers`, `provider_variables`, and `provider_history`, including encrypted variable storage, masking, reveal, CRUD archival, environment import, and runtime registry resolution.
- Added authenticated provider registry API routes and generic HTTP test connections, plus provider-first credential resolution in the Meta sync, Sandbox, and AI-agent services.
- Added focused provider registry tests for provider/variable masking and reveal, archival, generic test pass/fail logging, and environment import idempotency.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.
- Command run: `.\venv\Scripts\pytest.exe tests/test_providers_registry.py -q`
- Result: 4 tests passed in 1.53s.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: 86 tests passed in 5.64s.
- Command run: `git diff --check`
- Result: passed.
- `.env`, `frontend/.env.local`, and `accounts.json` were not opened. No frontend files were modified.
- `.env` and `accounts.json` were not opened.

### Step 37 - verify production account fallback

- Added focused coverage that confirms a missing production environment account ID resolves to the first enabled MySQL account.
- Command run: `.\venv\Scripts\pytest.exe tests\test_connections.py -q`
- Result: 17 tests passed in 0.95s.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: 82 tests passed in 9.45s.
- Command run: `git diff --check`
- Result: passed; Git reported only its LF-to-CRLF working-copy notice for `NOTES.md`.

### Phase 1 - final verification update

- The first full run after adding the final Sandbox error-path test found a missing `MetaAPIError` import in `backend/services/sandbox.py` (89 passed, 1 failed in 14.74s). Added the import and reran validation.
- Command run: `.\venv\Scripts\pytest.exe tests\test_step2_features.py tests\test_connections.py tests\test_providers_registry.py tests\test_ai_connections.py tests\test_classified_snapshots.py tests\test_api.py -q`
- Result: 75 tests passed in 3.56s.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: 90 tests passed in 7.46s.
- Command run: `git diff --check`
- Result: passed; Git reported LF-to-CRLF working-copy notices for `NOTES.md` and `providers/meta/client.py`.

### Phase 3 - official DeepSeek provider and MySQL chat storage

- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.

### Phase 1 - final registry status verification

- Runtime registry resolution now rejects both `enabled=false` and provider status `DISABLED`; inactive variables remain unavailable.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: 90 tests passed in 5.17s.
- Command run: `git diff --check`
- Result: passed; Git reported LF-to-CRLF working-copy notices for `NOTES.md` and `providers/meta/client.py`.

### Phase 4 - Multi-Page Meta fetch, storage, and guarded actions

- Added nullable Meta profile/post/comment/insight fields in MySQL tables, encrypted per-page tokens in the Pages repository, and ensured public page results omit encrypted credentials.
- Added the official Graph API adapter for Page discovery, Page/Instagram profile details, posts, comments, insights, post publishing, and comment replies. Credentials resolve only from enabled MySQL provider records.
- Added authenticated `/api/pages` routes, database synchronization, emergency-stop checks, and LIVE-only guards for publishing and replies.
- Added focused tests for multi-page NULL preservation, token encryption/masking, posts/comments/insights storage, provider-only credentials, safety guards, adapter discovery, and publish/reply endpoints.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.
- Command run: `.\venv\Scripts\pytest.exe tests\test_pages.py -q`
- Result: 6 tests passed in 0.46s.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: 100 tests passed in 6.69s.
- Command run: `git diff --check`
- Result: passed; Git reported only LF-to-CRLF working-copy notices for `NOTES.md` and `providers/meta/client.py`.

### Phase 5 - Messaging and Webhooks Foundation

- Fixed `backend/services/pages.py` credential handling for both map and list-shaped provider variables, and added a list-shape regression test.
- Added MySQL `messaging_channels` and `messaging_messages` schemas/repositories, official Meta WhatsApp/Page/Instagram messaging adapters, public webhook challenge and inbound parsing routes, and authenticated channel, message, and send routes.
- Public webhook routes do not require the signed-in auth dependency; authenticated messaging routes use `require_auth` and send/verify operations check the persisted emergency-stop state.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.
- Command run: `.\venv\Scripts\pytest.exe -q tests/test_pages.py tests/test_messaging.py`
- Result: 12 tests passed in 0.92s.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: 106 tests passed in 9.91s.
- Command run: `git diff --check`
- Result: passed; Git reported only an LF-to-CRLF working-copy notice for `NOTES.md`.

### Phase 5 - masked Meta provider variables

- Updated the Pages and messaging credential resolvers to prefer decrypted top-level Meta variable values, fall back only to a variable item's `value`, and include top-level Meta keys not listed in `variables`.
- Added regression tests using masked `variables` entries and top-level decrypted keys, plus fallback and masked-value exclusion coverage.
- Command run: `.\venv\Scripts\pytest.exe tests\test_messaging.py tests\test_pages.py -q`
- Result: 15 tests passed in 1.29s.
- Command run: `.\venv\Scripts\python.exe -m compileall database logger providers backend`
- Result: passed.
- Command run: `.\venv\Scripts\pytest.exe`
- Result: 109 tests passed in 7.01s.
- Command run: `git diff --check`
- Result: passed; Git reported only an LF-to-CRLF working-copy notice for `NOTES.md`.

### Phase 6 - isolated Messaging frontend

- Added the authenticated Messaging route, navigation entry, channel and stored-message views, webhook configuration guidance, explicit live-verification confirmation, and a two-step WhatsApp send flow. Initial page requests read stored data only; no Meta verify or send action runs on mount.
- Commands run: `& $env:ComSpec /c 'cd /d frontend && npm.cmd run lint && npm.cmd run build'`; `git diff --check`.
- Results: ESLint passed; production build and TypeScript checks passed, and `/messaging` was generated; `git diff --check` passed.

### Phase 7 - isolated Meta Pages frontend

- Added the Pages feature module with typed `/api/pages` clients, stored Facebook/Instagram page cards, and Posts, Comments, and Insights workspace tabs. Initial feature load only requests stored pages; selecting a page loads its stored data.
- Added Confirm & Sync, Confirm & Publish, and Confirm & Reply workflows; no sync, publish, or reply request is made automatically. A missing/unusable Pages token error surfaces a banner linking to Noyau / Connections.
- Added the authenticated `/pages` route and Pages navigation link. The root layout supplies the same AuthProvider and DashboardShell used by `/messaging`.
- Command run: `& $env:ComSpec /c 'cd /d frontend && npm.cmd run lint && npm.cmd run build'`
- Result: ESLint passed; production build and TypeScript checks passed; `/pages` was generated as a static route.
- Command run: `git diff --check`
- Result: passed.
- The production build rewrote `frontend/next-env.d.ts` to reference generated `.next/types` files; restored its pre-build `.next/dev/types` references so no generated unrelated change remains.

### Phase 8 - persistent DeepSeek AI chat

- Added authenticated frontend clients for loading, sending, editing, and deleting AI chat messages. The shared API helper sends requests with `credentials: "include"`.
- Added MySQL-backed conversation history with model, timestamps, and an `Edited` badge derived from the backend's `status: "EDITED"` field; added inline edit/save/cancel and explicit delete confirmation.
- Kept chat sending explicit. DeepSeek configuration failures and MySQL-summary fallback responses link to `/ads-configuration`.
- Command run: `& $env:ComSpec /c 'cd /d frontend && npm.cmd run lint && npm.cmd run build'`
- Result: ESLint and TypeScript checks passed; production build passed and generated `/ai-agent`.
- Command run: `git diff --check`
- Result: passed; Git reported LF-to-CRLF working-copy notices for `frontend/next-env.d.ts` during the pre-notes check and `NOTES.md` during the final check. The build-generated type references were restored to their pre-build `.next/dev/types` values.

### Phase 9 - isolated WhatsApp Web bridge

- Added the standalone `whatsapp_web_bridge/` Node service with per-session Baileys authentication, connection state and reconnect handling, inbound webhook forwarding, guarded session/send routes, and bridge-local ignore rules. The root `.gitignore` and existing application layers were not changed.
- Command run: `Set-Location whatsapp_web_bridge; npm.cmd install`
- Result: failed with `npm error code EALLOWGIT`; npm reported `Fetching packages of type "git" have been disabled` and refused `libsignal@git+https://github.com/whiskeysockets/libsignal-node.git`.
- Command run: `Set-Location whatsapp_web_bridge; node --check src/config.js; if (-not $?) { exit 1 }; node --check src/sessionManager.js; if (-not $?) { exit 1 }; node --check src/server.js; if (-not $?) { exit 1 }; Write-Output 'All three node --check commands passed.'`
- Result: `All three node --check commands passed.`; exit code 0.
- Command run: `git diff --check; if ($?) { Write-Output 'git diff --check passed.' }`
- Result: `git diff --check passed.`; exit code 0.
- Command run: `git check-ignore -v whatsapp_web_bridge\.env whatsapp_web_bridge\node_modules\test.txt whatsapp_web_bridge\sessions\test.txt`
- Result: all three paths were matched by `whatsapp_web_bridge/.gitignore`.
