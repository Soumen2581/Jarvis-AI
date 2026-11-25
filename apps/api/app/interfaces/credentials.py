"""Secure credential access boundary."""

from __future__ import annotations

from abc import ABC, abstractmethod


class CredentialStore(ABC):
    """Resolve secrets without embedding them in code or logs."""

    @abstractmethod
    async def get(self, name: str) -> str | None:
        raise NotImplementedError

    @abstractmethod
    async def exists(self, name: str) -> bool:
        raise NotImplementedError
