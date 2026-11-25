"""Agent runtime — invoke specialist agents with structured LLM outputs.

Phase 2 agents produce analysis / plans / proposed change manifests.
They do not write repository files (execution interface reserved for later phases).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import LLMMessage
from app.ai.router import ModelRouter, get_model_router
from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.agent_run import AgentRun
from app.models.enums import AgentEventType, AgentRunStatus, TaskStatus
from app.models.task import Task
from app.models.usage import UsageEvent
from app.schemas.execution import AgentResult
from app.services import events as event_service
from app.services import leases as lease_service
from app.services.agents import get_agent
from app.services.leases import LeaseConflictError

logger = get_logger("devos.agents")


class AgentRuntimeError(Exception):
    pass


class AgentRuntime:
    def __init__(self, router: ModelRouter | None = None):
        self.router = router or get_model_router()
        self.settings = get_settings()

    async def execute_task(
        self,
        db: AsyncSession,
        *,
        task: Task,
        session_id: UUID,
        worker_id: str,
    ) -> AgentRun:
        agent_def = get_agent(task.assigned_agent or "")
        if agent_def is None:
            raise AgentRuntimeError(f"Unknown agent '{task.assigned_agent}'")

        if not self.router.status().any_configured:
            raise AgentRuntimeError(
                "No AI provider configured. Set OPENAI_API_KEY or ANTHROPIC_API_KEY."
            )

        run = AgentRun(
            task_id=task.id,
            execution_session_id=session_id,
            agent_type=agent_def.id,
            status=AgentRunStatus.RUNNING.value,
            attempt=task.retry_count + 1,
            worker_id=worker_id,
            input_payload={
                "title": task.title,
                "description": task.description,
                "extra_data": task.extra_data or {},
            },
            started_at=datetime.now(UTC),
        )
        db.add(run)
        task.status = TaskStatus.RUNNING.value
        if task.started_at is None:
            task.started_at = datetime.now(UTC)
        await db.flush()

        await event_service.emit_event(
            db,
            session_id=session_id,
            event_type=AgentEventType.AGENT_ASSIGNED,
            message=f"Assigned {agent_def.name} to '{task.title}'",
            task_id=task.id,
            agent_run_id=run.id,
            payload={"agent": agent_def.id},
        )
        await event_service.emit_event(
            db,
            session_id=session_id,
            event_type=AgentEventType.AGENT_STARTED,
            message=f"{agent_def.name} started",
            task_id=task.id,
            agent_run_id=run.id,
        )

        files_read = list((task.extra_data or {}).get("files_read") or [])
        files_write = list((task.extra_data or {}).get("files_write") or [])

        # Phase 2: declare leases for coordination, but never write files.
        try:
            if files_read or files_write:
                await lease_service.acquire_leases(
                    db,
                    session_id=session_id,
                    task_id=task.id,
                    agent_run_id=run.id,
                    holder_agent=agent_def.id,
                    read_paths=files_read,
                    write_paths=files_write if agent_def.can_modify_files else [],
                )
                await event_service.emit_event(
                    db,
                    session_id=session_id,
                    event_type=AgentEventType.LEASE_ACQUIRED,
                    message="File leases acquired",
                    task_id=task.id,
                    agent_run_id=run.id,
                    payload={"read": files_read, "write": files_write if agent_def.can_modify_files else []},
                )
        except LeaseConflictError as exc:
            run.status = AgentRunStatus.FAILED.value
            run.error = str(exc)
            run.completed_at = datetime.now(UTC)
            task.status = TaskStatus.FAILED.value
            task.last_error = str(exc)
            task.completed_at = datetime.now(UTC)
            await event_service.emit_event(
                db,
                session_id=session_id,
                event_type=AgentEventType.LEASE_CONFLICT,
                message=str(exc),
                task_id=task.id,
                agent_run_id=run.id,
                payload={"path": exc.path, "holder": exc.holder},
            )
            await db.flush()
            raise

        try:
            await event_service.emit_event(
                db,
                session_id=session_id,
                event_type=AgentEventType.AGENT_PROGRESS,
                message="Invoking model for structured analysis",
                task_id=task.id,
                agent_run_id=run.id,
            )
            result, usage_meta = await self._invoke_agent(agent_def.id, task)
            run.output_payload = result.model_dump()
            run.model = usage_meta.get("model")
            run.tokens_in = int(usage_meta.get("tokens_in", 0))
            run.tokens_out = int(usage_meta.get("tokens_out", 0))
            run.cost_usd = Decimal(str(usage_meta.get("cost_usd", 0)))
            if run.tokens_in or run.tokens_out:
                db.add(
                    UsageEvent(
                        provider=usage_meta.get("provider", "unknown"),
                        model=run.model or "unknown",
                        tokens_in=run.tokens_in,
                        tokens_out=run.tokens_out,
                        cost_usd=run.cost_usd,
                        task_id=task.id,
                    )
                )

            if result.blocked:
                raise AgentRuntimeError(result.block_reason or "Agent reported blocked")

            run.status = AgentRunStatus.COMPLETED.value
            run.completed_at = datetime.now(UTC)
            task.status = TaskStatus.COMPLETED.value
            task.completed_at = datetime.now(UTC)
            task.last_error = None
            await event_service.emit_event(
                db,
                session_id=session_id,
                event_type=AgentEventType.AGENT_COMPLETED,
                message=result.summary,
                task_id=task.id,
                agent_run_id=run.id,
                payload=result.model_dump(),
            )
        except Exception as exc:  # noqa: BLE001 — persist failure path
            logger.exception("agent_failed", task_id=str(task.id), agent=agent_def.id)
            run.status = AgentRunStatus.FAILED.value
            run.error = str(exc)[:4000]
            run.completed_at = datetime.now(UTC)
            task.last_error = str(exc)[:4000]
            task.retry_count += 1
            if task.retry_count <= task.max_retries:
                task.status = TaskStatus.PENDING.value
                task.completed_at = None
                await event_service.emit_event(
                    db,
                    session_id=session_id,
                    event_type=AgentEventType.RETRY_SCHEDULED,
                    message=f"Retry {task.retry_count}/{task.max_retries}: {exc}",
                    task_id=task.id,
                    agent_run_id=run.id,
                )
            else:
                task.status = TaskStatus.FAILED.value
                task.completed_at = datetime.now(UTC)
                await event_service.emit_event(
                    db,
                    session_id=session_id,
                    event_type=AgentEventType.AGENT_FAILED,
                    message=str(exc),
                    task_id=task.id,
                    agent_run_id=run.id,
                )
            raise
        finally:
            released = await lease_service.release_leases(db, agent_run_id=run.id)
            if released:
                await event_service.emit_event(
                    db,
                    session_id=session_id,
                    event_type=AgentEventType.LEASE_RELEASED,
                    message=f"Released {released} file lease(s)",
                    task_id=task.id,
                    agent_run_id=run.id,
                )
            await db.flush()

        return run

    async def _invoke_agent(self, agent_id: str, task: Task) -> tuple[AgentResult, dict[str, Any]]:
        agent = get_agent(agent_id)
        assert agent is not None
        status = self.router.status()
        provider_name = next((p.provider for p in status.providers if p.configured), None)
        if provider_name is None:
            raise AgentRuntimeError(
                "No AI provider configured. Set OPENAI_API_KEY or ANTHROPIC_API_KEY."
            )
        system = (
            f"You are the DevOS {agent.name}. Role: {agent.role}. "
            f"Responsibilities: {'; '.join(agent.responsibilities)}. "
            "Return ONLY valid JSON matching this schema: "
            '{"summary": str, "findings": [str], "recommendations": [str], '
            '"proposed_changes": [{"path": str, "action": str, "rationale": str}], '
            '"files_considered": [str], "confidence": float, "blocked": bool, "block_reason": str|null}. '
            "Do not claim that files were modified. Propose changes only. "
            f"Failure handling: {agent.failure_handling}"
        )
        user = (
            f"Task title: {task.title}\n"
            f"Description: {task.description or ''}\n"
            f"Context: {json.dumps(task.extra_data or {}, ensure_ascii=True)}\n"
            "Produce a thorough specialist analysis for this task."
        )
        response = await self.router.complete(
            [LLMMessage(role="system", content=system), LLMMessage(role="user", content=user)],
            provider=provider_name,
        )
        content = response.content.strip()
        if content.startswith("```"):
            content = content.strip("`")
            if content.startswith("json"):
                content = content[4:].strip()
        try:
            data = json.loads(content)
            result = AgentResult.model_validate(data)
        except Exception as exc:
            # Soft-fallback: wrap raw text
            result = AgentResult(
                summary=content[:2000] or "Agent returned unparseable output",
                findings=["Model output was not valid JSON; stored as summary."],
                confidence=0.3,
            )
            logger.warning("agent_json_parse_fallback", error=str(exc))

        # Safety: strip any implication of completed file writes
        if agent.can_modify_files and result.proposed_changes:
            result.recommendations = list(result.recommendations) + [
                "Proposed changes are advisory only; repository writes are disabled in Phase 2."
            ]

        return result, {
            "model": response.model,
            "provider": response.provider,
            "tokens_in": response.usage.tokens_in,
            "tokens_out": response.usage.tokens_out,
            "cost_usd": response.usage.cost_usd,
        }
