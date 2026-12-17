"""Authentication and authorization dependencies.

CORS is NOT authentication. Sensitive routes require a Bearer API token
(or SSE query/cookie token). Raw tokens are never logged.
"""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Cookie, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import hash_api_token
from app.db.session import get_db
from app.models.execution import ExecutionSession
from app.models.project import Project
from app.models.user import ApiToken, User


@dataclass(frozen=True)
class AuthPrincipal:
    user_id: UUID | None
    username: str
    role: str  # operator | viewer
    auth_source: str  # env | db | disabled

    @property
    def is_operator(self) -> bool:
        return self.role == "operator"


def _parse_env_tokens(settings: Settings) -> dict[str, tuple[str, str]]:
    """Map token_hash -> (username, role) from DEVOS_API_TOKENS=token:role,token2:viewer."""
    raw = (settings.api_tokens or "").strip()
    if not raw and settings.api_token:
        raw = f"{settings.api_token}:operator"
    mapping: dict[str, tuple[str, str]] = {}
    if not raw:
        return mapping
    for idx, part in enumerate(raw.split(",")):
        part = part.strip()
        if not part:
            continue
        if ":" in part:
            token, role = part.rsplit(":", 1)
            role = role.strip() or "operator"
        else:
            token, role = part, "operator"
        token = token.strip()
        if not token:
            continue
        username = f"env-operator-{idx}" if role == "operator" else f"env-viewer-{idx}"
        digest = hash_api_token(token, secret_key=settings.secret_key)
        mapping[digest] = (username, role if role in {"operator", "viewer"} else "operator")
    return mapping


async def resolve_principal(
    raw_token: str | None,
    db: AsyncSession,
    settings: Settings,
) -> AuthPrincipal | None:
    if not raw_token:
        return None
    digest = hash_api_token(raw_token.strip(), secret_key=settings.secret_key)

    env_map = _parse_env_tokens(settings)
    if digest in env_map:
        username, role = env_map[digest]
        return AuthPrincipal(
            user_id=None,
            username=username,
            role=role,
            auth_source="env",
        )

    result = await db.execute(
        select(ApiToken, User)
        .join(User, User.id == ApiToken.user_id)
        .where(ApiToken.token_hash == digest, ApiToken.revoked_at.is_(None))
    )
    row = result.first()
    if row is None:
        return None
    token, user = row
    return AuthPrincipal(
        user_id=user.id,
        username=user.username,
        role=user.role if user.role in {"operator", "viewer"} else "viewer",
        auth_source="db",
    )


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


# Short-lived, single-use in-memory SSE tickets (ticket -> (principal, expires_monotonic)).
_SSE_TICKETS: dict[str, tuple[AuthPrincipal, float]] = {}
_SSE_TICKET_TTL_SECONDS = 60.0


def issue_sse_ticket(principal: AuthPrincipal, *, ttl_seconds: float = _SSE_TICKET_TTL_SECONDS) -> str:
    """Issue a short-lived single-use ticket for EventSource /stream connections."""
    now = time.monotonic()
    expired = [k for k, (_, exp) in _SSE_TICKETS.items() if exp <= now]
    for k in expired:
        _SSE_TICKETS.pop(k, None)
    ticket = secrets.token_urlsafe(32)
    _SSE_TICKETS[ticket] = (principal, now + ttl_seconds)
    return ticket


def consume_sse_ticket(ticket: str | None) -> AuthPrincipal | None:
    if not ticket:
        return None
    entry = _SSE_TICKETS.pop(ticket.strip(), None)
    if entry is None:
        return None
    principal, expires_at = entry
    if time.monotonic() > expires_at:
        return None
    return principal


async def get_current_principal(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    authorization: Annotated[str | None, Header()] = None,
    access_token: Annotated[str | None, Query(alias="access_token")] = None,
    sse_ticket: Annotated[str | None, Query(alias="sse_ticket")] = None,
    devos_token: Annotated[str | None, Cookie(alias="devos_token")] = None,
) -> AuthPrincipal:
    if not settings.auth_required:
        return AuthPrincipal(
            user_id=None,
            username="anonymous",
            role="operator",
            auth_source="disabled",
        )

    is_stream = str(request.url.path).endswith("/stream")
    if is_stream and sse_ticket:
        ticket_principal = consume_sse_ticket(sse_ticket)
        if ticket_principal is not None:
            return ticket_principal

    # Reject ?access_token= on non-/stream endpoints to prevent leaking tokens in logs/history (D11).
    raw = _extract_bearer(authorization) or (access_token if is_stream else None) or devos_token

    principal = await resolve_principal(raw, db, settings)
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return principal


async def require_operator(
    principal: AuthPrincipal = Depends(get_current_principal),
) -> AuthPrincipal:
    if not principal.is_operator:
        raise HTTPException(status_code=403, detail="Operator role required")
    return principal


async def assert_project_access(
    db: AsyncSession,
    project: Project,
    principal: AuthPrincipal,
) -> None:
    """Enforce project ownership boundaries.

    - Auth disabled (local default): open access.
    - Env bootstrap tokens: full access for single-user local/prod ops.
    - DB-backed users: only projects they own (prevents cross-user memory leakage).
    - Unowned projects: accessible to authenticated operators only.
    """
    del db  # reserved for future ACL tables
    if principal.auth_source == "disabled":
        return
    if principal.auth_source == "env":
        return
    if principal.user_id is not None and project.owner_id == principal.user_id:
        return
    if project.owner_id is None and principal.is_operator:
        return
    raise HTTPException(status_code=403, detail="Project access denied")


async def get_authorized_project(
    project_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> Project:
    project = await db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await assert_project_access(db, project, principal)
    return project


async def get_authorized_execution(
    execution_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> ExecutionSession:
    session = await db.get(ExecutionSession, execution_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Execution not found")
    project = await db.get(Project, session.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    await assert_project_access(db, project, principal)
    return session
