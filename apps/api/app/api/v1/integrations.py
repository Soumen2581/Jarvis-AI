"""Integration Center API — status, credentials, invoke, audits."""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import AuthPrincipal, assert_project_access, get_current_principal, require_operator
from app.db.session import get_db
from app.interfaces.integrations import IntegrationInvokeRequest
from app.models.project import Project
from app.services.credentials import get_integration_credential_store
from app.services.event_bus import publish_system_event
from app.services.integrations import get_integration_service

router = APIRouter(prefix="/integrations", tags=["integrations"])


class ConnectRequest(BaseModel):
    secret: str = Field(min_length=1)
    key_name: str = "default"
    project_id: UUID | None = None
    scopes: str = ""


class InvokeBody(BaseModel):
    capability_id: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    project_id: UUID | None = None
    execution_session_id: UUID | None = None
    approved: bool = False
    dry_run: bool = False
    timeout_seconds: int | None = None


class AuditRead(BaseModel):
    model_config = {"from_attributes": True}

    id: UUID
    integration_id: str
    capability_id: str
    project_id: UUID | None
    status: str
    message: str
    error: str | None
    arguments_redacted: dict[str, Any]
    output_redacted: dict[str, Any]
    created_at: datetime
    finished_at: datetime | None


@router.get("")
async def list_integrations(
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> list[dict]:
    service = get_integration_service(db)
    statuses = await service.list_status(user_id=principal.user_id)
    return [s.model_dump(mode="json") for s in statuses]


@router.get("/activity", response_model=list[AuditRead])
async def recent_audits(
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> list[AuditRead]:
    service = get_integration_service(db)
    rows = await service.list_audits(user_id=principal.user_id, limit=limit)
    return [AuditRead.model_validate(r) for r in rows]


@router.get("/{integration_id}")
async def get_integration(
    integration_id: str,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> dict:
    service = get_integration_service(db)
    adapter = service.get(integration_id)
    if adapter is None:
        raise HTTPException(status_code=404, detail="Integration not found")
    status_obj = await adapter.status(user_id=principal.user_id)
    return status_obj.model_dump(mode="json")


@router.post("/{integration_id}/connect")
async def connect_integration(
    integration_id: str,
    payload: ConnectRequest,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    service = get_integration_service(db)
    if service.get(integration_id) is None:
        raise HTTPException(status_code=404, detail="Integration not found")
    if payload.project_id is not None:
        project = await db.get(Project, payload.project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        await assert_project_access(db, project, principal)

    store = get_integration_credential_store(db)
    meta = await store.put(
        integration_id=integration_id,
        secret=payload.secret,
        key_name=payload.key_name,
        user_id=principal.user_id,
        project_id=payload.project_id,
        scopes=payload.scopes,
    )
    await publish_system_event(
        db,
        subsystem="integrations",
        event_type="integration.connected",
        message=f"Credential stored for {integration_id}",
        project_id=payload.project_id,
        payload={"integration_id": integration_id, "credential_id": meta["id"]},
    )
    return {"ok": True, "credential": meta}


@router.get("/{integration_id}/credentials")
async def list_credentials(
    integration_id: str,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> list[dict]:
    store = get_integration_credential_store(db)
    return await store.describe(integration_id=integration_id, user_id=principal.user_id)


@router.delete("/{integration_id}/credentials/{credential_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_credential(
    integration_id: str,
    credential_id: UUID,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> None:
    del integration_id
    store = get_integration_credential_store(db)
    ok = await store.revoke(credential_id=credential_id, user_id=principal.user_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Credential not found")
    await publish_system_event(
        db,
        subsystem="integrations",
        event_type="integration.credential_revoked",
        message="Integration credential revoked",
        payload={"credential_id": str(credential_id)},
    )


@router.post("/{integration_id}/invoke")
async def invoke_integration(
    integration_id: str,
    payload: InvokeBody,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    if payload.project_id is not None:
        project = await db.get(Project, payload.project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        await assert_project_access(db, project, principal)

    service = get_integration_service(db)
    result = await service.invoke(
        integration_id=integration_id,
        request=IntegrationInvokeRequest(
            capability_id=payload.capability_id,
            arguments=payload.arguments,
            project_id=payload.project_id,
            user_id=principal.user_id,
            execution_session_id=payload.execution_session_id,
            approved=payload.approved,
            dry_run=payload.dry_run,
            timeout_seconds=payload.timeout_seconds,
        ),
        user_id=principal.user_id,
    )
    return result.model_dump(mode="json")


@router.get("/{integration_id}/audits", response_model=list[AuditRead])
async def list_integration_audits(
    integration_id: str,
    project_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
) -> list[AuditRead]:
    service = get_integration_service(db)
    rows = await service.list_audits(
        integration_id=integration_id,
        project_id=project_id,
        user_id=principal.user_id,
        limit=limit,
    )
    return [AuditRead.model_validate(r) for r in rows]


@router.post("/{integration_id}/cancel/{audit_id}")
async def cancel_integration(
    integration_id: str,
    audit_id: str,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
) -> dict:
    del principal
    service = get_integration_service(db)
    ok = await service.cancel(integration_id=integration_id, audit_id=audit_id)
    return {"ok": ok, "cancelled": ok, "message": "cancelled" if ok else "cancellation_not_supported"}
