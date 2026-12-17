"""OpenAI-compatible gateway shim for desktop voice adapters (e.g. isair/jarvis).

Enforces the architecture invariant:
    Voice adapter -> DevOS (/api/v1/compat/v1) -> OpenJarvis -> Ollama

Never lets external/voice clients bypass DevOS auth or ModelRouter.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import LLMMessage
from app.ai.router import ModelRouter, get_model_router
from app.core.auth import AuthPrincipal, get_current_principal
from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.jarvis_platform import RoutingTier
from app.services.complexity import classify_complexity
from app.services.model_routing import discover_models, resolve_tier_model

router = APIRouter(prefix="/compat/v1", tags=["openai-compat"])


class CompatMessage(BaseModel):
    role: str
    content: str = ""
    name: str | None = None


class CompatChatRequest(BaseModel):
    model: str = "devos-assistant"
    messages: list[CompatMessage] = Field(default_factory=list)
    temperature: float = 0.2
    max_tokens: int | None = None
    stream: bool = False
    tools: list[dict[str, Any]] | None = None


@router.get("/models")
async def compat_list_models(
    _principal: AuthPrincipal = Depends(get_current_principal),
) -> dict[str, Any]:
    now = int(time.time())
    data: list[dict[str, Any]] = [
        {"id": "devos-assistant", "object": "model", "created": now, "owned_by": "devos"}
    ]
    catalog = await discover_models()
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
) -> tuple[str | None, str | None]:
    settings = router_impl.settings
    if settings.openjarvis_configured:
        chosen = requested_model.strip()
        if chosen in ("", "devos-assistant", "auto"):
            chosen = (
                resolve_tier_model(tier, [], settings=settings)
                or settings.openjarvis_default_model.strip()
            )
        return "openjarvis", (chosen or None)
    if router_impl.configured_providers():
        return None, (None if requested_model in ("", "devos-assistant", "auto") else requested_model)
    return None, None


@router.post("/chat/completions")
async def compat_chat_completions(
    payload: CompatChatRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    principal: AuthPrincipal = Depends(get_current_principal),
    model_router: ModelRouter = Depends(get_model_router),
) -> Any:
    if not payload.messages:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="messages must contain at least one entry",
        )

    settings = get_settings()
    if not model_router.configured_providers():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No AI provider is configured in DevOS. Enable OpenJarvis or set an API key.",
        )

    last_user = next((m.content for m in reversed(payload.messages) if m.role == "user"), "")
    ctx_chars = sum(len(m.content) for m in payload.messages[:-1])
    decision = classify_complexity(
        last_user,
        context_chars=ctx_chars,
        message_count=len(payload.messages),
        requires_tools=bool(payload.tools),
        tool_count=len(payload.tools or []),
        is_voice=True,
    )
    provider_name, chosen_model = _select_provider_and_model(
        model_router, payload.model, decision.tier
    )
    llm_messages = [LLMMessage(role=m.role, content=m.content) for m in payload.messages]
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    created = int(time.time())
    use_db = db if settings.ai_budget_enforcement else None

    if payload.stream:
        async def event_stream() -> AsyncIterator[str]:
            try:
                async for delta in model_router.complete_stream(
                    llm_messages,
                    provider=provider_name,
                    model=chosen_model,
                    tier=decision.registry_tier,
                    db=use_db,
                    user_id=principal.user_id,
                    max_output_tokens=payload.max_tokens,
                    enforce_budget=settings.ai_budget_enforcement,
                ):
                    if await request.is_disconnected():
                        return
                    chunk = {
                        "id": completion_id,
                        "object": "chat.completion.chunk",
                        "created": created,
                        "model": chosen_model or payload.model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"role": "assistant", "content": delta},
                                "finish_reason": None,
                            }
                        ],
                    }
                    yield f"data: {json.dumps(chunk)}\n\n"
                done_chunk = {
                    "id": completion_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": chosen_model or payload.model,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                }
                yield f"data: {json.dumps(done_chunk)}\n\n"
                yield "data: [DONE]\n\n"
            except asyncio.CancelledError:
                return
            except Exception as exc:  # noqa: BLE001
                err = {"error": {"message": str(exc), "type": "server_error"}}
                yield f"data: {json.dumps(err)}\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    try:
        resp = await model_router.complete(
            llm_messages,
            provider=provider_name,
            model=chosen_model,
            tier=decision.registry_tier,
            db=use_db,
            user_id=principal.user_id,
            max_output_tokens=payload.max_tokens,
            enforce_budget=settings.ai_budget_enforcement,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Upstream inference failed: {exc}",
        ) from exc

    return {
        "id": completion_id,
        "object": "chat.completion",
        "created": created,
        "model": resp.model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": resp.content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": resp.usage.tokens_in,
            "completion_tokens": resp.usage.tokens_out,
            "total_tokens": resp.usage.tokens_in + resp.usage.tokens_out,
        },
        "complexity": {
            "score": decision.score,
            "tier": decision.tier.value,
            "rationale": decision.rationale,
        },
    }
