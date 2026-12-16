"""Backward-compatible facade for the providers repository."""

from functools import wraps
from typing import Any

from database.providers_store import legacy as _legacy


config = _legacy.config
fetch_all = _legacy.fetch_all
insert_row = _legacy.insert_row
run_query = _legacy.run_query
run_transaction = _legacy.run_transaction
encrypt_secret = _legacy.encrypt_secret
decrypt_secret = _legacy.decrypt_secret
redact = _legacy.redact

_public_names = [
    "record_noyau_event",
    "list_noyau_events",
    "list_all_provider_history",
    "get_noyau_summary",
    "list_providers",
    "get_provider",
    "get_provider_by_slug",
    "get_provider_presets",
    "create_provider",
    "update_provider",
    "delete_provider",
    "list_provider_variables",
    "get_provider_variable",
    "upsert_provider_variable",
    "update_provider_variable",
    "delete_provider_variable",
    "reveal_variable",
    "list_provider_history",
    "rotate_provider_variable",
    "update_provider_test_result",
    "get_provider_runtime_config",
    "import_env_providers",
]


def _sync_legacy_aliases() -> None:
    for name in (
        "config",
        "fetch_all",
        "insert_row",
        "run_query",
        "run_transaction",
        "encrypt_secret",
        "decrypt_secret",
        "redact",
    ):
        setattr(_legacy, name, globals()[name])
    for name in _public_names:
        setattr(_legacy, name, globals()[name])


def _make_public_wrapper(name: str) -> Any:
    implementation = getattr(_legacy, name)

    @wraps(implementation)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        _sync_legacy_aliases()
        return implementation(*args, **kwargs)

    return wrapped


for _name in _public_names:
    globals()[_name] = _make_public_wrapper(_name)

__all__ = _public_names
