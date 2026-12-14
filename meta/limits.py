"""
meta/limits.py
Per-account rate limiter to protect Meta accounts from excessive API requests.
"""

import time
from collections import deque


_CALL_HISTORY: dict[str, deque[float]] = {}
WINDOW_SECONDS = 3600  # 1 hour


class RateLimitError(Exception):
    """Raised when an account reaches its hourly API call limit."""


def check_and_record(account_id: str, max_calls_per_hour: int = 30) -> None:
    """Ensure account_id stays below max_calls_per_hour; otherwise raise RateLimitError."""
    now = time.time()
    history = _CALL_HISTORY.setdefault(account_id, deque())

    while history and (now - history[0]) > WINDOW_SECONDS:
        history.popleft()

    if len(history) >= max_calls_per_hour:
        raise RateLimitError(
            f"BLOCKED [meta/limits.py]: Rate limit reached for {account_id} "
            f"({max_calls_per_hour} calls/hour). Wait before retrying."
        )

    history.append(now)


def get_remaining_calls(account_id: str, max_calls_per_hour: int = 30) -> int:
    """Return remaining allowed calls in the current 1-hour window."""
    now = time.time()
    history = _CALL_HISTORY.get(account_id, deque())
    recent = [ts for ts in history if (now - ts) <= WINDOW_SECONDS]
    return max(0, max_calls_per_hour - len(recent))