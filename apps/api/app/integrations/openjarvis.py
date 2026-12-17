"""Dedicated backend adapters for OpenJarvis and read-only Ollama metadata.

Architecture invariants:
- The browser never talks directly to OpenJarvis (:8000) or Ollama (:11434).
- All inference flows DevOS -> OpenJarvis -> Ollama.
- OllamaHealthClient is strictly read-only (/api/tags, /api/ps); it never exposes
  generation endpoints so DevOS cannot bypass OpenJarvis.
- Secrets (OPENJARVIS_API_KEY) are never logged or included in exception text.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.schemas.jarvis_platform import (
    OllamaModelInfo,
    OpenJarvisAgent,
    OpenJarvisModel,
    OpenJarvisTrace,
)


class OpenJarvisError(RuntimeError):
    """Base error raised when communicating with OpenJarvis."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class OpenJarvisUnavailableError(OpenJarvisError):
    """Raised when OpenJarvis cannot be reached or times out."""


class OpenJarvisAuthError(OpenJarvisError):
    """Raised when OpenJarvis rejects authentication (401/403)."""


# Shared pooled httpx clients initialized/closed by FastAPI lifespan (P1-4).
_shared_clients: dict[str, httpx.AsyncClient] = {}


async def close_shared_http_clients() -> None:
    """Close and clear all shared pooled httpx.AsyncClient instances."""
    clients = list(_shared_clients.values())
    _shared_clients.clear()
    for client in clients:
        try:
            await client.aclose()
        except RuntimeError as exc:
            if "Event loop is closed" not in str(exc):
                raise


def _get_or_create_shared_client(base_url: str, *, timeout: float) -> httpx.AsyncClient:
    key = base_url.rstrip("/")
    client = _shared_clients.get(key)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            base_url=key,
            timeout=httpx.Timeout(timeout),
        )
        _shared_clients[key] = client
    return client


