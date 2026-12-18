"""DevOS control-plane endpoints for the Hermes Agent intelligence runtime.

All routes are gated behind `require_operator` and `enforce_jarvis_rate_limit`.
The browser never connects directly to Hermes (`127.0.0.1:8642`).
"""

from __future__ import annotations

import json
import re
from collections import deque
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse

from app.core.auth import AuthPrincipal, require_operator
from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.rate_limit import enforce_jarvis_rate_limit
from app.integrations.hermes import (
    HermesAuthError,
    HermesClient,
    HermesError,
    HermesTimeoutError,
    HermesUnavailableError,
    compose_run_instructions,
    list_specialists,
    publish_hermes_event,
    session_key_for_conversation,
)
from app.integrations.hermes.models import (
    HermesApprovalRequest,
    HermesRunRequest,
    HermesSkillSummary,
    HermesStatusResponse,
    HermesSteerRequest,
)
from app.schemas.jarvis_platform import AssistantOrbState
from app.services.agent_runtime import resolve_active_runtime_name
from app.services.realtime_hub import get_event_hub

logger = get_logger("devos.jarvis.hermes")
router = APIRouter(prefix="/jarvis/hermes", tags=["jarvis-hermes"])

_CURATED_SKILLS_DIR = Path(__file__).resolve().parents[5] / "config" / "hermes" / "skills"
_AUDIT_LOG: deque[dict[str, Any]] = deque(maxlen=200)
_RUN_META: dict[str, dict[str, str | None]] = {}
_RECENT_FAILURES: dict[str, str] = {}


async def _record_hermes_operational_memory(
    request: Request,
    *,
    run_id: str,
    event_name: str,
    mapped_payload: dict[str, Any],
) -> None:
    """Best-effort operational memory candidate on Hermes run error or post-failure recovery."""
    if event_name not in {"agent.error", "agent.completed"}:
        return
    meta = _RUN_META.get(run_id, {})
    scope_key = str(meta.get("specialist") or meta.get("skill") or "hermes")
    try:
        from app.api.v1.jarvis_voice import _open_optional_db
        from app.models.enums import MemoryCategory
        from app.services.operational_memory import record_operational_memory_candidate

        if event_name == "agent.error":
            err_text = str(mapped_payload.get("error") or mapped_payload.get("detail") or "Hermes run failed")
            _RECENT_FAILURES[scope_key] = err_text[:300]
            if len(_RECENT_FAILURES) > 100:
                _RECENT_FAILURES.pop(next(iter(_RECENT_FAILURES)))
            async with _open_optional_db(request) as db:
                if db is None:
                    return
                await record_operational_memory_candidate(
                    db,
                    category=MemoryCategory.FAILURE,
                    title=f"Hermes {scope_key} run failed: {err_text[:90]}",
                    content=f"Run {run_id} ({scope_key}) failed: {err_text[:1200]}",
                    source_ref=f"hermes_run:{scope_key}:error",
                    source="hermes_runtime",
                    extra_data={"run_id": run_id, "scope": scope_key},
                )
        elif event_name == "agent.completed" and scope_key in _RECENT_FAILURES:
            prior_err = _RECENT_FAILURES.pop(scope_key)
            async with _open_optional_db(request) as db:
                if db is None:
                    return
                await record_operational_memory_candidate(
                    db,
                    category=MemoryCategory.SOLUTION,
                    title=f"Hermes {scope_key} recovered after prior failure",
                    content=(
                        f"Run {run_id} ({scope_key}) completed successfully after prior failure: "
                        f"{prior_err[:600]}"
                    ),
                    source_ref=f"hermes_run:{scope_key}:recovery",
                    source="hermes_runtime",
                    extra_data={"run_id": run_id, "scope": scope_key},
                )
    except Exception:  # noqa: BLE001
        pass


