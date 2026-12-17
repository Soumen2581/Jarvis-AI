"""OpenAI-compatible gateway shim for desktop voice adapters (e.g. isair/jarvis).

Enforces the architecture invariant (D4 / D14 / P0-3):
    Voice adapter -> DevOS (/api/v1/compat/v1) -> AssistantService -> OpenJarvis -> Ollama

Never lets external/voice clients bypass DevOS auth, conversation persistence,
ContextAssembler, or ModelRouter.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.router import ModelRouter, get_model_router
from app.core.auth import AuthPrincipal, get_current_principal
from app.core.logging import get_logger
from app.core.rate_limit import enforce_jarvis_rate_limit
from app.db.session import get_db
from app.schemas.jarvis_platform import RoutingTier
from app.services.assistant import (
    AssistantForbidden,
    AssistantNotFound,
    AssistantService,
    AssistantValidationError,
    get_assistant_service,
)
from app.services.complexity import classify_complexity
from app.services.model_routing import DiscoveredModel, discover_models, resolve_tier_model
from app.services.realtime_hub import get_event_hub

router = APIRouter(prefix="/compat/v1", tags=["openai-compat"])
logger = get_logger("devos.compat")

_MAX_MESSAGES = 64
_MAX_MESSAGE_CHARS = 16_000
_SAFE_UPSTREAM_ERROR = "Upstream inference failed. Check DevOS API logs."


class CompatMessage(BaseModel):
    role: str
    content: str = Field(default="", max_length=_MAX_MESSAGE_CHARS)
    name: str | None = Field(default=None, max_length=128)


class CompatChatRequest(BaseModel):
    model: str = Field(default="devos-assistant", max_length=128)
    messages: list[CompatMessage] = Field(
        default_factory=list,
        min_length=1,
        max_length=_MAX_MESSAGES,
    )
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=32_768)
    stream: bool = False
    tools: list[dict[str, Any]] | None = None
    conversation_id: UUID | None = None


def get_compat_assistant_service(
    db: AsyncSession = Depends(get_db),
) -> AssistantService:
    """Dependency hook allowing unit tests to inject a mock AssistantService."""
    return get_assistant_service(db)


@router.get("/models")
async def compat_list_models(
    _principal: AuthPrincipal = Depends(get_current_principal),
    model_router: ModelRouter = Depends(get_model_router),
) -> dict[str, Any]:
    now = int(time.time())
    data: list[dict[str, Any]] = [
        {"id": "devos-assistant", "object": "model", "created": now, "owned_by": "devos"}
    ]
    catalog = await discover_models(registry=model_router.registry)
    for m in catalog.models:
        if m.id != "devos-assistant":
            data.append(
                {
                    "id": m.id,
                    "object": "model",
                    "created": now,
                    "owned_by": m.owned_by or "openjarvis",
                }
            )
    return {"object": "list", "data": data}


def _select_provider_and_model(
    router_impl: ModelRouter,
    requested_model: str,
    tier: RoutingTier,
    *,
    models: list[DiscoveredModel] | None = None,
    active_model: str | None = None,
) -> tuple[str | None, str | None]:
    settings = router_impl.settings
    if settings.openjarvis_configured:
        chosen = requested_model.strip()
        if chosen in ("", "devos-assistant", "auto"):
            chosen = (
                resolve_tier_model(
                    tier,
                    list(models or []),
                    settings=settings,
                    active_model=active_model,
                )
                or settings.openjarvis_default_model.strip()
            )
        return "openjarvis", (chosen or None)
    if router_impl.configured_providers():
        return None, (
            None if requested_model in ("", "devos-assistant", "auto") else requested_model
        )
    return None, None


async def _resolve_conversation_id(
    assistant_service: AssistantService,
    *,
    requested_id: UUID | None,
    principal: AuthPrincipal,
) -> UUID:
    if requested_id is not None:
        return requested_id
    existing = await assistant_service.list_conversations(
        user_id=principal.user_id,
        limit=10,
        auth_source=principal.auth_source,
    )
    for conv in existing:
        if getattr(conv, "channel", None) == "voice":
            return conv.id
    created = await assistant_service.create_conversation(
        user_id=principal.user_id,
        title="Voice Session",
        channel="voice",
    )
    return created.id


@router.post("/chat/completions")
async def compat_chat_completions(
    payload: CompatChatRequest,
    request: Request,
    principal: AuthPrincipal = Depends(get_current_principal),
    model_router: ModelRouter = Depends(get_model_router),
    assistant_service: AssistantService = Depends(get_compat_assistant_service),
    _rate: None = Depends(enforce_jarvis_rate_limit),
    x_conversation_id: UUID | None = Header(default=None, alias="X-DevOS-Conversation-Id"),
    x_client_request_id: str | None = Header(default=None, alias="X-Client-Request-Id"),
) -> Any:
    if not payload.messages:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="messages must contain at least one entry",
        )
    if payload.tools:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Tool-calling passthrough is not yet supported on /api/v1/compat/v1.",
        )

    last_user = next(
        (m.content.strip() for m in reversed(payload.messages) if m.role == "user"),
        "",
    )
    if not last_user:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="messages must include a non-empty user message",
        )

    if not model_router.configured_providers():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No AI provider is configured in DevOS. Enable OpenJarvis or set an API key.",
        )

    ctx_chars = sum(len(m.content) for m in payload.messages[:-1])
    decision = classify_complexity(
        last_user,
        context_chars=ctx_chars,
        message_count=len(payload.messages),
        requires_tools=False,
        tool_count=0,
        is_voice=True,
    )
    discovered_models: list[DiscoveredModel] = []
    active_model: str | None = None
    if model_router.settings.openjarvis_configured:
        try:
            catalog = await discover_models(
                settings=model_router.settings,
                registry=model_router.registry,
            )
            discovered_models = catalog.models
            active_model = catalog.active_model
        except Exception:  # noqa: BLE001
            discovered_models = []
    _provider_name, chosen_model = _select_provider_and_model(
        model_router,
        payload.model,
        decision.tier,
        models=discovered_models,
        active_model=active_model,
    )
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    created = int(time.time())
    display_model = chosen_model or payload.model

    try:
        conversation_id = await _resolve_conversation_id(
            assistant_service,
            requested_id=payload.conversation_id or x_conversation_id,
            principal=principal,
        )
    except (AssistantNotFound, AssistantForbidden) as exc:
        code = (
            status.HTTP_404_NOT_FOUND
            if isinstance(exc, AssistantNotFound)
            else status.HTTP_403_FORBIDDEN
        )
        raise HTTPException(status_code=code, detail=str(exc)) from exc

    if payload.stream:
        hub = get_event_hub()
        cancel_key = x_client_request_id or str(conversation_id)
        cancel_ev = hub.register_cancel_token(cancel_key)

        async def event_stream() -> AsyncIterator[str]:
            try:
                emitted_any = False
                async for item in assistant_service.stream_message(
                    conversation_id,
                    text=last_user,
                    user_id=principal.user_id,
                    auth_source=principal.auth_source,
                    client_request_id=x_client_request_id,
                    confirm_execution=False,
                    channel="voice",
                ):
                    if cancel_ev.is_set() or await request.is_disconnected():
                        return
                    ev_name = item.get("event")
                    ev_data = item.get("data") or {}
                    text_delta: str | None = None
                    if ev_name == "delta" or (ev_name == "message" and not emitted_any):
                        text_delta = str(ev_data.get("content") or "")
                    if text_delta:
                        emitted_any = True
                        chunk = {
                            "id": completion_id,
                            "object": "chat.completion.chunk",
                            "created": created,
                            "model": display_model,
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": {"role": "assistant", "content": text_delta},
                                    "finish_reason": None,
                                }
                            ],
                        }
                        yield f"data: {json.dumps(chunk)}\n\n"
                done_chunk = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": display_model,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                }
                yield f"data: {json.dumps(done_chunk)}\n\n"
                yield "data: [DONE]\n\n"
            except asyncio.CancelledError:
                return
            except Exception:
                logger.exception("compat_stream_failed", completion_id=completion_id)
                err = {"error": {"message": _SAFE_UPSTREAM_ERROR, "type": "server_error"}}
                yield f"data: {json.dumps(err)}\n\n"
            finally:
                hub.clear_cancel_token(cancel_key)

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    try:
        res = await assistant_service.post_message(
            conversation_id,
            text=last_user,
            user_id=principal.user_id,
            auth_source=principal.auth_source,
            client_request_id=x_client_request_id,
            confirm_execution=False,
            channel="voice",
        )
    except AssistantValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except AssistantForbidden as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except AssistantNotFound as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("compat_completion_failed", completion_id=completion_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=_SAFE_UPSTREAM_ERROR,
        ) from exc

    content = str(res.get("content") or "")
    usage_raw = res.get("usage") if isinstance(res.get("usage"), dict) else {}
    tokens_in = int(usage_raw.get("tokens_in") or usage_raw.get("prompt_tokens") or 0)
    tokens_out = int(usage_raw.get("tokens_out") or usage_raw.get("completion_tokens") or 0)

    return {
        "id": completion_id,
        "object": "chat.completion",
        "created": created,
        "model": str(res.get("model") or display_model),
        "conversation_id": str(res.get("conversation_id") or conversation_id),
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": tokens_in,
            "completion_tokens": tokens_out,
            "total_tokens": tokens_in + tokens_out,
        },
        "complexity": {
            "score": decision.score,
            "tier": decision.tier.value,
            "rationale": decision.rationale,
        },
    }
