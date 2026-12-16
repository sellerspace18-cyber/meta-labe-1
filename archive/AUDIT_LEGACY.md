# Meta Lab Project Audit

Audit scope: `config.py`, `.env.example`, all Python files, and `frontend/dashbord/`. The real secret files `.env` and `accounts.json` were not opened or read. No secret values are reproduced below.

## 1. Broken imports

- No Python syntax failures were found by compiling all project Python files with `python -m py_compile`.
- Static project-import coverage found no unresolved local module names in the declared Python package layout. The root entry point `main.py` uses `api.main:app`, and `api/main.py` imports `api.routers`; those modules exist.
- The root dependency file has a likely broken/mistyped package entry: `requirements.txt` lists `httpx2>=2.18` instead of the normal `httpx` package. `httpx` is the dependency used by `fastapi.testclient.TestClient`; this can make `tests/test_api_smoke.py` fail in a clean environment even though the test imports exist.
- `frontend/dashbord/src/lib/nav-apps.ts` contains a definite broken runtime fetch: `fetch('NAV_APPS_API_URL', ...)` passes the literal string `NAV_APPS_API_URL` instead of the declared `NAV_APPS_API_URL` constant. The `Sidebar` calls `getNavApps()`, so this template path attempts a relative URL with a literal filename rather than `/api/nav-apps`.
- `frontend/dashbord/src/app/api/nav-apps/route.ts` imports and uses Next server APIs correctly, but the route depends on an external CDN URL. It is not a broken import; it is a broken layer-boundary/design concern.
- No duplicate-copy import was found in `frontend/src`, the actual application frontend.

## 2. Duplicate files

- No exact duplicate source files were found by SHA-256 comparison across `frontend/src` and `frontend/dashbord/src`.
- There are two complete frontend implementations:
  - `frontend/src/` is the Meta Lab application.
  - `frontend/dashbord/` is a large shadcn admin-template copy with its own package manager files, source tree, public assets, and Next configuration.
- Both frontends also have separate lock/metadata structures: `frontend/package-lock.json` for the actual frontend and `frontend/dashbord/pnpm-lock.yaml`/`pnpm-workspace.yaml` for the template copy. This is a duplicated project/package environment, not duplicate source content.
- Repeated filenames such as `package.json`, `globals.css`, `tsconfig.json`, `layout.tsx`, `page.tsx`, `health.py`, `settings.py`, `client.py`, and `whatsapp.py` occur under different projects or modules. They are not confirmed byte-for-byte duplicates; several have legitimately different responsibilities.

## 3. Dead code

### Backend/Python

- `config.py`: `get_dynamic_setting()`, `can_write()`, and `is_dry_run()` have no other project references.
- `analysis/reports.py`: `build_daily_report()` has no referenced caller.
- `data/repo.py`: `get_logs()`, `get_ai_usage_logs()`, and `get_ai_usage_summary()` have no direct callers found.
- `meta/ads.py`: `discover_pages()` has no project caller.
- `meta/client.py`: pagination and content redaction helpers are used through the Meta integration.
- `data/database.py` has a direct `print("MySQL schema is ready.")` under `__main__`; this is not a secret exposure, but it is an old standalone entry mechanism and creates an unnecessary extra entry point.

### Frontend/template

- `frontend/dashbord/` is largely not used by the actual Meta Lab frontend; the actual app is `frontend/src/`.
- The template contains extensive fake databases and sample pages/apps, including mail, calendar, users, profile, forms, data tables, auth, and miscellaneous pages. These are template features that exceed the Meta Lab requirement and should be treated as dead/unwanted in the final app.
- `frontend/dashbord/src/lib/nav-apps.ts` and `frontend/dashbord/src/app/api/nav-apps/route.ts` form a self-contained unused template nav feature. `getNavApps()` is referenced only by the template sidebar and is broken by its literal fetch URL.
- `frontend/dashbord/src/views/pages/user-settings/general/email-password.tsx` and auth/password components are template-only UI. They do not implement backend account/password operations.
- Build/dependency output such as `frontend/.next/`, `frontend/node_modules/`, `frontend/dashbord/node_modules/` if present, `venv/`, and Python `__pycache__` directories are generated artifacts and should not be source tree content.

## 4. Files violating the layer rules

### Directory structure

