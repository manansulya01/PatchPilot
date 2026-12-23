from __future__ import annotations

import base64
import hashlib
import os
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings


def _derive_key(raw: str) -> bytes:
    # Accept a Fernet key or derive one from arbitrary secret material.
    raw = raw.strip()
    try:
        # Validate Fernet key
        Fernet(raw.encode() if isinstance(raw, str) else raw)
        return raw.encode() if isinstance(raw, str) else raw
    except Exception:
        digest = hashlib.sha256(raw.encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest)


def _get_fernet() -> Fernet:
    settings = get_settings()
    key = settings.token_encryption_key
    if not key:
        if settings.app_env == "production":
            # Never let a development fallback key become a production secret.
            raise RuntimeError(
                "PATCHPILOT_TOKEN_ENCRYPTION_KEY is required in production; refusing to use the development fallback key."
            )
        # Dev fallback: stable per-db-path key file in data dir (not for production multi-node)
        p = Path("data/.patchpilot_key")
        if p.exists():
            key = p.read_text(encoding="utf-8").strip()
        else:
            p.parent.mkdir(parents=True, exist_ok=True)
            key = Fernet.generate_key().decode("utf-8")
            p.write_text(key, encoding="utf-8")
    return Fernet(_derive_key(key))


def encrypt_secret(value: str | None) -> str | None:
    if value is None:
        return None
    return _get_fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_secret(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return _get_fernet().decrypt(value.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        raise ValueError("Unable to decrypt stored secret. Check PATCHPILOT_TOKEN_ENCRYPTION_KEY.")
