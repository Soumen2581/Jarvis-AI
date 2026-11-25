"""Environment-backed credential store (Phase-safe default)."""

from __future__ import annotations

import os

from app.core.config import get_settings
from app.interfaces.credentials import CredentialStore


class EnvCredentialStore(CredentialStore):
    """Resolve secrets from process env / settings. Never logs secret values."""

    async def get(self, name: str) -> str | None:
        settings = get_settings()
        mapping = {
            "OPENAI_API_KEY": settings.openai_api_key,
            "ANTHROPIC_API_KEY": settings.anthropic_api_key,
            "DEVOS_SECRET_KEY": settings.secret_key,
        }
        if name in mapping:
            value = mapping[name]
            return value if value and str(value).strip() else None
        value = os.environ.get(name)
        return value if value and value.strip() else None

    async def exists(self, name: str) -> bool:
        return (await self.get(name)) is not None


def get_credential_store() -> CredentialStore:
    return EnvCredentialStore()
