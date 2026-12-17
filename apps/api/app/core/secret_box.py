"""Symmetric encryption for integration credentials — never log plaintext."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


def _fernet_from_secret(secret_key: str) -> Fernet:
    # Derive a stable 32-byte url-safe key from DEVOS_SECRET_KEY
    digest = hashlib.sha256(secret_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str, *, secret_key: str) -> str:
    token = _fernet_from_secret(secret_key).encrypt(plaintext.encode("utf-8"))
    return token.decode("ascii")


def decrypt_secret(ciphertext: str, *, secret_key: str) -> str:
    try:
        raw = _fernet_from_secret(secret_key).decrypt(ciphertext.encode("ascii"))
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt credential (invalid key or ciphertext)") from exc
    return raw.decode("utf-8")
