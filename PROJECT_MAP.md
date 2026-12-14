# Meta Lab project map

This project has five jobs. Each folder handles one job so changes stay local and easier to follow.

## How the parts connect

```text
                         ┌──────────────────────────┐
                         │ External providers       │
                         │ meta/          ai/       │
                         └────────────▲─────────────┘
                                      │
┌───────────────────┐    HTTP    ┌────┴───────────┐    calls    ┌──────────────────┐
│ Frontend          │ ◀────────▶ │ Backend API    │ ◀────────▶ │ Services and     │
│ frontend/         │            │ api/           │            │ analysis/        │
└───────────────────┘            └────────────────┘            └───────┬──────────┘
                                                                      │
                                                              reads / writes
                                                                      │
                                                             ┌────────▼─────────┐
                                                             │ Database         │
                                                             │ data/ → MySQL    │
                                                             └──────────────────┘
```

The browser talks to `api/` only. The API calls coordination code in `services/`. Services combine pure calculations in `analysis/`, database work in `data/`, and external calls in `meta/` or `ai/`.

## The five parts

### 1. Database: `data/`

- `data/schema.py` is the registry of MySQL tables and their columns.
- `data/database.py` owns MySQL connections, schema setup, and generic validated reads and writes.
- `data/repo.py` gives services small, named operations such as saving campaigns and AI usage.

Only the data layer knows how to connect to MySQL. To add a table, add its create statement, columns, and key to `TABLES` in `data/schema.py`; add a small helper in `data/repo.py` only if services need a named operation.

### 2. External providers: `meta/` and `ai/`

- `meta/client.py` is the only Meta Graph HTTP client. It checks the configured safety mode before writes.
- `meta/ads.py` reads and normalizes Meta ad data. It does not save to MySQL.
- `meta/whatsapp.py` sends messages through Meta under the same safety checks.
- `meta/limits.py` applies a local request limit for Meta calls.
- `ai/client.py` selects a provider and returns text plus token and cost estimates.
- `ai/providers/base.py` defines the provider response shape.
- `ai/providers/anthropic.py`, `gemini.py`, and `openai_compatible.py` each make provider API calls.
- `ai/providers/registry.py` connects provider names to adapters, default models, and cost estimates.
- `ai/analyst.py` creates an AI request from aggregate report numbers. It leaves out campaign names, account IDs, Meta tokens, customer messages, and customer identifiers.

To add an AI provider, create one adapter in `ai/providers/` that returns `ProviderResponse`, then register its name, endpoint/key setting, default model, and token rates. Other services and pages keep using `ai/client.py`.

To add another external platform, create its HTTP client and data adapter under a provider folder, then call it from a service. Provider files must not import the frontend or API routers.

### 3. Backend logic and API gateway: `analysis/`, `services/`, and `api/`

- `analysis/alerts.py` and `analysis/reports.py` contain calculations that work on the data passed to them; they do not open a database connection or call a provider.
- `services/` coordinates the app:
  - `accounts.py` manages non-secret account configuration.
  - `meta_sync.py` fetches Meta data and asks `data/` to store it.
  - `reporting.py` loads stored data, then calls the pure analysis functions.
  - `ai_analysis.py` checks the spend cap and records usage around an anonymized AI request.
  - `settings.py` combines environment defaults with safe operational settings.
  - `health.py` reports safety and connection status.
  - `whatsapp.py` applies local reply rules and safety checks to webhook events.
- `api/main.py` creates the FastAPI app and configures CORS.
- `api/schemas.py` defines the JSON request and response shapes.
- `api/routers/` contains the HTTP routes. FastAPI publishes their contracts at `/docs`.
- `main.py` starts Uvicorn using `API_HOST` and `API_PORT`.

Add a new backend route in `api/routers/`, define its contract in `api/schemas.py`, and put any coordination in a focused `services/` file. Register the router in `api/main.py`.

### 4. Frontend: `frontend/`

