"""Encryption helpers for secrets persisted in MySQL."""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

import config


def _fernet() -> Fernet:
    config.reload_config()
    secret = config.APP_ENCRYPTION_KEY or config.MYSQL_PASSWORD
    if not secret:
        raise ValueError("APP_ENCRYPTION_KEY or MYSQL_PASSWORD must be configured.")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_secret(secret: str) -> str:
    if not secret:
        raise ValueError("A non-empty secret is required.")
    return _fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_secret(encrypted_secret: str) -> str:
    try:
        return _fernet().decrypt(encrypted_secret.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeDecodeError, ValueError):
        raise ValueError("The stored secret could not be decrypted.") from None
