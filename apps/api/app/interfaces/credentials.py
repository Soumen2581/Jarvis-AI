"""Secure credential access boundary."""

from __future__ import annotations

from abc import ABC, abstractmethod
from uuid import UUID


class CredentialStore(ABC):
    """Resolve secrets without embedding them in code or logs."""

    @abstractmethod
    async def get(self, name: str) -> str | None:
        raise NotImplementedError

    @abstractmethod
    async def exists(self, name: str) -> bool:
        raise NotImplementedError


class IntegrationCredentialStore(ABC):
    """Encrypted per-integration credentials — separate from ordinary memory."""

    @abstractmethod
    async def put(
        self,
        *,
        integration_id: str,
        secret: str,
        key_name: str = "default",
        user_id: UUID | None = None,
        project_id: UUID | None = None,
        scopes: str = "",
    ) -> dict:
        """Store encrypted secret. Return metadata only (never plaintext)."""
        raise NotImplementedError

    @abstractmethod
    async def get_secret(
        self,
        *,
        integration_id: str,
        key_name: str = "default",
        user_id: UUID | None = None,
        project_id: UUID | None = None,
    ) -> str | None:
        raise NotImplementedError

    @abstractmethod
    async def describe(
        self,
        *,
        integration_id: str | None = None,
        user_id: UUID | None = None,
        project_id: UUID | None = None,
    ) -> list[dict]:
        """Metadata only — never includes ciphertext or plaintext."""
        raise NotImplementedError

    @abstractmethod
    async def revoke(
        self,
        *,
        credential_id: UUID,
        user_id: UUID | None = None,
    ) -> bool:
        raise NotImplementedError