- `frontend/src/app/` uses the Next.js App Router for Overview, Ads & Insights, COD & Waste Radar, AI Analyst, and Settings & Info.
- `frontend/src/components/dashboard-shell.tsx` provides shared navigation and the always-visible safety bar.
- `frontend/src/services/api.ts` is the single browser API client. It reads `NEXT_PUBLIC_API_URL` from `frontend/.env.local`.
- `frontend/src/app/globals.css` contains the light glass-style dashboard theme; Tailwind CSS is configured for future page components.

The pages call the API client only. Date, account, and status filters do not fetch data while they change. The user must press **Apply Filters**, **Run Radar**, or **Run Analysis**. Meta discovery and sync have their own explicit buttons.

Add a page by creating `frontend/src/app/<page-name>/page.tsx`, reusing components in `frontend/src/components/`, and adding its route to the navigation in `dashboard-shell.tsx`. Add browser requests only in `frontend/src/services/api.ts`.

### 5. Project guide and configuration files

- `PROJECT_MAP.md` (this file) explains the parts and where to make changes.
- `PROJECT_VARIABLES.md` describes environment and frontend settings in plain language.
- `NOTES.md` records implemented work, commands, and checks.
- `.env.example` contains safe placeholders, never working credentials.
- `requirements.txt` lists the Python runtime and API test-client packages.
- `frontend/package.json` and `frontend/package-lock.json` describe the web app and its locked Node dependencies.
- `tests/test_api_smoke.py` checks the FastAPI contracts and safety behavior without connecting to MySQL or live providers.
- `frontend/.env.local.example` shows the one browser API URL setting. The real `.env.local` file is ignored by Git.
- `config.py` reads environment values and supplies safe defaults; it does not connect to MySQL or write `.env`.
- `accounts.json` stores account choices and IDs, not API credentials.
- `bot/rules.py` and `bot/replies.json` contain local WhatsApp reply rules. Customer messages are not passed to AI or printed by the webhook route.

## Safety and data flow

- The configured default is `SAFETY_MODE=READ_ONLY`.
- The emergency-stop API action only activates the process stop. Restart the API or set the environment value appropriately to clear it.
- The browser sees whether credentials are configured, never their values.
- The AI route accepts only a date range and optional account filter. Its prompt is assembled by the backend from numeric aggregates and alert totals.
- WhatsApp webhooks must pass Meta signature verification. Incoming customer text is handled by local reply rules; any outbound message remains protected by the safety mode.
- No API route sends Meta tokens or customer personal data to an AI provider.

## Run the project

1. Keep the existing `.env` in place. For a new checkout only, copy `.env.example` to `.env` and fill in the values locally.
2. Install Python packages and start the API from the project root:

   ```powershell
   .\venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   python main.py
   ```

   The default API port is `8001`. Interactive API documentation is available at `/docs` on the configured API host and port.
3. Copy `frontend/.env.local.example` to `frontend/.env.local` only when the local file does not exist. Set `NEXT_PUBLIC_API_URL` to the API address for your environment.
4. Install and start the frontend:

   ```powershell
   cd frontend
   npm ci
   npm run dev
   ```

5. Point `CORS_ORIGINS` in `.env` at the frontend origin used by your browser.
6. If the MySQL schema needs to be initialized, run `python -m data.database` after configuring a reachable MySQL server.

## Where to add common things

| If you want to add… | Edit here |
| --- | --- |
| A dashboard page | `frontend/src/app/<page-name>/page.tsx`, then `frontend/src/components/dashboard-shell.tsx` |
| A browser API request | `frontend/src/services/api.ts` |
| An API endpoint | `api/routers/` and `api/schemas.py`, then register the router in `api/main.py` |
| A new AI model provider | Add an adapter in `ai/providers/`, then add its configuration and entry in `ai/providers/registry.py` |
| A new Meta data feed | Add provider code in `meta/`, then coordinate and store it in `services/` |
| A new calculation or alert | `analysis/`; pass its inputs from a service |
| A new MySQL table | `data/schema.py`, then add a small repository helper in `data/repo.py` if needed |
| A safety or host setting | `config.py`, `.env.example`, and `PROJECT_VARIABLES.md` |
| A local WhatsApp rule | `bot/replies.json` or the matching logic in `bot/rules.py` |