def _record_audit(
    *,
    action: str,
    run_id: str | None,
    permission_decision: str,
    execution_outcome: str,
    user: str | None = None,
    conversation_id: str | None = None,
    tool_name: str | None = None,
    approval_identity: str | None = None,
    detail: str | None = None,
) -> dict[str, Any]:
    meta = _RUN_META.get(run_id or "", {})
    entry: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "action": action,
        "user": user or meta.get("user") or "system",
        "conversation_id": conversation_id or meta.get("conversation_id"),
        "hermes_run_id": run_id,
        "tool_name": tool_name,
        "permission_decision": permission_decision,
        "approval_identity": approval_identity,
        "execution_outcome": execution_outcome,
    }
    if detail:
        entry["detail"] = detail[:240]
    _AUDIT_LOG.appendleft(entry)
    log_fn = logger.warning if permission_decision in {"denied", "approved_always"} else logger.info
    log_fn("hermes_execution_audit", **entry)
    return entry


async def _persist_audit_entry(request: Request, entry: dict[str, Any]) -> None:
    """Best-effort write of an 8-field audit record to PostgreSQL `hermes_audit_logs`."""
    try:
        from app.api.v1.jarvis_voice import _open_optional_db
        from app.models.governance import HermesAuditLog

        async with _open_optional_db(request) as db:
            if db is None:
                return
            db.add(
                HermesAuditLog(
                    action=str(entry.get("action") or "unknown")[:80],
                    actor=str(entry.get("user") or "system")[:128],
                    conversation_id=(
                        str(entry["conversation_id"])[:128]
                        if entry.get("conversation_id")
                        else None
                    ),
                    hermes_run_id=(
                        str(entry["hermes_run_id"])[:128]
                        if entry.get("hermes_run_id")
                        else None
                    ),
                    tool_name=(
                        str(entry["tool_name"])[:128] if entry.get("tool_name") else None
                    ),
                    permission_decision=str(entry.get("permission_decision") or "n/a")[:64],
                    approval_identity=(
                        str(entry["approval_identity"])[:128]
                        if entry.get("approval_identity")
                        else None
                    ),
                    execution_outcome=str(entry.get("execution_outcome") or "unknown")[:64],
                    detail=str(entry["detail"])[:500] if entry.get("detail") else None,
                )
            )
            await db.flush()
    except Exception:  # noqa: BLE001
        pass


async def _record_audit_durable(request: Request, **kwargs: Any) -> dict[str, Any]:
    entry = _record_audit(**kwargs)
    await _persist_audit_entry(request, entry)
    return entry


async def _upsert_pending_approval(
    request: Request,
    *,
    request_id: str,
    run_id: str,
    tool_name: str | None,
    command_preview: str | None,
    ttl_seconds: int = 600,
) -> None:
    """Persist a pending Hermes approval request with an expiration timestamp."""
    try:
        from sqlalchemy import select

        from app.api.v1.jarvis_voice import _open_optional_db
        from app.models.governance import HermesApprovalRecord

        now = datetime.now(UTC)
        async with _open_optional_db(request) as db:
            if db is None:
                return
            existing = await db.scalar(
                select(HermesApprovalRecord).where(HermesApprovalRecord.request_id == request_id)
            )
            if existing is not None:
                return
            db.add(
                HermesApprovalRecord(
                    request_id=request_id[:128],
                    run_id=run_id[:128],
                    tool_name=tool_name[:128] if tool_name else None,
                    action=str(tool_name or "shell.exec")[:80],
                    scope="once",
                    command_preview=(command_preview or "")[:1000] or None,
                    status="pending",
                    expires_at=now + timedelta(seconds=max(30, int(ttl_seconds))),
                )
            )
            await db.flush()
    except Exception:  # noqa: BLE001
        pass


def _require_hermes(settings: Settings) -> HermesClient:
    if not settings.hermes_enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Hermes Agent is disabled (set HERMES_ENABLED=true and HERMES_API_KEY).",
        )
    if not settings.hermes_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="HERMES_API_KEY is required when HERMES_ENABLED=true.",
        )
    return HermesClient.from_settings(settings)


def _translate_hermes_error(exc: HermesError) -> HTTPException:
    if isinstance(exc, HermesAuthError):
        return HTTPException(status_code=502, detail=str(exc))
    if isinstance(exc, HermesTimeoutError):
        return HTTPException(status_code=504, detail=str(exc))
    if isinstance(exc, HermesUnavailableError):
        return HTTPException(status_code=503, detail=str(exc))
    code = exc.status_code if exc.status_code and 400 <= exc.status_code < 600 else 502
    return HTTPException(status_code=code, detail=str(exc))


