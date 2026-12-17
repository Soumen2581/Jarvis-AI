"""Exceptions raised by the DevOS Hermes Agent integration adapter."""

from __future__ import annotations


class HermesError(RuntimeError):
    """Base error raised when communicating with Hermes Agent."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class HermesUnavailableError(HermesError):
    """Raised when Hermes Agent cannot be reached or is disabled."""


class HermesAuthError(HermesError):
    """Raised when Hermes Agent rejects authentication (401/403)."""


class HermesTimeoutError(HermesError):
    """Raised when a Hermes Agent request exceeds its timeout."""
