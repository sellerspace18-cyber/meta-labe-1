import logging
import re
from enum import Enum
from pathlib import Path


class ErrorCode(str, Enum):
    DB_CONN_ERR = "DB_CONN_ERR"
    DB_QUERY_ERR = "DB_QUERY_ERR"
    META_AUTH_200 = "META_AUTH_200"
    META_API_ERR = "META_API_ERR"
    CONFIG_ERR = "CONFIG_ERR"
    INTERNAL_ERR = "INTERNAL_ERR"


LOG_DIR = Path(__file__).resolve().parents[1] / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(?P<key>[A-Z0-9_]*(?:TOKEN|PASSWORD|SECRET|API[ _-]?KEY|ACCESS[ _-]?KEY|CREDENTIAL|AUTHORIZATION)[A-Z0-9_]*|key)"
    r"[\"']?(?P<separator>\s*[:=]\s*[\"']?|\s+(?:is\s+)?)(?P<value>[^\"'\s,;&}]+)"
)
_BEARER = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*")
_COMMON_TOKEN = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{12,}|EA[A-Za-z0-9]{20,}|AIza[A-Za-z0-9_-]{20,}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)\b"
)
_OPAQUE_VALUE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9_-]{32,}(?![A-Za-z0-9])")
_FORMAT = logging.Formatter(
    "[%(asctime)s] [%(error_code)s] [%(module_name)s] - %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S%z",
)


def redact(value: object) -> str:
    message = str(value)
    message = _BEARER.sub("Bearer [REDACTED]", message)
    message = _SECRET_ASSIGNMENT.sub(
        lambda match: f"{match.group('key')}{match.group('separator')}[REDACTED]",
        message,
    )
    message = _COMMON_TOKEN.sub("[REDACTED]", message)
    return _OPAQUE_VALUE.sub("[REDACTED]", message)


def _get_logger() -> logging.Logger:
    app_logger = logging.getLogger("meta_lab")
    if not app_logger.handlers:
        app_logger.setLevel(logging.INFO)
        app_logger.propagate = False

        app_handler = logging.FileHandler(LOG_DIR / "app.log", encoding="utf-8")
        app_handler.setFormatter(_FORMAT)
        app_logger.addHandler(app_handler)

        error_handler = logging.FileHandler(LOG_DIR / "errors.log", encoding="utf-8")
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(_FORMAT)
        app_logger.addHandler(error_handler)
    return app_logger


def log_error(error_code: ErrorCode, module: str, message: object) -> None:
    _get_logger().error(
        redact(message),
        extra={"error_code": error_code.value, "module_name": redact(module)},
    )


def log_info(module: str, message: object) -> None:
    _get_logger().info(
        redact(message),
        extra={"error_code": "INFO", "module_name": redact(module)},
    )