def _load_local_curated_skills() -> list[HermesSkillSummary]:
    if not _CURATED_SKILLS_DIR.is_dir():
        return []
    results: list[HermesSkillSummary] = []
    for skill_md in sorted(_CURATED_SKILLS_DIR.glob("*/SKILL.md")):
        text = skill_md.read_text(encoding="utf-8", errors="replace")
        fm_match = re.match(r"^---\s*\n(.*?)\n---", text, flags=re.DOTALL)
        name = skill_md.parent.name
        desc = ""
        version: str | None = None
        tags: list[str] = []
        if fm_match:
            fm = fm_match.group(1)
            for line in fm.splitlines():
                stripped = line.strip()
                if stripped.startswith("name:"):
                    name = stripped.split(":", 1)[1].strip().strip('"\'') or name
                elif stripped.startswith("description:"):
                    desc = stripped.split(":", 1)[1].strip().strip('"\'')
                elif stripped.startswith("version:"):
                    version = stripped.split(":", 1)[1].strip().strip('"\'') or None
                elif stripped.startswith("tags:"):
                    raw_tags = stripped.split(":", 1)[1].strip().strip("[]")
                    tags = [t.strip().strip('"\'') for t in raw_tags.split(",") if t.strip()]
        results.append(
            HermesSkillSummary(
                name=name,
                description=desc,
                source="local_curated",
                curated=True,
                tags=tags,
                version=version,
            )
        )
    return results


@router.get("/status", response_model=HermesStatusResponse)
async def hermes_status(
    settings: Settings = Depends(get_settings),
) -> HermesStatusResponse:
    active = resolve_active_runtime_name(settings)
    if not settings.hermes_enabled:
        return HermesStatusResponse(
            enabled=False,
            configured=False,
            active_runtime=active,
            configured_runtime=settings.jarvis_agent_runtime,
            status="disabled",
            endpoint=settings.hermes_base_url,
            detail="Set HERMES_ENABLED=true and HERMES_API_KEY to enable.",
        )
    client = HermesClient.from_settings(settings)
    try:
        health = await client.health()
        caps: dict[str, Any] = {}
        try:
            caps = await client.capabilities()
        except HermesError:
            caps = {}
        endpoints = caps.get("endpoints")
        ep_count = len(endpoints) if isinstance(endpoints, dict) else 0
        raw_model = caps.get("model")
        model_name = (
            raw_model.get("name")
            if isinstance(raw_model, dict)
            else (raw_model.strip() or None)
            if isinstance(raw_model, str)
            else None
        )
        return HermesStatusResponse(
            enabled=True,
            configured=settings.hermes_configured,
            active_runtime=active,
            configured_runtime=settings.jarvis_agent_runtime,
            status=str(health.get("status", "ok")),
            endpoint=settings.hermes_base_url,
            version=str(health.get("version")) if health.get("version") else None,
            model_name=model_name,
            endpoints_count=ep_count,
            features=caps.get("features") if isinstance(caps.get("features"), dict) else {},
        )
    except HermesError as exc:
        return HermesStatusResponse(
            enabled=True,
            configured=settings.hermes_configured,
            active_runtime=active,
            configured_runtime=settings.jarvis_agent_runtime,
            status="offline",
            endpoint=settings.hermes_base_url,
            detail=str(exc),
        )


@router.get("/skills")
async def hermes_skills(
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    local_skills = _load_local_curated_skills()
    curated_by_name = {s.name: s for s in local_skills}
    if not settings.hermes_configured:
        return {
            "source": "local_curated",
            "hermes_status": "disabled" if not settings.hermes_enabled else "unconfigured",
            "count": len(local_skills),
            "curated_count": len(local_skills),
            "skills": [s.model_dump() for s in local_skills],
        }
    client = HermesClient.from_settings(settings)
    try:
        raw = await client.list_skills()
        normalized: list[dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "unknown"))
            local = curated_by_name.get(name)
            raw_tags = list(item.get("tags", [])) if isinstance(item.get("tags"), list) else []
            normalized.append(
                HermesSkillSummary(
                    name=name,
                    description=str(item.get("description") or (local.description if local else "")),
                    source="hermes",
                    curated=local is not None,
                    tags=raw_tags or (local.tags if local else []),
                    version=(str(item.get("version")) if item.get("version") else (local.version if local else None)),
                ).model_dump()
            )
        normalized.sort(key=lambda s: (0 if s["curated"] else 1, s["name"]))
        return {
            "source": "hermes",
            "hermes_status": "ok",
            "count": len(normalized),
            "curated_count": sum(1 for s in normalized if s["curated"]),
            "skills": normalized,
        }
    except HermesError as exc:
        return {
            "source": "local_curated",
            "hermes_status": "offline",
            "detail": str(exc),
            "count": len(local_skills),
            "curated_count": len(local_skills),
            "skills": [s.model_dump() for s in local_skills],
        }


