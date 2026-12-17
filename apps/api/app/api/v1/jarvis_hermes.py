"""DevOS control-plane endpoints for the Hermes Agent intelligence runtime.

All routes are gated behind `require_operator` and `enforce_jarvis_rate_limit`.
The browser never connects directly to Hermes (`127.0.0.1:8642`).
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from app.core.auth import AuthPrincipal, require_operator
from app.core.config import Settings, get_settings
from app.core.rate_limit import enforce_jarvis_rate_limit
from app.integrations.hermes import (
    HermesAuthError,
    HermesClient,
    HermesError,
    HermesTimeoutError,
    HermesUnavailableError,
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

router = APIRouter(prefix="/jarvis/hermes", tags=["jarvis-hermes"])

_CURATED_SKILLS_DIR = Path(__file__).resolve().parents[5] / "config" / "hermes" / "skills"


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
        return HermesStatusResponse(
            enabled=True,
            configured=settings.hermes_configured,
            active_runtime=active,
            configured_runtime=settings.jarvis_agent_runtime,
            status=str(health.get("status", "ok")),
            endpoint=settings.hermes_base_url,
            version=str(health.get("version")) if health.get("version") else None,
            model_name=(caps.get("model") or {}).get("name") if isinstance(caps.get("model"), dict) else None,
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
    if not settings.hermes_configured:
        return {
            "source": "local_curated",
            "hermes_status": "disabled" if not settings.hermes_enabled else "unconfigured",
            "count": len(local_skills),
            "skills": [s.model_dump() for s in local_skills],
        }
    client = HermesClient.from_settings(settings)
    try:
        raw = await client.list_skills()
        normalized = [
            HermesSkillSummary(
                name=str(item.get("name", "unknown")),
                description=str(item.get("description", "")),
                source="hermes",
                tags=list(item.get("tags", [])) if isinstance(item.get("tags"), list) else [],
                version=str(item.get("version")) if item.get("version") else None,
            ).model_dump()
            for item in raw
            if isinstance(item, dict)
        ]
        return {
            "source": "hermes",
            "hermes_status": "ok",
            "count": len(normalized),
            "skills": normalized,
        }
    except HermesError as exc:
        return {
            "source": "local_curated",
            "hermes_status": "offline",
            "detail": str(exc),
            "count": len(local_skills),
            "skills": [s.model_dump() for s in local_skills],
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


@router.post("/runs")
async def create_hermes_run(
    payload: HermesRunRequest,
    _principal: AuthPrincipal = Depends(require_operator),
    _rate: None = Depends(enforce_jarvis_rate_limit),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    client = _require_hermes(settings)
    hub = get_event_hub()
    hub.set_orb_state(AssistantOrbState.PROCESSING, detail="hermes · starting run")
    try:
        result = await client.create_run(
            user_input=payload.input,
            model=payload.model or (settings.hermes_default_model or None),
            session_id=payload.session_id,
            session_key=session_key_for_conversation(payload.conversation_id),
            instructions=payload.instructions,
            idempotency_key=payload.idempotency_key,
        )
        run_id = result.get("run_id") or result.get("id")
        hub.publish(
            "agent.started",
            {"runtime": "hermes", "run_id": run_id, "conversation_id": payload.conversation_id},
        )
        return result
    except HermesError as exc:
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
                if mapped_name in {"agent.completed", "agent.error", "agent.cancelled"}:
                    terminal = True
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
    _principal: AuthPrincipal = Depends(require_operator),
    _rate: None = Depends(enforce_jarvis_rate_limit),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    client = _require_hermes(settings)
    try:
        res = await client.submit_approval(
            run_id,
            choice=payload.choice,
            request_id=payload.request_id,
            resolve_all=payload.resolve_all,
        )
        get_event_hub().publish(
            "agent.approval_responded",
            {"runtime": "hermes", "run_id": run_id, "choice": payload.choice},
        )
        return res
    except HermesError as exc:
        raise _translate_hermes_error(exc) from exc


@router.post("/runs/{run_id}/steer")
async def steer_hermes_run(
    run_id: str,
    payload: HermesSteerRequest,
    _principal: AuthPrincipal = Depends(require_operator),
    _rate: None = Depends(enforce_jarvis_rate_limit),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    client = _require_hermes(settings)
    try:
        return await client.steer_run(run_id, message=payload.message)
    except HermesError as exc:
        raise _translate_hermes_error(exc) from exc


@router.post("/runs/{run_id}/stop")
async def stop_hermes_run(
    run_id: str,
    _principal: AuthPrincipal = Depends(require_operator),
    _rate: None = Depends(enforce_jarvis_rate_limit),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    client = _require_hermes(settings)
    try:
        res = await client.stop_run(run_id)
        get_event_hub().set_orb_state(AssistantOrbState.INTERRUPTED, detail=f"hermes · stopped {run_id}")
        return res
    except HermesError as exc:
        raise _translate_hermes_error(exc) from exc
