"""Integration registry and orchestration — reuses approvals, events, credentials."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.interfaces.integrations import (
    IntegrationAdapter,
    IntegrationInvokeRequest,
    IntegrationInvokeResult,
    IntegrationStatus,
)
from app.integrations.browser import BrowserAdapter
from app.integrations.computer import ComputerAdapter
from app.integrations.github import GitHubAdapter
from app.models.integration import IntegrationAudit
from app.services.approvals import ApprovalAction, requires_approval
from app.services.event_bus import publish_system_event


def _redact_dict(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in data.items():
        if any(s in k.lower() for s in ("token", "secret", "password", "authorization", "credential")):
            out[k] = "***"
        elif isinstance(v, dict):
            out[k] = _redact_dict(v)
        else:
            out[k] = v
    return out


class IntegrationService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self._adapters: dict[str, IntegrationAdapter] = {
            "github": GitHubAdapter(db),
            "browser": BrowserAdapter(),
            "computer": ComputerAdapter(),
        }

    def register(self, adapter: IntegrationAdapter) -> None:
        self._adapters[adapter.id] = adapter

    def get(self, integration_id: str) -> IntegrationAdapter | None:
        return self._adapters.get(integration_id)

    def list_adapters(self) -> list[IntegrationAdapter]:
        return list(self._adapters.values())

    async def list_status(self, *, user_id: UUID | None = None) -> list[IntegrationStatus]:
        return [await a.status(user_id=user_id) for a in self._adapters.values()]

    async def invoke(
        self,
        *,
        integration_id: str,
        request: IntegrationInvokeRequest,
        user_id: UUID | None = None,
    ) -> IntegrationInvokeResult:
        adapter = self._adapters.get(integration_id)
        if adapter is None:
            return IntegrationInvokeResult(
                ok=False,
                executed=False,
                integration_id=integration_id,
                capability_id=request.capability_id,
                error="unknown_integration",
                message=f"Integration '{integration_id}' is not registered",
            )

        caps = {c.id: c for c in adapter.list_capabilities()}
        cap = caps.get(request.capability_id)

        # Capability flag + approval catalog: model plans are never authorization.
        if cap and (cap.requires_approval or not cap.read_only):
            if integration_id == "computer" or (
                integration_id == "browser" and not cap.read_only
            ):
                action = ApprovalAction.COMPUTER_CONTROL
            elif integration_id == "github" and not cap.read_only:
                action = ApprovalAction.GIT_COMMIT
            else:
                action = ApprovalAction.EXTERNAL_NETWORK
            if requires_approval(action) and not request.approved and not request.dry_run:
                audit = await self._start_audit(
                    integration_id=integration_id,
                    capability_id=request.capability_id,
                    request=request,
                    user_id=user_id,
                )
                result = IntegrationInvokeResult(
                    ok=False,
                    executed=False,
                    integration_id=integration_id,
                    capability_id=request.capability_id,
                    error="approval_required",
                    requires_approval=True,
                    message=(
                        f"Capability requires approval ({action.value}). "
                        "A model-generated plan is not user authorization."
                    ),
                    audit_id=str(audit.id),
                )
                await self._finish_audit(audit, result)
                return result

        # Propagate caller identity for credential scoping (never authorize via model plan).
        if user_id is not None and request.user_id is None:
            request = request.model_copy(update={"user_id": user_id})

        audit = await self._start_audit(
            integration_id=integration_id,
            capability_id=request.capability_id,
            request=request,
            user_id=user_id,
        )
        result = await adapter.invoke(request)
        result.audit_id = str(audit.id)

        # Attach relevant memory titles as hints only (untrusted external content stays separate).
        if request.project_id is not None and result.ok:
            hints = await self._memory_hints(
                project_id=request.project_id,
                query=f"{integration_id} {request.capability_id}",
            )
            if hints:
                result.output = {**result.output, "_memory_hints": hints}

        await self._finish_audit(audit, result)
        await publish_system_event(
            self.db,
            subsystem="integrations",
            event_type=(
                "integration.invoke.succeeded"
                if result.ok and result.executed
                else "integration.invoke.finished"
            ),
            message=result.message or f"{integration_id}.{request.capability_id}",
            project_id=request.project_id,
            execution_session_id=request.execution_session_id,
            payload={
                "integration_id": integration_id,
                "capability_id": request.capability_id,
                "ok": result.ok,
                "executed": result.executed,
                "error": result.error,
                "audit_id": str(audit.id),
            },
        )
        return result

    async def list_audits(
        self,
        *,
        integration_id: str | None = None,
        project_id: UUID | None = None,
        user_id: UUID | None = None,
        limit: int = 50,
    ) -> list[IntegrationAudit]:
        stmt = select(IntegrationAudit).order_by(IntegrationAudit.created_at.desc()).limit(limit)
        if integration_id:
            stmt = stmt.where(IntegrationAudit.integration_id == integration_id)
        if project_id:
            stmt = stmt.where(IntegrationAudit.project_id == project_id)
        if user_id is not None:
            stmt = stmt.where(IntegrationAudit.user_id == user_id)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def cancel(self, *, integration_id: str, audit_id: str) -> bool:
        adapter = self._adapters.get(integration_id)
        if adapter is None:
            return False
        return await adapter.cancel(audit_id)

    async def _memory_hints(self, *, project_id: UUID, query: str) -> list[str]:
        try:
            from app.services.memory import retrieve_for_context

            bundle = await retrieve_for_context(
                self.db,
                query=query,
                project_id=project_id,
                include_global=True,
                limit=5,
            )
            return [h.title for h in bundle.hits[:5]]
        except Exception:  # noqa: BLE001 — memory hints are best-effort
            return []

    async def _start_audit(
        self,
        *,
        integration_id: str,
        capability_id: str,
        request: IntegrationInvokeRequest,
        user_id: UUID | None,
    ) -> IntegrationAudit:
        audit = IntegrationAudit(
            integration_id=integration_id,
            capability_id=capability_id,
            project_id=request.project_id,
            user_id=user_id,
            execution_session_id=request.execution_session_id,
            status="running",
            message="started",
            arguments_redacted=_redact_dict(request.arguments),
            output_redacted={},
        )
        self.db.add(audit)
        await self.db.flush()
        return audit

    async def _finish_audit(
        self, audit: IntegrationAudit, result: IntegrationInvokeResult
    ) -> None:
        audit.status = (
            "succeeded"
            if result.ok and result.executed
            else "denied"
            if result.error in {"approval_required", "disabled", "not_authenticated"}
            else "failed"
            if result.error
            else "completed"
        )
        audit.message = result.message
        audit.error = result.error
        audit.output_redacted = _redact_dict(result.output)
        audit.finished_at = datetime.now(UTC)
        await self.db.flush()


def get_integration_service(db: AsyncSession) -> IntegrationService:
    return IntegrationService(db)