class OpenJarvisClient:
    """Async HTTP client wrapping the OpenJarvis FastAPI server contract."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None = None,
        timeout_seconds: float = 120.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.strip().rstrip("/")
        self._api_key = api_key.strip() if api_key else ""
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    @classmethod
    def from_settings(
        cls,
        settings: Settings | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> OpenJarvisClient:
        cfg = settings or get_settings()
        return cls(
            base_url=cfg.openjarvis_base_url,
            api_key=cfg.openjarvis_api_key,
            timeout_seconds=float(cfg.openjarvis_timeout_seconds),
            transport=transport,
        )

    def _headers(self, *, accept_sse: bool = False) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        if accept_sse:
            headers["Accept"] = "text/event-stream"
        return headers

    @asynccontextmanager
    async def _borrow_client(self, *, timeout: float | None = None) -> AsyncIterator[httpx.AsyncClient]:
        eff_timeout = timeout if timeout is not None else self.timeout_seconds
        if self._transport is not None:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(eff_timeout),
                transport=self._transport,
            ) as ephemeral:
                yield ephemeral
            return
        yield _get_or_create_shared_client(self.base_url, timeout=self.timeout_seconds)

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Any:
        req_timeout = httpx.Timeout(timeout if timeout is not None else self.timeout_seconds)
        try:
            async with self._borrow_client(timeout=timeout) as client:
                response = await client.request(
                    method,
                    path,
                    headers=self._headers(),
                    json=json_body,
                    params=params,
                    timeout=req_timeout,
                )
        except httpx.TimeoutException as exc:
            raise OpenJarvisUnavailableError(
                f"OpenJarvis request timed out for {method} {path}"
            ) from exc
        except httpx.HTTPError as exc:
            raise OpenJarvisUnavailableError(
                f"OpenJarvis unreachable at {self.base_url}: {exc.__class__.__name__}"
            ) from exc

        if response.status_code in (401, 403):
            raise OpenJarvisAuthError(
                f"OpenJarvis authentication failed ({response.status_code}) for {path}",
                status_code=response.status_code,
            )
        if response.status_code >= 400:
            detail = response.text[:300].strip()
            raise OpenJarvisError(
                f"OpenJarvis error {response.status_code} on {method} {path}: {detail}",
                status_code=response.status_code,
            )
        if not response.content:
            return {}
        return response.json()

    async def health(self, *, timeout: float = 5.0) -> tuple[dict[str, Any], float]:
        """Probe GET /health and return (payload, latency_ms)."""
        started = time.perf_counter()
        data = await self._request_json("GET", "/health", timeout=timeout)
        latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return (data if isinstance(data, dict) else {"raw": data}), latency_ms

    async def info(self, *, timeout: float = 5.0) -> dict[str, Any]:
        data = await self._request_json("GET", "/v1/info", timeout=timeout)
        return data if isinstance(data, dict) else {"raw": data}

    async def list_models(self, *, timeout: float = 10.0) -> list[OpenJarvisModel]:
        data = await self._request_json("GET", "/v1/models", timeout=timeout)
        items = data.get("data", []) if isinstance(data, dict) else data
        models: list[OpenJarvisModel] = []
        if isinstance(items, list):
            for entry in items:
                if isinstance(entry, dict) and entry.get("id"):
                    models.append(
                        OpenJarvisModel(
                            id=str(entry["id"]),
                            object=str(entry.get("object", "model")),
                            owned_by=entry.get("owned_by"),
                            raw=entry,
                        )
                    )
                elif isinstance(entry, str) and entry.strip():
                    models.append(OpenJarvisModel(id=entry.strip()))
        return models

    async def chat_completions(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 1024,
        tools: list[dict[str, Any]] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if tools is not None:
            payload["tools"] = tools
        if extra:
            payload.update(extra)
        data = await self._request_json("POST", "/v1/chat/completions", json_body=payload)
        if not isinstance(data, dict):
            raise OpenJarvisError("Unexpected non-object response from /v1/chat/completions")
        return data

    async def chat_completions_stream(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int = 1024,
        tools: list[dict[str, Any]] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Stream parsed SSE JSON chunks from POST /v1/chat/completions.

        Closing the async generator or cancelling the task closes the HTTP stream.
        """
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if tools is not None:
            payload["tools"] = tools
        if extra:
            payload.update(extra)

        try:
            async with self._borrow_client() as client, client.stream(
                "POST",
                "/v1/chat/completions",
                headers=self._headers(accept_sse=True),
                json=payload,
                timeout=httpx.Timeout(self.timeout_seconds),
            ) as response:
                if response.status_code in (401, 403):
                    raise OpenJarvisAuthError(
                        f"OpenJarvis authentication failed ({response.status_code}) on stream",
                        status_code=response.status_code,
                    )
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", errors="replace")[:300]
                    raise OpenJarvisError(
                        f"OpenJarvis stream error {response.status_code}: {body}",
                        status_code=response.status_code,
                    )
                async for raw_line in response.aiter_lines():
                    line = raw_line.strip()
                    if not line or line.startswith(":"):
                        continue
                    if line.startswith("data:"):
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            return
                        try:
                            chunk = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(chunk, dict):
                            yield chunk
        except asyncio.CancelledError:
            raise
        except httpx.TimeoutException as exc:
            raise OpenJarvisUnavailableError("OpenJarvis streaming request timed out") from exc
        except httpx.HTTPError as exc:
            raise OpenJarvisUnavailableError(
                f"OpenJarvis stream interrupted: {exc.__class__.__name__}"
            ) from exc

    async def list_agents(self, *, timeout: float = 10.0) -> list[OpenJarvisAgent]:
        data = await self._request_json("GET", "/v1/agents", timeout=timeout)
        items = data.get("agents", data.get("data", [])) if isinstance(data, dict) else data
        agents: list[OpenJarvisAgent] = []
        if isinstance(items, list):
            for entry in items:
                if not isinstance(entry, dict):
                    continue
                aid = str(entry.get("id") or entry.get("agent_id") or entry.get("name") or "")
                if not aid:
                    continue
                agents.append(
                    OpenJarvisAgent(
                        id=aid,
                        name=str(entry.get("name") or aid),
                        status=str(entry.get("status") or "idle"),
                        agent_type=entry.get("agent_type") or entry.get("type"),
                        model=entry.get("model"),
                        description=entry.get("description"),
                        tools=[str(t) for t in (entry.get("tools") or [])],
                        metadata={
                            k: v
                            for k, v in entry.items()
                            if k
                            not in {"id", "agent_id", "name", "status", "agent_type", "type", "model", "description", "tools"}
                        },
                    )
                )
        return agents

    async def list_tools(self, *, timeout: float = 10.0) -> list[dict[str, Any]]:
        data = await self._request_json("GET", "/v1/tools", timeout=timeout)
        items = data.get("tools", data.get("data", [])) if isinstance(data, dict) else data
        return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []

    async def list_traces(self, *, limit: int = 20, timeout: float = 10.0) -> list[OpenJarvisTrace]:
        data = await self._request_json(
            "GET", "/v1/traces", params={"limit": limit}, timeout=timeout
        )
        items = data.get("traces", data.get("data", [])) if isinstance(data, dict) else data
        traces: list[OpenJarvisTrace] = []
        if isinstance(items, list):
            for entry in items:
                if not isinstance(entry, dict):
                    continue
                tid = str(entry.get("trace_id") or entry.get("id") or "")
                if not tid:
                    continue
                traces.append(
                    OpenJarvisTrace(
                        trace_id=tid,
                        agent_id=entry.get("agent_id"),
                        status=str(entry.get("status") or "unknown"),
                        model=entry.get("model"),
                        started_at=entry.get("started_at") or entry.get("created_at"),
                        duration_ms=entry.get("duration_ms"),
                        steps=entry.get("steps") if isinstance(entry.get("steps"), list) else [],
                        metadata=entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {},
                    )
                )
        return traces

    async def get_trace(self, trace_id: str, *, timeout: float = 10.0) -> dict[str, Any]:
        data = await self._request_json("GET", f"/v1/traces/{trace_id}", timeout=timeout)
        return data if isinstance(data, dict) else {"raw": data}

    async def telemetry_stats(self, *, timeout: float = 5.0) -> dict[str, Any]:
        data = await self._request_json("GET", "/v1/telemetry/stats", timeout=timeout)
        return data if isinstance(data, dict) else {"raw": data}

    async def telemetry_energy(self, *, timeout: float = 5.0) -> dict[str, Any]:
        data = await self._request_json("GET", "/v1/telemetry/energy", timeout=timeout)
        return data if isinstance(data, dict) else {"raw": data}

    async def send_agent_message(
        self,
        agent_id: str,
        *,
        message: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"message": message}
        if metadata:
            body["metadata"] = metadata
        data = await self._request_json("POST", f"/v1/agents/{agent_id}/message", json_body=body)
        return data if isinstance(data, dict) else {"raw": data}