- `ai/`, `meta/`, `services/`, `api/`, `data/`, `analysis/`, and `bot/` are top-level modules instead of the prescribed `providers/`, `backend/`, `database/`, and `logger/` layers.
- `data/database.py` and `data/repo.py` mix MySQL persistence with project configuration and, in `data/repo.py`, database-backed settings/logging. The database layer is too broad and is not named `database/`.
- `ai/` contains provider adapters and provider HTTP calls. It should be under `providers/ai/`.
- `meta/` contains external Meta HTTP/provider code. It should be under `providers/meta/`.
- `api/` contains FastAPI routing and schemas. It should be under `backend/`.
- `services/` contains orchestration and provider/database bridging. It should be under `backend/services/`, with `sync_service.py` owning the Meta-to-database sync flow.
- `analysis/` and `bot/` are outside the prescribed layers.
- `config.py` is shared by all layers, which is permitted by the project rules only as central environment-backed configuration.
- There is no `logger/` package or `logs/app.log`/`logs/errors.log` implementation. `data/repo.py` implements database-backed log storage instead.

### Cross-layer violations

- `data/database.py` imports `config.py`, which is configuration shared below it rather than a higher-layer dependency.
- `data/repo.py` imports `data/database.py` and also performs settings/logging concerns, but no Meta/UI/HTTP server import occurs directly.
- `api/routers/ads.py` imports `meta.client`, `meta.limits`, and `services.*`; under the prescribed backend rule the router should only bridge HTTP concerns and call backend services.
- `api/routers/ai.py` imports `ai.client` directly in addition to `services.ai_analysis`; AI provider code should sit below backend, not be reached directly by routes.
- `api/routers/settings.py` imports `services.accounts` and `services.health`.
- `services/meta_sync.py` currently imports `meta.ads`, `data.database`, `data.repo`, and `services.accounts` in one module. This is close to the required sync-service concept but is in the wrong `services/` location and imports provider/database layers directly where the backend service bridge is appropriate.
- `frontend/dashbord/src/app/api/nav-apps/route.ts` makes a direct external CDN request from frontend code. The instruction says frontend must talk only to the backend through `frontend/src/services/api.ts`.
- `frontend/dashbord/src/lib/nav-apps.ts` uses a literal placeholder and does not use `NEXT_PUBLIC_API_URL` or `frontend/src/services/api.ts`.
- `frontend/dashbord/` contains multiple non-Meta template routes and fake data, not the one Meta Lab backend-driven frontend.
- `frontend/src/services/api.ts` is the correct browser API boundary for the actual frontend and uses `NEXT_PUBLIC_API_URL`.

### Error-handling violations

- Most FastAPI routes return generic `503`/`502`/`429` responses and are not consistently using the required codes `DB_CONN_ERR`, `DB_QUERY_ERR`, `META_AUTH_200`, `META_API_ERR`, `CONFIG_ERR`, or `INTERNAL_ERR`.
- Meta, MySQL, and provider exceptions are not consistently translated to the specified HTTP statuses and structured `{ "error_code": "...", "message": "..." }` shape.
- `services/health.py` catches `Exception` without logging or returning the required structured error format.

### Exact dashboard/template glass look

- Primary light theme variables in `frontend/dashbord/src/app/globals.css`:
  - `--background`: `oklch(1 0 0)`
  - `--foreground`: `oklch(0.145 0 0)`
  - `--card`: `oklch(1 0 0)`
  - `--card-foreground`: `oklch(0.145 0 0)`
  - `--muted`: `oklch(0.97 0 0)`
  - `--muted-foreground`: `oklch(0.556 0 0)`
  - `--accent`: `oklch(0.97 0 0)`
  - `--accent-foreground`: `oklch(0.205 0 0)`
  - `--border`: `oklch(0.922 0 0)`
  - `--input`: `oklch(0.922 0 0)`
  - `--ring`: `oklch(0.708 0 0)`
- Primary dark theme variables:
  - `--background`: `oklch(0.145 0 0)`
  - `--foreground`: `oklch(0.985 0 0)`
  - `--card`: `oklch(0.205 0 0)`
  - `--card-foreground`: `oklch(0.985 0 0)`
  - `--muted`: `oklch(0.269 0 0)`
  - `--muted-foreground`: `oklch(0.708 0 0)`
  - `--accent`: `oklch(0.269 0 0)`
  - `--accent-foreground`: `oklch(0.985 0 0)`
  - `--border`: `oklch(1 0 0 / 10%)`
  - `--input`: `oklch(1 0 0 / 15%)`
  - `--ring`: `oklch(0.556 0 0)`
- Chart colors are `--chart-1` through `--chart-5`. Light values: `oklch(0.646 0.222 41.116)`, `oklch(0.6 0.118 184.704)`, `oklch(0.398 0.07 227.392)`, `oklch(0.828 0.189 84.429)`, and `oklch(0.769 0.188 70.08)`. Dark values: `oklch(0.488 0.243 264.376)`, `oklch(0.696 0.17 162.48)`, `oklch(0.769 0.188 70.08)`, `oklch(0.627 0.265 303.9)`, and `oklch(0.645 0.246 16.439)`.
- Blur utilities found in the template:
  - `backdrop-blur-xs` for modal overlays and pinned-table cells.
  - `backdrop-blur-md` for the calendar week header, month event items, and event overlays.
