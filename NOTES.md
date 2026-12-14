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
