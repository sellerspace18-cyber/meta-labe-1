"""Environment-backed configuration shared by the application layers."""

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"
ACCOUNTS_FILE = BASE_DIR / "accounts.json"
REPLIES_FILE = BASE_DIR / "bot" / "replies.json"
ENV_PATH = BASE_DIR / ".env"

VALID_SAFETY_MODES = {"READ_ONLY", "DRY_RUN", "LIVE"}
VALID_AI_PROVIDERS = {"claude", "gemini", "openai", "deepseek", "qwen"}
SECRET_ENV_KEYS = {
    "META_APP_SECRET",
    "META_WHATSAPP_TOKEN",
    "META_WHATSAPP_VERIFY_TOKEN",
    "META_ADS_TOKEN",
    "META_PAGE_TOKEN",
    "APP_ENCRYPTION_KEY",
    "MYSQL_PASSWORD",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "DEEPSEEK_API_KEY",
    "QWEN_API_KEY",
    "WA_BRIDGE_SECRET",
}
_emergency_stop_override = False


def _clean(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def get_dynamic_setting(key: str, default: Any = "") -> Any:
    """Return an environment setting; database-backed overrides belong in services."""
    return _clean(key, str(default))


def reload_config() -> None:
    """Reload environment values while leaving the existing .env file untouched."""
    global SAFETY_MODE, EMERGENCY_STOP, API_HOST, API_PORT, CORS_ORIGINS
    global META_API_VERSION, META_GRAPH_BASE_URL, META_APP_ID, META_APP_SECRET
    global META_WHATSAPP_TOKEN, META_WHATSAPP_VERIFY_TOKEN, META_WHATSAPP_PHONE_IDS
    global META_ADS_TOKEN, META_BUSINESS_ID, META_PAGE_TOKEN, META_PAGE_ID, META_IG_ACCOUNT_ID
    global AI_PROVIDER, AI_MODEL, AI_SYSTEM_INSTRUCTIONS, AI_MONTHLY_CAP_USD
    global AI_API_KEYS, ANTHROPIC_API_KEY, GEMINI_API_KEY, OPENAI_API_KEY, DEEPSEEK_API_KEY, QWEN_API_KEY
    global AI_ENDPOINTS, MYSQL_HOST, MYSQL_PORT, MYSQL_USER, MYSQL_PASSWORD, MYSQL_DATABASE
    global APP_ENCRYPTION_KEY, AUTH_SECRET_KEY, ADMIN_USERNAME, ADMIN_PASSWORD
    global WA_BRIDGE_URL, WA_BRIDGE_SECRET, WA_MAX_SENDS_PER_HOUR, WA_AUTO_ANALYZE
    global HIGH_CPA_THRESHOLD, HIGH_FREQUENCY_THRESHOLD, LOW_DATA_CLICKS, WASTED_SPEND_RATIO
    global DEFAULT_DATE_PRESET, ALERT_MAX_CPA, ALERT_MIN_SPEND, ALERT_MAX_FREQUENCY

    load_dotenv(dotenv_path=ENV_PATH, override=True)

    mode = _clean("SAFETY_MODE", "READ_ONLY").upper()
    SAFETY_MODE = mode if mode in VALID_SAFETY_MODES else "READ_ONLY"
    EMERGENCY_STOP = _clean("EMERGENCY_STOP", "false").lower() == "true"
    API_HOST = _clean("API_HOST", "0.0.0.0")
    API_PORT = _int_setting("API_PORT", 8001, minimum=1, maximum=65535)
    CORS_ORIGINS = tuple(
        origin.strip().rstrip("/")
        for origin in _clean("CORS_ORIGINS").split(",")
        if origin.strip()
    )

    META_API_VERSION = _clean("META_API_VERSION", "v21.0")
    META_GRAPH_BASE_URL = _clean("META_GRAPH_BASE_URL", "https://graph.facebook.com")
    META_APP_ID = _clean("META_APP_ID")
    META_APP_SECRET = _clean("META_APP_SECRET")
    META_WHATSAPP_TOKEN = _clean("META_WHATSAPP_TOKEN")
    META_WHATSAPP_VERIFY_TOKEN = _clean("META_WHATSAPP_VERIFY_TOKEN")
    META_WHATSAPP_PHONE_IDS = {
        "number_1": _clean("META_WHATSAPP_PHONE_ID_1"),
        "number_2": _clean("META_WHATSAPP_PHONE_ID_2"),
        "number_3": _clean("META_WHATSAPP_PHONE_ID_3"),
    }
    META_ADS_TOKEN = _clean("META_ADS_TOKEN")
    META_BUSINESS_ID = _clean("META_BUSINESS_ID")
    META_PAGE_TOKEN = _clean("META_PAGE_TOKEN")
    META_PAGE_ID = _clean("META_PAGE_ID")
    META_IG_ACCOUNT_ID = _clean("META_IG_ACCOUNT_ID")

    provider = _clean("AI_PROVIDER", "claude").lower()
    AI_PROVIDER = provider if provider in VALID_AI_PROVIDERS else "claude"
    AI_MODEL = _clean("AI_MODEL")
    AI_SYSTEM_INSTRUCTIONS = _clean("AI_SYSTEM_INSTRUCTIONS")
    AI_MONTHLY_CAP_USD = _float_setting("AI_MONTHLY_CAP_USD", 10.0, minimum=0.0)
    ANTHROPIC_API_KEY = _clean("ANTHROPIC_API_KEY")
    GEMINI_API_KEY = _clean("GEMINI_API_KEY")
    OPENAI_API_KEY = _clean("OPENAI_API_KEY")
    DEEPSEEK_API_KEY = _clean("DEEPSEEK_API_KEY")
    QWEN_API_KEY = _clean("QWEN_API_KEY")
    AI_API_KEYS = {
        "claude": ANTHROPIC_API_KEY,
        "gemini": GEMINI_API_KEY,
        "openai": OPENAI_API_KEY,
        "deepseek": DEEPSEEK_API_KEY,
        "qwen": QWEN_API_KEY,
    }
    AI_ENDPOINTS = {
        "claude": _clean("ANTHROPIC_API_URL", "https://api.anthropic.com/v1/messages"),
        "gemini": _clean("GEMINI_API_URL", "https://generativelanguage.googleapis.com/v1beta"),
        "openai": _clean("OPENAI_API_URL", "https://api.openai.com/v1/chat/completions"),
        "deepseek": _clean("DEEPSEEK_API_URL", "https://api.deepseek.com/chat/completions"),
        "qwen": _clean("QWEN_API_URL", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1/chat/completions"),
    }

    MYSQL_HOST = _clean("MYSQL_HOST", "localhost")
    MYSQL_PORT = _int_setting("MYSQL_PORT", 3306, minimum=1, maximum=65535)
    MYSQL_USER = _clean("MYSQL_USER", "root")
    MYSQL_PASSWORD = _clean("MYSQL_PASSWORD")
    MYSQL_DATABASE = _clean("MYSQL_DATABASE", "meta_lab")
    APP_ENCRYPTION_KEY = _clean("APP_ENCRYPTION_KEY")
    AUTH_SECRET_KEY = _clean("AUTH_SECRET_KEY")
    ADMIN_USERNAME = _clean("ADMIN_USERNAME")
    ADMIN_PASSWORD = _clean("ADMIN_PASSWORD")
    WA_BRIDGE_URL = _clean("WA_BRIDGE_URL", "http://127.0.0.1:8002").rstrip("/")
    WA_BRIDGE_SECRET = _clean("WA_BRIDGE_SECRET")
    WA_MAX_SENDS_PER_HOUR = _int_setting("WA_MAX_SENDS_PER_HOUR", 30, minimum=1)
    WA_AUTO_ANALYZE = _clean("WA_AUTO_ANALYZE", "false").lower() == "true"

    DEFAULT_DATE_PRESET = _clean("DEFAULT_DATE_PRESET", "last_7d")
    ALERT_MAX_CPA = _float_setting("ALERT_MAX_CPA", 25.0, minimum=0.0)
    ALERT_MIN_SPEND = _float_setting("ALERT_MIN_SPEND", 0.0, minimum=0.0)
    ALERT_MAX_FREQUENCY = _float_setting("ALERT_MAX_FREQUENCY", 3.0, minimum=0.0)
    HIGH_CPA_THRESHOLD = _float_setting("HIGH_CPA_THRESHOLD", ALERT_MAX_CPA, minimum=0.0)
    HIGH_FREQUENCY_THRESHOLD = _float_setting("HIGH_FREQUENCY_THRESHOLD", ALERT_MAX_FREQUENCY, minimum=0.0)
    LOW_DATA_CLICKS = _int_setting("LOW_DATA_CLICKS", 20, minimum=0)
    WASTED_SPEND_RATIO = _float_setting("WASTED_SPEND_RATIO", 0.5, minimum=0.0, maximum=1.0)


def _int_setting(name: str, default: int, minimum: int, maximum: int | None = None) -> int:
    try:
        value = int(_clean(name, str(default)))
    except ValueError:
        return default
    return value if value >= minimum and (maximum is None or value <= maximum) else default


def _float_setting(
    name: str,
    default: float,
    minimum: float,
    maximum: float | None = None,
) -> float:
    try:
        value = float(_clean(name, str(default)))
    except ValueError:
        return default
    return value if value >= minimum and (maximum is None or value <= maximum) else default


def get_effective_mode() -> str:
    """Return READ_ONLY whenever an emergency stop is active."""
    return "READ_ONLY" if is_emergency_stopped() else SAFETY_MODE


def is_emergency_stopped() -> bool:
    return EMERGENCY_STOP or _emergency_stop_override


def set_emergency_stop(stopped: bool) -> None:
    global _emergency_stop_override
    _emergency_stop_override = bool(stopped)


def can_write() -> bool:
    return not is_emergency_stopped() and SAFETY_MODE == "LIVE"


def is_dry_run() -> bool:
    return not is_emergency_stopped() and SAFETY_MODE == "DRY_RUN"


def get_ai_key(provider: str | None = None) -> str:
    return AI_API_KEYS.get((provider or AI_PROVIDER).strip().lower(), "")


reload_config()