- Overlay surfaces use `bg-black/10`; pinned columns use `bg-muted/90` or `bg-background/90`; the calendar header uses `bg-background/80`; calendar content also uses `bg-muted/50`.
- Border styles use the base `border`, `border-b`, `border-t`, `border-l`, `border-dashed`, `border-separate`, and `border-spacing-0`. It also uses `border-border/60`, `border-border/70`, `ring-foreground/10`, `ring-1`, `ring-2`, `ring-4`, `ring-background`, and `ring-card`.
- Modal/card blur is conditional on `supports-backdrop-filter`; dialog and sheet overlays use `bg-black/10` plus `backdrop-blur-xs`.
- The shared card component uses `rounded-xl`, a default card spacing value of `--spacing(6)`, a small-card spacing value of `--spacing(4)`, `shadow-xs`, `ring-1`, `ring-foreground/10`, and `overflow-hidden`. Header/footer/card image corners use `rounded-t-xl` or `rounded-b-xl`.
- Dashboard cards frequently add `ring-foreground/10 ring-1 shadow-none`, `bg-muted/40`, `bg-muted/50`, `bg-muted/60`, or `bg-primary/10` over the shared card surface.
- The root radius is `0.625rem`; derived radii are `sm` at `calc(var(--radius) * 0.6)`, `md` at `calc(var(--radius) * 0.8)`, `lg` at `var(--radius)`, `xl` at `calc(var(--radius) * 1.4)`, `2xl` at `calc(var(--radius) * 1.8)`, `3xl` at `calc(var(--radius) * 2.2)`, and `4xl` at `calc(var(--radius) * 2.6)`.

## 5. Hardcoded Windows paths

