"""Sanitized service error tracking and request correlation."""

import re
from contextvars import ContextVar

from database.error_logs_repo import insert_service_error
from logger import ErrorCode, log_error, redact


request_id_context: ContextVar[str | None] = ContextVar(
    "request_id",
    default=None,
)
_BEARER_SECRET = re.compile(r"(?i)\bBearer\s+\S+")
_EAAG_SECRET = re.compile(r"\bEAAG[A-Za-z0-9._~+/-]+=*")
_OPENAI_SECRET = re.compile(r"\bsk-[A-Za-z0-9_-]+")
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b((?:access[_ -]?token|api[_ -]?key|password|secret|authorization)"
    r"\s*[:=]\s*)[^\s,;]+"
)
_VALID_SEVERITIES = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


def sanitize_error_message(value: object) -> str:
    message = redact(value)
    message = _BEARER_SECRET.sub("Bearer [REDACTED]", message)
    message = _EAAG_SECRET.sub("[REDACTED]", message)
    message = _OPENAI_SECRET.sub("[REDACTED]", message)
    return _SECRET_ASSIGNMENT.sub(r"\1[REDACTED]", message)[:4000]


def record_service_error(
    service_name: str,
    operation: str,
    exc_or_msg: BaseException | str,
    severity: str = "ERROR",
    request_id: str | None = None,
) -> int | None:
    level = severity.strip().upper()
    if level not in _VALID_SEVERITIES:
        raise ValueError("Unsupported service error severity.")
    error_type = (
        type(exc_or_msg).__name__
        if isinstance(exc_or_msg, BaseException)
        else "ServiceError"
    )
    message = sanitize_error_message(exc_or_msg)
    try:
        return insert_service_error(
            request_id=request_id or request_id_context.get(),
            service_name=sanitize_error_message(service_name.strip())[:128],
            operation=sanitize_error_message(operation.strip())[:128],
            error_type=error_type[:128],
            error_message=message,
            severity=level,
        )
    except Exception:
        log_error(
            ErrorCode.DB_QUERY_ERR,
            "backend.error_tracker",
            "Service error could not be persisted.",
        )
        return None
