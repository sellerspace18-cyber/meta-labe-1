# Project variables

Keep real credentials in the local `.env` file. Do not paste them into code, examples, logs, API responses, or support notes. `.env.example` uses placeholders only.

## API and browser settings

| Variable | What it controls |
| --- | --- |
| `API_HOST` | Network interface Uvicorn listens on. Change it for the host or container where the backend runs. |
| `API_PORT` | Backend listening port. The safe project default is `8001`. |
| `CORS_ORIGINS` | Comma-separated browser origins allowed to call the API. Add the deployed frontend origin here. |
| `NEXT_PUBLIC_API_URL` | Frontend API base address, read only by `frontend/src/services/api.ts`. It is public browser configuration, not a secret. |

## Safety settings

| Variable | What it controls |
| --- | --- |
| `SAFETY_MODE` | `READ_ONLY` blocks Meta writes and is the default. `DRY_RUN` simulates a write. `LIVE` permits a write after the provider's guard checks. |
| `EMERGENCY_STOP` | Set to `true` to keep the API in read-only mode across restarts. The dashboard button activates an in-process stop. |

## Meta settings

| Variable | What it controls |
| --- | --- |
| `META_API_VERSION` | Graph API version used for Meta requests. |
| `META_GRAPH_BASE_URL` | Meta Graph API base address. |
| `META_APP_ID` | Meta application identifier. |
| `META_APP_SECRET` | Secret used to verify Meta webhook signatures. Keep private. |
| `META_ADS_TOKEN` | Credential used for read-only ads access. Keep private. |
| `META_BUSINESS_ID` | Meta Business identifier used by future business-level operations. |
| `META_WHATSAPP_TOKEN` | WhatsApp Cloud API credential. Keep private. |
| `META_WHATSAPP_VERIFY_TOKEN` | Private value used during Meta webhook setup. Keep private. |
| `META_WHATSAPP_PHONE_ID_1`, `META_WHATSAPP_PHONE_ID_2`, `META_WHATSAPP_PHONE_ID_3` | Phone-number IDs for the configured WhatsApp senders. These are IDs, not tokens. |
| `META_PAGE_TOKEN` | Optional page access credential. Keep private. |
| `META_PAGE_ID` | Facebook Page identifier. |
| `META_IG_ACCOUNT_ID` | Instagram account identifier. |

## AI settings

| Variable | What it controls |
| --- | --- |
| `AI_PROVIDER` | Provider selected by default: `claude`, `gemini`, `openai`, `deepseek`, or `qwen`. |
| `AI_MODEL` | Optional model override. Leave empty to use the provider's default model. |
| `AI_MONTHLY_CAP_USD` | Monthly spend ceiling checked by the backend before analysis. The calculated amount is an estimate based on the configured token rates. |
| `AI_SYSTEM_INSTRUCTIONS` | Retained for configuration compatibility. Custom text is not sent to providers; the app uses a fixed privacy-focused system instruction. |
| `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `DEEPSEEK_API_KEY`, `QWEN_API_KEY` | Provider credentials. Add only the key for a provider you use. Keep all values private. |
| `ANTHROPIC_API_URL`, `GEMINI_API_URL`, `OPENAI_API_URL`, `DEEPSEEK_API_URL`, `QWEN_API_URL` | Provider API endpoints. Defaults are in `config.py`; override only when using a compatible gateway. |

The default models and spend estimate rates are listed in `ai/providers/registry.py`. The rates are per million tokens in USD. Anthropic, Gemini, and OpenAI use current standard list pricing; DeepSeek uses peak non-cached input pricing; Qwen's CNY regional prices are converted to USD and rounded up. Update the rates when provider pricing, region, or the selected model changes. They support a conservative cap check and do not replace provider billing records.

## MySQL settings

| Variable | What it controls |
| --- | --- |
| `MYSQL_HOST` | MySQL server host or service name. |
| `MYSQL_PORT` | MySQL server port, normally `3306`. |
| `MYSQL_USER` | MySQL user name. |
| `MYSQL_PASSWORD` | MySQL password. Keep private. |
| `MYSQL_DATABASE` | Database name managed by `data/schema.py`. |
| `APP_ENCRYPTION_KEY` | Optional key material for Fernet encryption of stored Meta credentials; derived deterministically, with `MYSQL_PASSWORD` as the fallback source. Keep private. |

## Reporting settings

| Variable | What it controls |
| --- | --- |
| `DEFAULT_DATE_PRESET` | Starting date range used by backend settings. Current valid choices are `today`, `yesterday`, `last_7d`, and `last_30d`. |
| `ALERT_MAX_CPA` | Cost-per-result threshold that raises a high-CPA alert. |
| `ALERT_MIN_SPEND` | Minimum spend before an item is checked for alerts. |
| `ALERT_MAX_FREQUENCY` | Frequency threshold that raises a high-frequency alert. |
| `LOW_DATA_CLICKS` | Click count below which an item with spend is marked as low data. |
| `HIGH_CPA_THRESHOLD`, `HIGH_FREQUENCY_THRESHOLD`, `WASTED_SPEND_RATIO` | Compatibility settings retained for existing project configuration; the active alert service uses the `ALERT_*` values and `LOW_DATA_CLICKS`. |

## Values calculated by `config.py`

`config.py` reads the settings above with `python-dotenv` and provides these application values:

| Python setting | Meaning |
| --- | --- |
| `BASE_DIR` | Project root, discovered from the location of `config.py`. It is not a machine-specific path. |
| `DATA_DIR`, `LOGS_DIR` | Project-local folders for database-related files and logs. |
| `ACCOUNTS_FILE`, `REPLIES_FILE`, `ENV_PATH` | Project-relative paths to non-secret account choices, local reply rules, and `.env`. |
| `CORS_ORIGINS` | Parsed tuple of allowed frontend origins. |
| `AI_API_KEYS` | In-memory mapping from provider name to its configured credential. Never return or print this mapping. |
| `AI_ENDPOINTS` | In-memory mapping from provider name to its configured API endpoint. |
| `META_WHATSAPP_PHONE_IDS` | In-memory mapping from WhatsApp number key to its phone ID. |
| `VALID_SAFETY_MODES`, `VALID_AI_PROVIDERS`, `SECRET_ENV_KEYS` | Allowlisted mode names, provider names, and names of secret settings. The secret list contains names only. |
| `get_effective_mode()` | Returns `READ_ONLY` while the emergency stop is active; otherwise returns the configured safety mode. |

`reload_config()` reloads values from `.env` without writing to that file. The app never replaces an existing `.env` value automatically.