- No hardcoded `C:\`, `D:\`, UNC `\\server\share`, `/Users/`, or `/home/` paths were found in the inspected Python and frontend source/config files.
- `config.py` correctly derives base/data/log/account/reply/.env paths from `Path(__file__).resolve()`.
- The session does include a Windows environment, but no project source path was found tied to that machine.

## 6. Places where a secret could be exposed

### Config and environment

- `config.py` loads values from `.env` and keeps secret values in module globals: Meta app/verify/page/ad tokens, WhatsApp token, MySQL password, and AI provider keys.
- `.env.example` contains only placeholders/key names and is safe to use. The real `.env` was not opened.
- `accounts.json` is not opened or inspected. It should remain account IDs/choices only, never credentials.

### Code and provider calls

- `data/database.py` builds MySQL connection options with `MYSQL_PASSWORD`. It is not returned to API/UI, but a connection-options debug log or exception could expose configuration if broad logging is added.
- `meta/client.py` puts access tokens in `Authorization: Bearer ...` headers, and Meta API exceptions are sanitized with `_safe_message()` against known secret values.
- `meta/ads.py` redacts known secrets and credential-bearing URL fields before surfacing content. This is a good control, but thumbnail/targeting and arbitrary returned fields should continue to be checked for identifiers and credential leakage.
- `ai/providers/anthropic.py` sends the Anthropic key in `x-api-key`.
- `ai/providers/openai_compatible.py` sends provider keys in `Authorization: Bearer ...`.
- `ai/providers/gemini.py` sends the Gemini key as a query parameter named `key`. Provider keys could leak into proxies, tracing systems, or verbose HTTP logs if request logging is enabled.
- `api/routers/webhooks.py` compares the WhatsApp verify token and Meta app secret locally. It does not return them.
- `ai/client.py` contains regex-based detection for bearer tokens, common API-key prefixes, and emails before sending prompts to an AI provider.
- `ai/analyst.py` is expected to send anonymized aggregate metrics only. Account names, IDs, Meta tokens, customer text, and identifiers must remain excluded.

### API responses and UI

- `services/health.py` exposes only boolean secret-availability fields; raw secret values are not returned.
- `api/routers/settings.py` exposes account IDs/names and `secret_status` booleans, not raw values.
- `frontend/src/app/settings/page.tsx` renders only configured/not-configured status.
- `frontend/src/services/api.ts` sends no credentials and reads only the public `NEXT_PUBLIC_API_URL` environment setting.
- `api/routers/ads.py` and `api/routers/settings.py` have generic error responses, but exception details are generally not returned raw.
- `meta/client.py` and `meta/ads.py` have explicit redaction helpers. Keep all future exceptions and log messages routed through these protections.

### Logs and database records

- No project `logger/` package or `logs/app.log`/`logs/errors.log` files were found.
- `data/repo.py` stores logs and AI usage in MySQL. `add_log()` accepts a caller-provided message, so future callers must redact secrets before invoking it.
- `meta/client.py` replaces known configured secrets with `[REDACTED]` before raising Meta client errors.
- `services/meta_sync.py` currently logs only counts and account discovery/sync status, not token values.
- `data/database.py` prints only a schema-ready message under direct execution.
- The `frontend/dashbord` template is not known to contain real credentials, but it contains password/auth demo forms and password labels. It has no visible API credential field in the inspected source. These are fake/template UI elements.
- Test-only values in `tests/test_api_smoke.py` are placeholders such as `test-app-secret` and `test-verify-token`, not real secrets.

### Residual risks

- CORS currently allows configured origins only.
- The emergency-stop flag is in-memory plus environment `EMERGENCY_STOP`; a persisted flag is not present in the inspected code. This should be addressed before production.
- The dashboard template can add external scripts such as GitHub buttons and contact an external CDN. This creates supply-chain/privacy exposure outside the Meta Lab backend boundary.
- `NEXT_PUBLIC_*` values are browser-visible by design; no secret belongs in `NEXT_PUBLIC_API_URL` or frontend environment variables.

## Proposed final file tree

```text
meta-lab/
  .env.example
  .github/
    copilot-instructions.md
  config.py
  main.py
  requirements.txt
  README.md
  PROJECT_MAP.md
  PROJECT_VARIABLES.md
  logger/
    __init__.py
  database/
    __init__.py
    database.py
    repo.py
    schema.py
  providers/
    meta/
      __init__.py
      ads.py
      client.py
      limits.py
      whatsapp.py
    ai/
      __init__.py
      analyst.py
      client.py
      providers/
        base.py
        registry.py
        anthropic.py
        gemini.py
        openai_compatible.py
  backend/
    __init__.py
    main.py
    schemas.py
    routers/
      __init__.py
      ads.py
      ai.py
      analysis.py
      health.py
      settings.py
      webhooks.py
    services/
      __init__.py
      accounts.py
      ai_analysis.py
      health.py
      meta_sync.py
      reporting.py
      settings.py
      whatsapp.py
      sync_service.py
  logs/
    app.log
    errors.log
  frontend/
    .env.local.example
    next.config.ts
    package.json
    postcss.config.mjs
    tsconfig.json
    src/
      app/
        layout.tsx
        globals.css
        page.tsx
        ads/page.tsx
        ai-analyst/page.tsx
        cod-waste/page.tsx
        settings/page.tsx
      components/
        dashboard-shell.tsx
        ui.tsx
      services/
        api.ts
  tests/
    test_api_smoke.py
```

## Files to delete or move

- Delete `frontend/dashbord/` entirely if the shadcn template is not a required source deliverable. It contains the duplicate frontend, template-only pages, fake databases, external nav API, and password/demo UI.
- Move `data/database.py`, `data/repo.py`, and `data/schema.py` to `database/`.
- Move `meta/` to `providers/meta/`.
- Move `ai/` to `providers/ai/`.
- Move `api/main.py`, `api/schemas.py`, and `api/routers/` to `backend/`.
- Move `services/` to `backend/services/`.
- Move `analysis/` into `backend/services/` or an approved backend analysis module.
- Move `bot/rules.py` and `bot/replies.json` into `backend/services/` or remove if not part of the requested final product.
- Move sync orchestration from `services/meta_sync.py` to `backend/services/sync_service.py`.
- Move or rename `main.py` as the backend/uvicorn entry point under `backend/main.py` or keep only a thin root launcher.
- Delete `frontend/dashbord/src/lib/nav-apps.ts`.
- Delete `frontend/dashbord/src/app/api/nav-apps/route.ts`.
- Replace `httpx2>=2.18` in `requirements.txt` with the actual required package if HTTPX/TestClient is needed.
- Delete generated `frontend/.next/`, `frontend/dashbord/.next/`, `frontend/node_modules/`, `frontend/dashbord/node_modules/`, `venv/`, and Python `__pycache__` directories from source control/retained deliverables.
- Delete or move template-only documentation/build HTML from `frontend/dashbord/`, including `documentation.html`, `hire-us.html`, `CHANGELOG.md`, and template README assets, if the template is removed.
- Preserve `.env`, `.env.example`, `accounts.json`, and `frontend/.env.local`; only `accounts.json`/`.env` should remain private and excluded from source control.