@router.get("/specialists")
async def hermes_specialists() -> dict[str, Any]:
    """Return the six scoped specialist workflow profiles backed by native Hermes delegation."""
    profiles = list_specialists()
    return {
        "execution_model": "ephemeral_delegate_task",
        "shared_runtime_model": True,
        "inherits_devos_permissions": True,
        "count": len(profiles),
        "specialists": [p.model_dump() for p in profiles],
    }


@router.get("/toolsets")
async def hermes_toolsets(
    settings: Settings = Depends(get_settings),
) -> Any:
    client = _require_hermes(settings)
    try:
        return await client.list_toolsets()
    except HermesError as exc:
        raise _translate_hermes_error(exc) from exc


@router.get("/audit")
async def hermes_audit_log(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    _principal: AuthPrincipal = Depends(require_operator),
) -> dict[str, Any]:
    """Return recent structured Hermes execution & approval audit entries.

    Reads from durable PostgreSQL `hermes_audit_logs` when reachable (survives
    API restarts), falling back to the in-memory ring buffer if DB is offline.
    """
    try:
        from sqlalchemy import select

        from app.api.v1.jarvis_voice import _open_optional_db
        from app.models.governance import HermesAuditLog

        async with _open_optional_db(request) as db:
            if db is not None:
                rows = list(
                    (
                        await db.execute(
                            select(HermesAuditLog)
                            .order_by(HermesAuditLog.timestamp.desc())
                            .limit(limit)
                        )
                    )
                    .scalars()
                    .all()
                )
                entries = [
                    {
                        "timestamp": r.timestamp.isoformat() if r.timestamp else None,
                        "action": r.action,
                        "user": r.actor,
                        "conversation_id": r.conversation_id,
                        "hermes_run_id": r.hermes_run_id,
                        "tool_name": r.tool_name,
                        "permission_decision": r.permission_decision,
                        "approval_identity": r.approval_identity,
                        "execution_outcome": r.execution_outcome,
                        **({"detail": r.detail} if r.detail else {}),
                    }
                    for r in rows
                ]
                return {"count": len(entries), "source": "postgres", "entries": entries}
    except Exception:  # noqa: BLE001
        pass

    entries = list(_AUDIT_LOG)[:limit]
    return {"count": len(entries), "source": "memory", "entries": entries}


