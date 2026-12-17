"""Token hashing helpers — never log or return raw secrets."""

from __future__ import annotations

import hashlib
import hmac
import secrets


def hash_api_token(raw_token: str, *, secret_key: str) -> str:
    return hmac.new(
        secret_key.encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_api_token() -> str:
    return f"devos_{secrets.token_urlsafe(32)}"


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))
