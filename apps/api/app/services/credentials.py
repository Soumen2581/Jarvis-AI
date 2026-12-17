"""Credential stores — env bootstrap + encrypted integration vault."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.secret_box import decrypt_secret, encrypt_secret
from app.interfaces.credentials import CredentialStore, IntegrationCredentialStore
from app.models.integration import IntegrationCredential


class EnvCredentialStore(CredentialStore):
    """Resolve secrets from process env / settings. Never logs secret values."""

    async def get(self, name: str) -> str | None:
        settings = get_settings()
        mapping = {
            "OPENAI_API_KEY": settings.openai_api_key,
            "ANTHROPIC_API_KEY": settings.anthropic_api_key,
            "DEVOS_SECRET_KEY": settings.secret_key,
            "GITHUB_TOKEN": getattr(settings, "github_token", None) or os.environ.get("GITHUB_TOKEN"),
        }
        if name in mapping:
            value = mapping[name]
            return value if value and str(value).strip() else None
        value = os.environ.get(name)
        return value if value and value.strip() else None

    async def exists(self, name: str) -> bool:
        return (await self.get(name)) is not None


class EncryptedIntegrationCredentialStore(IntegrationCredentialStore):
    """Fernet-encrypted credentials in Postgres. API responses never include secrets."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.settings = get_settings()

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
        if not secret or not secret.strip():
            raise ValueError("secret must be non-empty")
        # Revoke prior active credential for same identity
        existing = await self._find_active(
            integration_id=integration_id,
            key_name=key_name,
            user_id=user_id,
            project_id=project_id,
        )
        now = datetime.now(UTC)
        if existing is not None:
            existing.revoked_at = now
        ciphertext = encrypt_secret(secret.strip(), secret_key=self.settings.secret_key)
        prefix = secret.strip()[:4]
        row = IntegrationCredential(
            integration_id=integration_id,
            key_name=key_name,
            ciphertext=ciphertext,
            token_prefix=prefix,
            user_id=user_id,
            project_id=project_id,
            scopes=scopes,
            rotated_at=now if existing else None,
        )
        self.db.add(row)
        await self.db.flush()
        return {
            "id": str(row.id),
            "integration_id": row.integration_id,
            "key_name": row.key_name,
            "token_prefix": row.token_prefix,
            "scopes": row.scopes,
            "user_id": str(row.user_id) if row.user_id else None,
            "project_id": str(row.project_id) if row.project_id else None,
            "revoked": False,
        }

    async def get_secret(
        self,
        *,
        integration_id: str,
        key_name: str = "default",
        user_id: UUID | None = None,
        project_id: UUID | None = None,
    ) -> str | None:
        row = await self._find_active(
            integration_id=integration_id,
            key_name=key_name,
            user_id=user_id,
            project_id=project_id,
        )
        if row is None:
            return None
        return decrypt_secret(row.ciphertext, secret_key=self.settings.secret_key)

    async def describe(
        self,
        *,
        integration_id: str | None = None,
        user_id: UUID | None = None,
        project_id: UUID | None = None,
    ) -> list[dict]:
        stmt = select(IntegrationCredential).where(IntegrationCredential.revoked_at.is_(None))
        if integration_id:
            stmt = stmt.where(IntegrationCredential.integration_id == integration_id)
        if user_id is not None:
            stmt = stmt.where(IntegrationCredential.user_id == user_id)
        if project_id is not None:
            stmt = stmt.where(IntegrationCredential.project_id == project_id)
        result = await self.db.execute(stmt.order_by(IntegrationCredential.created_at.desc()))
        rows = list(result.scalars().all())
        return [
            {
                "id": str(r.id),
                "integration_id": r.integration_id,
                "key_name": r.key_name,
                "token_prefix": r.token_prefix,
                "scopes": r.scopes,
                "user_id": str(r.user_id) if r.user_id else None,
                "project_id": str(r.project_id) if r.project_id else None,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "rotated_at": r.rotated_at.isoformat() if r.rotated_at else None,
                # Explicitly omit ciphertext / secret
            }
            for r in rows
        ]

    async def revoke(self, *, credential_id: UUID, user_id: UUID | None = None) -> bool:
        row = await self.db.get(IntegrationCredential, credential_id)
        if row is None or row.revoked_at is not None:
            return False
        if user_id is not None and row.user_id is not None and row.user_id != user_id:
            return False
        row.revoked_at = datetime.now(UTC)
        await self.db.flush()
        return True

    async def _find_active(
        self,
        *,
        integration_id: str,
        key_name: str,
        user_id: UUID | None,
        project_id: UUID | None,
    ) -> IntegrationCredential | None:
        stmt = select(IntegrationCredential).where(
            IntegrationCredential.integration_id == integration_id,
            IntegrationCredential.key_name == key_name,
            IntegrationCredential.revoked_at.is_(None),
        )
        if user_id is not None:
            stmt = stmt.where(IntegrationCredential.user_id == user_id)
        if project_id is not None:
            stmt = stmt.where(IntegrationCredential.project_id == project_id)
        stmt = stmt.order_by(IntegrationCredential.created_at.desc()).limit(1)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()


def get_credential_store() -> CredentialStore:
    return EnvCredentialStore()


def get_integration_credential_store(db: AsyncSession) -> IntegrationCredentialStore:
    return EncryptedIntegrationCredentialStore(db)