@router.get("/approvals")
async def list_hermes_approvals(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    _principal: AuthPrincipal = Depends(require_operator),
) -> dict[str, Any]:
    """List persisted Hermes approval requests, auto-expiring overdue pending rows."""
    from sqlalchemy import select

    from app.api.v1.jarvis_voice import _open_optional_db
    from app.models.governance import HermesApprovalRecord

    now = datetime.now(UTC)
    async with _open_optional_db(request) as db:
        if db is None:
            return {"count": 0, "source": "offline", "approvals": []}
        # Auto-expire overdue pending approvals
        overdue = list(
            (
                await db.execute(
                    select(HermesApprovalRecord).where(
                        HermesApprovalRecord.status == "pending",
                        HermesApprovalRecord.expires_at <= now,
                    )
                )
            )
            .scalars()
            .all()
        )
        for row in overdue:
            row.status = "expired"
            row.decided_at = now
            row.reason = "Approval TTL elapsed"
        if overdue:
            await db.flush()

        stmt = select(HermesApprovalRecord).order_by(HermesApprovalRecord.created_at.desc()).limit(limit)
        if status_filter:
            stmt = stmt.where(HermesApprovalRecord.status == status_filter.strip().lower())
        rows = list((await db.execute(stmt)).scalars().all())
        return {
            "count": len(rows),
            "source": "postgres",
            "approvals": [
                {
                    "id": str(r.id),
                    "request_id": r.request_id,
                    "run_id": r.run_id,
                    "tool_name": r.tool_name,
                    "action": r.action,
                    "scope": r.scope,
                    "command_preview": r.command_preview,
                    "status": r.status,
                    "expires_at": r.expires_at.isoformat() if r.expires_at else None,
                    "decided_by": r.decided_by,
                    "decided_at": r.decided_at.isoformat() if r.decided_at else None,
                    "reason": r.reason,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ],
        }


@router.post("/runs")
async def create_hermes_run(
    payload: HermesRunRequest,
    request: Request,
    principal: AuthPrincipal = Depends(require_operator),
    _rate: None = Depends(enforce_jarvis_rate_limit),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    try:
        composed_instructions, resolved_specialist, resolved_skill = compose_run_instructions(
            skill=payload.skill,
            specialist=payload.specialist,
            base_instructions=payload.instructions,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    client = _require_hermes(settings)
    hub = get_event_hub()
    actor = str(principal.user_id) if principal.user_id else principal.role
    specialist_id = resolved_specialist.id if resolved_specialist else None
    detail_label = " · ".join(p for p in ("hermes", specialist_id, resolved_skill, "starting run") if p)
    hub.set_orb_state(AssistantOrbState.PROCESSING, detail=detail_label[:160])
    try:
        result = await client.create_run(
            user_input=payload.input,
            model=payload.model or (settings.hermes_default_model or None),
            session_id=payload.session_id,
            session_key=session_key_for_conversation(payload.conversation_id),
            instructions=composed_instructions,
            idempotency_key=payload.idempotency_key,
        )
        run_id = str(result.get("run_id") or result.get("id") or "")
        if run_id:
            if len(_RUN_META) > 500:
                _RUN_META.clear()
            _RUN_META[run_id] = {
                "user": actor,
                "conversation_id": payload.conversation_id,
                "skill": resolved_skill,
                "specialist": specialist_id,
            }
        run_detail_parts = [p for p in (f"specialist={specialist_id}" if specialist_id else None, f"skill={resolved_skill}" if resolved_skill else None) if p]
        await _record_audit_durable(
            request,
            action="run.created",
            run_id=run_id or None,
            permission_decision="allow",
            execution_outcome=str(result.get("status") or "started"),
            user=actor,
            conversation_id=payload.conversation_id,
            detail=" ".join(run_detail_parts) or None,
        )
        hub.publish(
            "agent.started",
            {
                "runtime": "hermes",
                "run_id": run_id,
                "conversation_id": payload.conversation_id,
                "skill": resolved_skill,
                "specialist": specialist_id,
            },
        )
        if resolved_skill is not None:
            result = {**result, "skill": resolved_skill}
        if specialist_id is not None:
            result = {**result, "specialist": specialist_id}
        return result
    except HermesError as exc:
        await _record_audit_durable(
            request,
            action="run.created",
            run_id=None,
            permission_decision="allow",
            execution_outcome="failed",
            user=actor,
            conversation_id=payload.conversation_id,
            detail=str(exc),
        )
        hub.set_orb_state(AssistantOrbState.ERROR, detail=str(exc)[:160])
        raise _translate_hermes_error(exc) from exc


@router.get("/runs/{run_id}")
async def get_hermes_run(
    run_id: str,
    _principal: AuthPrincipal = Depends(require_operator),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    client = _require_hermes(settings)
    try:
        return await client.get_run(run_id)
    except HermesError as exc:
        raise _translate_hermes_error(exc) from exc


@router.get("/runs/{run_id}/events")
async def stream_hermes_run_events(
    run_id: str,
    request: Request,
    _principal: AuthPrincipal = Depends(require_operator),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    client = _require_hermes(settings)
    last_event_id = request.headers.get("Last-Event-ID")

    async def _gen() -> AsyncIterator[str]:
        terminal = False
        hub = get_event_hub()
        try:
            async for event_name, data in client.stream_run_events(run_id, last_event_id=last_event_id):
                if await request.is_disconnected():
                    break
                mapped_name, mapped_payload = publish_hermes_event(data, event_name_hint=event_name)
                if mapped_name in {
                    "agent.tool_started",
                    "agent.tool_completed",
                    "agent.subagent_started",
                    "agent.subagent_completed",
                    "agent.approval_required",
                    "agent.completed",
                    "agent.error",
                    "agent.cancelled",
                }:
                    tool_nm = mapped_payload.get("tool") or mapped_payload.get("tool_name")
                    if mapped_name in {"agent.subagent_started", "agent.subagent_completed"} and not tool_nm:
                        tool_nm = "delegate_task"
                    req_id = (
                        mapped_payload.get("request_id")
                        or mapped_payload.get("approval_id")
                        or mapped_payload.get("subagent_id")
                    )
                    await _record_audit_durable(
                        request,
                        action=mapped_name,
                        run_id=run_id,
                        permission_decision=(
                            "pending_approval" if mapped_name == "agent.approval_required" else "n/a"
                        ),
                        execution_outcome=(
                            "waiting_approval"
                            if mapped_name == "agent.approval_required"
                            else str(mapped_payload.get("status") or mapped_name.replace("agent.", ""))
                        ),
                        tool_name=str(tool_nm) if tool_nm else None,
                        approval_identity=str(req_id) if req_id else None,
                        detail=str(
                            mapped_payload.get("error")
                            or mapped_payload.get("command")
                            or mapped_payload.get("goal")
                            or ""
                        )
                        or None,
                    )
                    if mapped_name == "agent.approval_required" and req_id:
                        await _upsert_pending_approval(
                            request,
                            request_id=str(req_id),
                            run_id=run_id,
                            tool_name=str(tool_nm) if tool_nm else None,
                            command_preview=str(
                                mapped_payload.get("command") or mapped_payload.get("description") or ""
                            ),
                            ttl_seconds=settings.hermes_approval_ttl_seconds,
                        )
                if mapped_name in {"agent.completed", "agent.error", "agent.cancelled"}:
                    terminal = True
                    await _record_hermes_operational_memory(
                        request,
                        run_id=run_id,
                        event_name=mapped_name,
                        mapped_payload=mapped_payload,
                    )
                yield f"event: {mapped_name}\ndata: {json.dumps(mapped_payload)}\n\n"
        except HermesError as exc:
            terminal = True
            err_payload = {"runtime": "hermes", "run_id": run_id, "error": str(exc)}
            hub.set_orb_state(AssistantOrbState.ERROR, detail=str(exc)[:160])
            yield f"event: agent.error\ndata: {json.dumps(err_payload)}\n\n"
        except Exception as exc:  # noqa: BLE001
            terminal = True
            err_payload = {"runtime": "hermes", "run_id": run_id, "error": str(exc)}
            hub.set_orb_state(AssistantOrbState.ERROR, detail=str(exc)[:160])
            yield f"event: agent.error\ndata: {json.dumps(err_payload)}\n\n"
        finally:
            if not terminal and hub.orb_state in {
                AssistantOrbState.PROCESSING,
                AssistantOrbState.REASONING,
            }:
                hub.set_orb_state(AssistantOrbState.IDLE)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/runs/{run_id}/approval")
async def approve_hermes_run(
    run_id: str,
    payload: HermesApprovalRequest,
    request: Request,
    principal: AuthPrincipal = Depends(require_operator),
    _rate: None = Depends(enforce_jarvis_rate_limit),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    actor = str(principal.user_id) if principal.user_id else principal.role
    if payload.choice == "always" and not payload.confirm_permanent:
        await _record_audit_durable(
            request,
            action="approval.responded",
            run_id=run_id,
            permission_decision="denied",
            execution_outcome="rejected_unconfirmed_permanent",
            user=actor,
            tool_name=payload.tool_name,
            approval_identity=payload.request_id,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Permanent 'always' approval requires confirm_permanent=true.",
        )

    # Enforce persisted approval TTL before forwarding to Hermes.
    if payload.request_id:
        try:
            from sqlalchemy import select

            from app.api.v1.jarvis_voice import _open_optional_db
            from app.models.governance import HermesApprovalRecord

            now = datetime.now(UTC)
            async with _open_optional_db(request) as db:
                if db is not None:
                    rec = await db.scalar(
                        select(HermesApprovalRecord).where(
                            HermesApprovalRecord.request_id == payload.request_id
                        )
                    )
                    if rec is not None:
                        exp = rec.expires_at
                        if exp.tzinfo is None:
                            exp = exp.replace(tzinfo=UTC)
                        if rec.status == "expired" or (rec.status == "pending" and exp <= now):
                            rec.status = "expired"
                            rec.decided_at = now
                            rec.reason = "Approval TTL elapsed"
                            await db.flush()
                            await _record_audit_durable(
                                request,
                                action="approval.expired",
                                run_id=run_id,
                                permission_decision="expired",
                                execution_outcome="rejected_expired",
                                user=actor,
                                tool_name=payload.tool_name or rec.tool_name,
                                approval_identity=payload.request_id,
                            )
                            raise HTTPException(
                                status_code=status.HTTP_410_GONE,
                                detail="Approval request has expired. Re-run the action to request fresh approval.",
                            )
        except HTTPException:
            raise
        except Exception:  # noqa: BLE001
            pass

    client = _require_hermes(settings)
    try:
        res = await client.submit_approval(
            run_id,
            choice=payload.choice,
            request_id=payload.request_id,
            resolve_all=payload.resolve_all,
        )
        decision = "denied" if payload.choice == "deny" else f"approved_{payload.choice}"
        if payload.request_id:
            try:
                from sqlalchemy import select

                from app.api.v1.jarvis_voice import _open_optional_db
                from app.models.governance import HermesApprovalRecord

                async with _open_optional_db(request) as db:
                    if db is not None:
                        rec = await db.scalar(
                            select(HermesApprovalRecord).where(
                                HermesApprovalRecord.request_id == payload.request_id
                            )
                        )
                        if rec is not None:
                            rec.status = decision
                            rec.decided_by = actor
                            rec.decided_at = datetime.now(UTC)
                            await db.flush()
            except Exception:  # noqa: BLE001
                pass
        await _record_audit_durable(
            request,
            action="approval.responded",
            run_id=run_id,
            permission_decision=decision,
            execution_outcome="denied" if payload.choice == "deny" else "resumed",
            user=actor,
            tool_name=payload.tool_name,
            approval_identity=payload.request_id,
        )
        hub = get_event_hub()
        hub.publish(
            "agent.approval_responded",
            {
                "runtime": "hermes",
                "run_id": run_id,
                "choice": payload.choice,
                "request_id": payload.request_id,
            },
        )
        if payload.choice == "deny":
            hub.set_orb_state(AssistantOrbState.INTERRUPTED, detail=f"hermes · denied {payload.tool_name or 'action'}")
        else:
            hub.set_orb_state(AssistantOrbState.REASONING, detail=f"hermes · resumed ({payload.choice})")
        return res
    except HermesError as exc:
        raise _translate_hermes_error(exc) from exc


@router.post("/runs/{run_id}/steer")
async def steer_hermes_run(
    run_id: str,
    payload: HermesSteerRequest,
    principal: AuthPrincipal = Depends(require_operator),
    _rate: None = Depends(enforce_jarvis_rate_limit),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    client = _require_hermes(settings)
    actor = str(principal.user_id) if principal.user_id else principal.role
    try:
        res = await client.steer_run(run_id, message=payload.message)
        _record_audit(
            action="run.steered",
            run_id=run_id,
            permission_decision="allow",
            execution_outcome="steered",
            user=actor,
        )
        return res
    except HermesError as exc:
        raise _translate_hermes_error(exc) from exc


@router.post("/runs/{run_id}/stop")
async def stop_hermes_run(
    run_id: str,
    principal: AuthPrincipal = Depends(require_operator),
    _rate: None = Depends(enforce_jarvis_rate_limit),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    client = _require_hermes(settings)
    actor = str(principal.user_id) if principal.user_id else principal.role
    try:
        res = await client.stop_run(run_id)
        _record_audit(
            action="run.stopped",
            run_id=run_id,
            permission_decision="stopped",
            execution_outcome=str(res.get("status") or "stopping"),
            user=actor,
        )
        get_event_hub().set_orb_state(AssistantOrbState.INTERRUPTED, detail=f"hermes · stopped {run_id}")
        return res
    except HermesError as exc:
        raise _translate_hermes_error(exc) from exc