class OllamaHealthClient:
    """Strictly read-only metadata client for the shared Ollama daemon.

    Does NOT expose generate/chat endpoints — inference must pass through OpenJarvis.
    """

    def __init__(
        self,
        *,
        host: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        raw = host.strip().rstrip("/")
        self.host = raw if "://" in raw else f"http://{raw or '127.0.0.1:11434'}"
        self.timeout_seconds = timeout_seconds
        self._transport = transport

    @classmethod
    def from_settings(
        cls,
        settings: Settings | None = None,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> OllamaHealthClient:
        cfg = settings or get_settings()
        return cls(host=cfg.normalized_ollama_host, transport=transport)

    @asynccontextmanager
    async def _borrow_client(self) -> AsyncIterator[httpx.AsyncClient]:
        if self._transport is not None:
            async with httpx.AsyncClient(
                base_url=self.host,
                timeout=httpx.Timeout(self.timeout_seconds),
                transport=self._transport,
            ) as ephemeral:
                yield ephemeral
            return
        yield _get_or_create_shared_client(self.host, timeout=self.timeout_seconds)

    async def _get(self, path: str) -> dict[str, Any]:
        async with self._borrow_client() as client:
            response = await client.get(path, timeout=httpx.Timeout(self.timeout_seconds))
            response.raise_for_status()
            payload = response.json()
            return payload if isinstance(payload, dict) else {}

    async def list_tags(self) -> list[OllamaModelInfo]:
        data = await self._get("/api/tags")
        out: list[OllamaModelInfo] = []
        for entry in data.get("models", []) or []:
            if not isinstance(entry, dict) or not entry.get("name"):
                continue
            details = entry.get("details") if isinstance(entry.get("details"), dict) else {}
            out.append(
                OllamaModelInfo(
                    name=str(entry["name"]),
                    size_bytes=entry.get("size"),
                    digest=entry.get("digest"),
                    modified_at=entry.get("modified_at"),
                    family=details.get("family"),
                    parameter_size=details.get("parameter_size"),
                    quantization_level=details.get("quantization_level"),
                    running=False,
                )
            )
        return out

    async def list_running(self) -> list[str]:
        data = await self._get("/api/ps")
        names: list[str] = []
        for entry in data.get("models", []) or []:
            if isinstance(entry, dict) and entry.get("name"):
                names.append(str(entry["name"]))
        return names

    async def get_model_context_window(self, name: str) -> int | None:
        """Read-only metadata probe (POST /api/show) returning model context length if exposed."""
        try:
            async with self._borrow_client() as client:
                response = await client.post(
                    "/api/show",
                    json={"name": name},
                    timeout=httpx.Timeout(self.timeout_seconds),
                )
                if response.status_code >= 400:
                    return None
                payload = response.json()
        except Exception:  # noqa: BLE001
            return None
        if not isinstance(payload, dict):
            return None
        model_info = payload.get("model_info")
        if isinstance(model_info, dict):
            for key, val in model_info.items():
                if key.endswith(".context_length") and isinstance(val, int) and val > 0:
                    return val
        return None
