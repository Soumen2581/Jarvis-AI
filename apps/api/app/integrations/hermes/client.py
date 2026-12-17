"""Async HTTP client for Nous Research Hermes Agent v1.0.6 API server.

Targets the official aiohttp API server (`gateway/platforms/api_server.py`,
default `http://127.0.0.1:8642`) authenticated with Bearer `API_SERVER_KEY`.
The browser never communicates with Hermes directly.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.integrations.hermes.exceptions import (
    HermesAuthError,
    HermesError,
    HermesTimeoutError,
    HermesUnavailableError,
)

_shared_hermes_clients: dict[tuple[str, int], tuple[asyncio.AbstractEventLoop | None, httpx.AsyncClient]] = {}


async def close_shared_hermes_clients() -> None:
    """Close and clear all shared pooled httpx.AsyncClient instances."""
    entries = list(_shared_hermes_clients.values())
    _shared_hermes_clients.clear()
    for loop, client in entries:
        if loop is not None and loop.is_closed():
            continue
        try:
            await client.aclose()
        except RuntimeError as exc:
            if "Event loop is closed" not in str(exc):
                raise


def _get_or_create_client(base_url: str, *, timeout: float) -> httpx.AsyncClient:
    normalized = base_url.rstrip("/")
    try:
        loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    key = (normalized, id(loop) if loop is not None else 0)
    entry = _shared_hermes_clients.get(key)
    if entry is None or entry[1].is_closed or (entry[0] is not None and entry[0].is_closed()):
        client = httpx.AsyncClient(
            base_url=normalized,
            timeout=httpx.Timeout(timeout, connect=10.0),
        )
        _shared_hermes_clients[key] = (loop, client)
        return client
    return entry[1]


def session_key_for_conversation(conversation_id: str | None) -> str | None:
    """Deterministic Hermes gateway session key derived from a DevOS conversation ID."""
    if not conversation_id:
        return None
    cleaned = conversation_id.strip()
    return f"devos-conv-{cleaned}" if cleaned else None


def check_hermes_completion_error(data: dict[str, Any]) -> str | None:
    """Detect upstream provider failures encoded inside an HTTP 200 Hermes completion payload."""
    hermes_meta = data.get("hermes")
    if isinstance(hermes_meta, dict) and hermes_meta.get("failed"):
        err = hermes_meta.get("error")
        if err:
            return str(err)
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict) and first.get("finish_reason") == "error":
            msg = first.get("message") or first.get("delta") or {}
            content = msg.get("content") if isinstance(msg, dict) else None
            return str(content or "Hermes provider reported finish_reason=error")
    return None


class HermesClient:
    """Adapter around Hermes Agent's official REST + SSE API server."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout_seconds: float = 180.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key.strip()
        self.timeout_seconds = timeout_seconds
        self._explicit_client = client

    @classmethod
    def from_settings(cls, settings: Settings | None = None) -> HermesClient:
        cfg = settings or get_settings()
        return cls(
            base_url=cfg.hermes_base_url,
            api_key=cfg.hermes_api_key or "",
            timeout_seconds=float(cfg.hermes_timeout_seconds),
        )

    def _client(self) -> httpx.AsyncClient:
        if self._explicit_client is not None:
            return self._explicit_client
        return _get_or_create_client(self.base_url, timeout=self.timeout_seconds)

    def _headers(
        self,
        *,
        session_key: str | None = None,
        idempotency_key: str | None = None,
        accept_sse: bool = False,
    ) -> dict[str, str]:
        headers: dict[str, str] = {
            "Accept": "text/event-stream" if accept_sse else "application/json",
            "Content-Type": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if session_key:
            headers["X-Hermes-Session-Key"] = session_key
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        session_key: str | None = None,
        idempotency_key: str | None = None,
        timeout: float | None = None,
    ) -> Any:
        try:
            resp = await self._client().request(
                method,
                path,
                headers=self._headers(session_key=session_key, idempotency_key=idempotency_key),
                json=json_body,
                timeout=timeout if timeout is not None else self.timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise HermesTimeoutError(f"Hermes request timed out: {method} {path}") from exc
        except httpx.HTTPError as exc:
            raise HermesUnavailableError(f"Hermes unreachable: {exc}") from exc

        if resp.status_code in {401, 403}:
            raise HermesAuthError(
                "Hermes rejected authentication (check HERMES_API_KEY / API_SERVER_KEY).",
                status_code=resp.status_code,
            )
        if resp.status_code >= 400:
            raise HermesError(
                f"Hermes error {resp.status_code}: {resp.text[:400]}",
                status_code=resp.status_code,
            )
        try:
            return resp.json()
        except ValueError as exc:
            raise HermesError("Hermes returned malformed JSON.") from exc

    # --- Discovery & health ---

    async def health(self) -> dict[str, Any]:
        return dict(await self._request_json("GET", "/health", timeout=5.0))

    async def health_detailed(self) -> dict[str, Any]:
        return dict(await self._request_json("GET", "/health/detailed", timeout=5.0))

    async def capabilities(self) -> dict[str, Any]:
        return dict(await self._request_json("GET", "/v1/capabilities", timeout=8.0))

    async def list_models(self) -> list[dict[str, Any]]:
        data = await self._request_json("GET", "/v1/models", timeout=8.0)
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            return list(data["data"])
        return []

    async def list_skills(self) -> list[dict[str, Any]]:
        data = await self._request_json("GET", "/v1/skills", timeout=10.0)
        if isinstance(data, list):
            return list(data)
        if isinstance(data, dict):
            for key in ("skills", "data"):
                if isinstance(data.get(key), list):
                    return list(data[key])
        return []

    async def list_toolsets(self) -> Any:
        return await self._request_json("GET", "/v1/toolsets", timeout=10.0)

    async def list_sessions(self) -> Any:
        return await self._request_json("GET", "/api/sessions", timeout=10.0)

    # --- OpenAI-compatible chat completions ---

    async def chat_completions(
        self,
        *,
        messages: list[dict[str, Any]],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        session_key: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"messages": messages, "stream": False}
        if model:
            body["model"] = model
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        data = dict(
            await self._request_json(
                "POST",
                "/v1/chat/completions",
                json_body=body,
                session_key=session_key,
            )
        )
        err = check_hermes_completion_error(data)
        if err:
            raise HermesError(err, status_code=502)
        return data

    async def chat_completions_stream(
        self,
        *,
        messages: list[dict[str, Any]],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        session_key: str | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        body: dict[str, Any] = {
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if model:
            body["model"] = model
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens is not None:
            body["max_tokens"] = max_tokens

        try:
            async with self._client().stream(
                "POST",
                "/v1/chat/completions",
                headers=self._headers(session_key=session_key, accept_sse=True),
                json=body,
                timeout=self.timeout_seconds,
            ) as resp:
                if resp.status_code in {401, 403}:
                    raise HermesAuthError("Hermes rejected streaming auth.", status_code=resp.status_code)
                if resp.status_code >= 400:
                    text = (await resp.aread()).decode("utf-8", errors="replace")
                    raise HermesError(
                        f"Hermes stream error {resp.status_code}: {text[:400]}",
                        status_code=resp.status_code,
                    )
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw or raw == "[DONE]":
                        break
                    try:
                        parsed = json.loads(raw)
                    except ValueError:
                        continue
                    if isinstance(parsed, dict):
                        yield parsed
        except httpx.TimeoutException as exc:
            raise HermesTimeoutError("Hermes chat stream timed out.") from exc
        except httpx.HTTPError as exc:
            raise HermesUnavailableError(f"Hermes stream failed: {exc}") from exc

    # --- Asynchronous Runs API ---

    async def create_run(
        self,
        *,
        user_input: str,
        model: str | None = None,
        session_id: str | None = None,
        session_key: str | None = None,
        instructions: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"input": user_input}
        if model:
            body["model"] = model
        if session_id:
            body["session_id"] = session_id
        if instructions:
            body["instructions"] = instructions
        return dict(
            await self._request_json(
                "POST",
                "/v1/runs",
                json_body=body,
                session_key=session_key,
                idempotency_key=idempotency_key,
            )
        )

    async def get_run(self, run_id: str) -> dict[str, Any]:
        return dict(await self._request_json("GET", f"/v1/runs/{run_id}", timeout=10.0))

    async def stream_run_events(
        self,
        run_id: str,
        *,
        last_event_id: str | None = None,
    ) -> AsyncIterator[tuple[str | None, dict[str, Any]]]:
        """Yield `(sse_event_name, parsed_data)` tuples from `GET /v1/runs/{run_id}/events`."""
        headers = self._headers(accept_sse=True)
        if last_event_id:
            headers["Last-Event-ID"] = last_event_id
        current_event: str | None = None
        try:
            async with self._client().stream(
                "GET",
                f"/v1/runs/{run_id}/events",
                headers=headers,
                timeout=None,
            ) as resp:
                if resp.status_code in {401, 403}:
                    raise HermesAuthError("Hermes rejected run-events auth.", status_code=resp.status_code)
                if resp.status_code >= 400:
                    text = (await resp.aread()).decode("utf-8", errors="replace")
                    raise HermesError(
                        f"Hermes run events error {resp.status_code}: {text[:400]}",
                        status_code=resp.status_code,
                    )
                async for line in resp.aiter_lines():
                    if not line:
                        current_event = None
                        continue
                    if line.startswith(":"):
                        continue
                    if line.startswith("event:"):
                        current_event = line[6:].strip() or None
                    elif line.startswith("data:"):
                        raw = line[5:].strip()
                        if not raw or raw == "[DONE]":
                            continue
                        try:
                            parsed = json.loads(raw)
                        except ValueError:
                            parsed = {"raw": raw}
                        if isinstance(parsed, dict):
                            yield current_event, parsed
        except httpx.TimeoutException as exc:
            raise HermesTimeoutError(f"Hermes run {run_id} event stream timed out.") from exc
        except httpx.HTTPError as exc:
            raise HermesUnavailableError(f"Hermes run {run_id} event stream failed: {exc}") from exc

    async def submit_approval(
        self,
        run_id: str,
        *,
        choice: str,
        request_id: str | None = None,
        resolve_all: bool = False,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"choice": choice}
        if request_id:
            body["request_id"] = request_id
        if resolve_all:
            body["resolve_all"] = True
        return dict(
            await self._request_json("POST", f"/v1/runs/{run_id}/approval", json_body=body, timeout=15.0)
        )

    async def steer_run(self, run_id: str, *, message: str) -> dict[str, Any]:
        return dict(
            await self._request_json(
                "POST",
                f"/v1/runs/{run_id}/steer",
                json_body={"message": message},
                timeout=15.0,
            )
        )

    async def stop_run(self, run_id: str) -> dict[str, Any]:
        return dict(await self._request_json("POST", f"/v1/runs/{run_id}/stop", timeout=15.0))
