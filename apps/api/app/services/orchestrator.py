"""AI Orchestrator — plan, validate, persist DAG, schedule ready tasks."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import LLMMessage
from app.ai.router import ModelRouter, get_model_router
from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.enums import (
    AgentEventType,
    ExecutionMode,
    ExecutionStatus,
    TaskStatus,
)
from app.models.execution import ExecutionSession
from app.models.project import Project
from app.models.task import Task
from app.models.task_dependency import TaskDependency
from app.schemas.execution import ExecutionCreate, ExecutionPlan
from app.services import events as event_service
from app.services import queue as queue_service
from app.services import review as review_service
from app.services.agents import get_agent, list_agents
from app.services.dag import (
    DAGValidationError,
    blocked_by_failed_deps,
    load_session_dag,
    ready_tasks,
    validate_agent_assignments,
    validate_plan_dag,
)
from app.services.worktrees import WorktreeError, get_worktree_manager

logger = get_logger("devos.orchestrator")


class OrchestratorError(Exception):
    pass


class AINotConfiguredError(OrchestratorError):
    pass


class Orchestrator:
    def __init__(self, router: ModelRouter | None = None):
        self.router = router or get_model_router()
        self.settings = get_settings()

    async def create_and_plan(
        self,
        db: AsyncSession,
        payload: ExecutionCreate,
    ) -> ExecutionSession:
        if not self.router.status().any_configured:
            raise AINotConfiguredError(
                "No AI provider configured. Set OPENAI_API_KEY (or ANTHROPIC_API_KEY) "
                "to generate execution plans. Project/task management still works without AI."
            )

        project = await db.get(Project, payload.project_id)
        if project is None:
            raise OrchestratorError("Project not found")

        from app.services.context_assembler import get_context_assembler

        assembled = await get_context_assembler(db).assemble(
            query=payload.request_text,
            project_id=project.id,
            conversation_history="",
            include_global_memory=True,
            include_project_intelligence=True,
            memory_limit=12,
            pi_limit=6,
        )
        memory_hits = [s for s in assembled.sources if s.kind == "memory"]

        session = ExecutionSession(
            project_id=project.id,
            request_text=payload.request_text,
            mode=payload.mode.value,
            status=ExecutionStatus.PLANNING.value,
            autonomy_level=project.autonomy_level,
            context_snapshot={
                "project": {
                    "name": project.name,
                    "description": project.description,
                    "git_url": project.git_url,
                    "local_path": project.local_path,
                    "default_branch": project.default_branch,
                    "autonomy_level": project.autonomy_level,
                },
                "assembled_context_chars": assembled.char_count,
                "memory_retrieval_mode": assembled.memory_retrieval_mode,
                "keyword_fallback": assembled.keyword_fallback,
                "context_sources": assembled.to_dict().get("sources"),
                "memory": [
                    {
                        "id": s.ref,
                        "category": (s.provenance or {}).get("category"),
                        "title": s.title,
                        "content": (s.content_preview or "")[:1000],
                        "source": (s.provenance or {}).get("source"),
                        "confidence": (s.provenance or {}).get("confidence"),
                        "score": s.score,
                        "provenance": s.provenance,
                        "scope": s.scope,
                    }
                    for s in memory_hits
                ],
                "memory_context": assembled.wrapped_context,
                "agents": [
                    {
                        "id": a.id,
                        "name": a.name,
                        "role": a.role,
                        "can_modify_files": a.can_modify_files,
                    }
                    for a in list_agents()
                ],
            },
            started_at=datetime.now(UTC),
        )
        db.add(session)
        await db.flush()

        await event_service.emit_event(
            db,
            session_id=session.id,
            event_type=AgentEventType.EXECUTION_STARTED,
            message="Execution planning started",
            payload={"mode": session.mode},
        )

        try:
            plan, usage = await self._generate_plan(db, session)
            validate_plan_dag(plan)
            validate_agent_assignments(plan, {a.id for a in list_agents()})
            # Phase 2 safety: strip write intents in plan_only; keep declarations otherwise
            if session.mode == ExecutionMode.PLAN_ONLY.value:
                for task in plan.tasks:
                    task.files_write = []

            session.plan_json = plan.model_dump()
            session.status = ExecutionStatus.AWAITING_APPROVAL.value
            # Usage is recorded by ModelRouter (budget-aware); keep meta on session context
            if usage:
                snap = dict(session.context_snapshot or {})
                snap["plan_usage"] = usage
                session.context_snapshot = snap
            await event_service.emit_event(
                db,
                session_id=session.id,
                event_type=AgentEventType.PLAN_GENERATED,
                message=plan.summary,
                payload=plan.model_dump(),
            )
            await db.flush()
            return session
        except Exception as exc:  # noqa: BLE001
            session.status = ExecutionStatus.FAILED.value
            session.error = str(exc)[:4000]
            session.completed_at = datetime.now(UTC)
            await event_service.emit_event(
                db,
                session_id=session.id,
                event_type=AgentEventType.EXECUTION_FAILED,
                message=f"Planning failed: {exc}",
            )
            await db.flush()
            raise

    async def _generate_plan(
        self, db: AsyncSession, session: ExecutionSession
    ) -> tuple[ExecutionPlan, dict[str, Any]]:
        from app.ai.registry import TaskClass

        agent_ids = ", ".join(a.id for a in list_agents())
        system = (
            "You are the DevOS Planning Agent. Produce a JSON execution plan for a software "
            "engineering request. Use ONLY these agent ids: "
            f"{agent_ids}. "
            "Return ONLY JSON with schema: "
            '{"summary": str, "assumptions": [str], "risks": [str], '
            '"tasks": [{"key": str, "title": str, "description": str, "agent": str, '
            '"depends_on": [str], "priority": "low|medium|high|critical", '
            '"files_read": [str], "files_write": [str], "rationale": str}]}. '
            "Task keys must be unique slug ids. Dependencies must form a DAG. "
            "Prefer analysis/research/architecture/planning/review agents when mode is analyze. "
            "Do not invent file paths outside the project. Keep 3-8 tasks."
        )
        user = json.dumps(
            {
                "request": session.request_text,
                "mode": session.mode,
                "context": session.context_snapshot,
            },
            ensure_ascii=True,
        )
        status = self.router.status()
        provider = next((p.provider for p in status.providers if p.configured), None)
        if provider is None:
            raise AINotConfiguredError(
                "No AI provider configured. Set OPENAI_API_KEY or ANTHROPIC_API_KEY."
            )
        task_class = (
            TaskClass.ARCHITECTURE
            if session.mode in {"analyze", "analyze_only"}
            else TaskClass.PLAN
        )
        response = await self.router.complete(
            [LLMMessage(role="system", content=system), LLMMessage(role="user", content=user)],
            provider=provider,
            model=None,
            task_class=task_class,
            db=db,
            project_id=session.project_id,
            execution_session_id=session.id,
            client_request_id=f"plan:{session.id}",
        )
        content = response.content.strip()
        if content.startswith("```"):
            content = content.strip("`")
            if content.startswith("json"):
                content = content[4:].strip()
        data = json.loads(content)
        plan = ExecutionPlan.model_validate(data)
        return plan, {
            "provider": response.provider,
            "model": response.model,
            "tokens_in": response.usage.tokens_in,
            "tokens_out": response.usage.tokens_out,
            "cost_usd": response.usage.cost_usd,
        }

    async def reject(self, db: AsyncSession, session: ExecutionSession) -> ExecutionSession:
        if session.status != ExecutionStatus.AWAITING_APPROVAL.value:
            raise OrchestratorError("Only plans awaiting approval can be rejected")
        session.status = ExecutionStatus.REJECTED.value
        session.completed_at = datetime.now(UTC)
        await event_service.emit_event(
            db,
            session_id=session.id,
            event_type=AgentEventType.PLAN_REJECTED,
            message="Plan rejected by user",
        )
        await db.flush()
        return session

    async def approve_and_start(
        self, db: AsyncSession, session: ExecutionSession
    ) -> ExecutionSession:
        if session.status != ExecutionStatus.AWAITING_APPROVAL.value:
            raise OrchestratorError("Execution is not awaiting approval")
        if not session.plan_json:
            raise OrchestratorError("No plan to approve")

        plan = ExecutionPlan.model_validate(session.plan_json)
        validate_plan_dag(plan)
        validate_agent_assignments(plan, {a.id for a in list_agents()})

        project = await db.get(Project, session.project_id)
        if project is None:
            raise OrchestratorError("Project not found")

        writes_enabled = session.mode == ExecutionMode.FULL.value
        worktree_path = None
        worktree_id = None

        if writes_enabled:
            if not project.local_path:
                raise OrchestratorError(
                    "FULL mode requires project.local_path pointing at a git repository"
                )
            try:
                wt = await get_worktree_manager(db).create_worktree(
                    project_id=project.id,
                    execution_session_id=session.id,
                    source_repo_path=project.local_path,
                    base_branch=project.default_branch or "main",
                )
            except WorktreeError as exc:
                raise OrchestratorError(f"Worktree creation failed: {exc}") from exc
            worktree_path = wt.path
            worktree_id = str(wt.id)
            await event_service.emit_event(
                db,
                session_id=session.id,
                event_type=AgentEventType.WORKTREE_CREATED,
                message=f"Isolated worktree ready on branch {wt.branch_name}",
                payload=wt.model_dump(mode="json"),
            )

        # Materialize DAG into tasks + dependencies
        key_to_task: dict[str, Task] = {}
        for spec in plan.tasks:
            if get_agent(spec.agent) is None:
                raise OrchestratorError(f"Unknown agent {spec.agent}")
            task = Task(
                project_id=session.project_id,
                execution_session_id=session.id,
                node_key=spec.key,
                title=spec.title,
                description=spec.description,
                assigned_agent=spec.agent,
                priority=spec.priority.value,
                status=TaskStatus.PENDING.value,
                max_retries=2,
                extra_data={
                    "files_read": spec.files_read,
                    "files_write": spec.files_write,
                    "rationale": spec.rationale,
                    "phase2_writes_disabled": not writes_enabled,
                    "writes_enabled": writes_enabled,
                    "worktree_path": worktree_path,
                    "worktree_id": worktree_id,
                },
            )
            db.add(task)
            await db.flush()
            key_to_task[spec.key] = task

        for spec in plan.tasks:
            for dep_key in spec.depends_on:
                db.add(
                    TaskDependency(
                        execution_session_id=session.id,
                        task_id=key_to_task[spec.key].id,
                        depends_on_task_id=key_to_task[dep_key].id,
                    )
                )

        session.status = ExecutionStatus.RUNNING.value
        session.approved_at = datetime.now(UTC)
        await db.flush()

        await event_service.emit_event(
            db,
            session_id=session.id,
            event_type=AgentEventType.PLAN_APPROVED,
            message="Plan approved; DAG materialized",
            payload={"writes_enabled": writes_enabled, "worktree_id": worktree_id},
        )
        await event_service.emit_event(
            db,
            session_id=session.id,
            event_type=AgentEventType.DAG_CREATED,
            message=f"Created {len(plan.tasks)} tasks",
            payload={"task_keys": [t.key for t in plan.tasks]},
        )

        await self.schedule_ready_tasks(db, session.id)
        return session

    async def schedule_ready_tasks(self, db: AsyncSession, session_id: UUID) -> list[Task]:
        session = await db.get(ExecutionSession, session_id)
        if session is None:
            return []
        if session.status in {
            ExecutionStatus.CANCELLED.value,
            ExecutionStatus.COMPLETED.value,
            ExecutionStatus.FAILED.value,
            ExecutionStatus.REJECTED.value,
            ExecutionStatus.ROLLED_BACK.value,
            ExecutionStatus.CHANGES_APPROVED.value,
            ExecutionStatus.AWAITING_CHANGE_REVIEW.value,
        }:
            return []

        snapshot = await load_session_dag(db, session_id)

        for blocked in blocked_by_failed_deps(snapshot):
            if blocked.status not in {
                TaskStatus.FAILED.value,
                TaskStatus.CANCELLED.value,
                TaskStatus.COMPLETED.value,
            }:
                blocked.status = TaskStatus.BLOCKED.value
                await event_service.emit_event(
                    db,
                    session_id=session_id,
                    event_type=AgentEventType.DEPENDENCY_UPDATED,
                    message=f"Task blocked by failed dependency: {blocked.title}",
                    task_id=blocked.id,
                )

        ready = ready_tasks(snapshot)
        scheduled: list[Task] = []
        for task in ready:
            task.status = TaskStatus.QUEUED.value
            job = await queue_service.enqueue_job(
                db,
                job_type=queue_service.JOB_RUN_AGENT_TASK,
                payload={
                    "execution_session_id": str(session_id),
                    "task_id": str(task.id),
                },
                idempotency_key=f"run:{session_id}:{task.id}:attempt:{task.retry_count}",
                execution_session_id=session_id,
                task_id=task.id,
            )
            await event_service.emit_event(
                db,
                session_id=session_id,
                event_type=AgentEventType.TASK_READY,
                message=f"Task ready: {task.title}",
                task_id=task.id,
                payload={"queued": job is not None},
            )
            if job is not None:
                await event_service.emit_event(
                    db,
                    session_id=session_id,
                    event_type=AgentEventType.TASK_QUEUED,
                    message=f"Queued job for {task.title}",
                    task_id=task.id,
                    payload={"job_id": str(job.id)},
                )
                scheduled.append(task)

        await db.flush()
        await self._maybe_complete_session(db, session_id)
        return scheduled

    async def _maybe_complete_session(self, db: AsyncSession, session_id: UUID) -> None:
        snapshot = await load_session_dag(db, session_id)
        if not snapshot.tasks:
            return
        statuses = {t.status for t in snapshot.tasks}
        terminal_ok = {TaskStatus.COMPLETED.value, TaskStatus.CANCELLED.value}
        if statuses <= terminal_ok and TaskStatus.COMPLETED.value in statuses:
            session = await db.get(ExecutionSession, session_id)
            if session and session.status == ExecutionStatus.RUNNING.value:
                # FULL mode with writes → change review gate before completion
                if session.mode == ExecutionMode.FULL.value:
                    try:
                        await review_service.start_review(db, execution_session_id=session_id)
                    except review_service.ReviewError:
                        session.status = ExecutionStatus.COMPLETED.value
                        session.completed_at = datetime.now(UTC)
                        await event_service.emit_event(
                            db,
                            session_id=session_id,
                            event_type=AgentEventType.EXECUTION_COMPLETED,
                            message="All tasks finished (no changeset for review)",
                        )
                else:
                    session.status = ExecutionStatus.COMPLETED.value
                    session.completed_at = datetime.now(UTC)
                    await event_service.emit_event(
                        db,
                        session_id=session_id,
                        event_type=AgentEventType.EXECUTION_COMPLETED,
                        message="All tasks finished",
                    )
                # Candidate memories from meaningful outcomes (require approval)
                try:
                    from app.services import memory as memory_service

                    plan_summary = None
                    if isinstance(session.plan_json, dict):
                        plan_summary = session.plan_json.get("summary")
                    candidates = await memory_service.propose_from_execution(
                        db,
                        project_id=session.project_id,
                        execution_session_id=session.id,
                        request_text=session.request_text,
                        plan_summary=str(plan_summary) if plan_summary else None,
                        mode=session.mode,
                    )
                    if candidates:
                        await event_service.emit_event(
                            db,
                            session_id=session_id,
                            event_type=AgentEventType.AGENT_PROGRESS,
                            message=f"Proposed {len(candidates)} memory candidate(s) for review",
                            payload={
                                "memory_candidate_ids": [str(c.id) for c in candidates]
                            },
                        )
                except Exception:  # noqa: BLE001 — never fail execution on memory ingest
                    logger.exception("memory_candidate_ingest_failed", session_id=str(session_id))
                await db.flush()
            return

        if TaskStatus.FAILED.value in statuses and not any(
            s in statuses
            for s in {
                TaskStatus.PENDING.value,
                TaskStatus.QUEUED.value,
                TaskStatus.RUNNING.value,
            }
        ):
            # Remaining are failed/blocked/cancelled/completed — mark session failed if any failed
            session = await db.get(ExecutionSession, session_id)
            if session and session.status == ExecutionStatus.RUNNING.value:
                session.status = ExecutionStatus.FAILED.value
                session.completed_at = datetime.now(UTC)
                session.error = "One or more tasks failed"
                await event_service.emit_event(
                    db,
                    session_id=session_id,
                    event_type=AgentEventType.EXECUTION_FAILED,
                    message="Execution finished with failures",
                )
                await db.flush()

    async def cancel(self, db: AsyncSession, session: ExecutionSession) -> ExecutionSession:
        if session.status in {
            ExecutionStatus.COMPLETED.value,
            ExecutionStatus.REJECTED.value,
            ExecutionStatus.CANCELLED.value,
            ExecutionStatus.ROLLED_BACK.value,
            ExecutionStatus.CHANGES_APPROVED.value,
        }:
            raise OrchestratorError("Execution already finished")
        session.status = ExecutionStatus.CANCELLED.value
        session.completed_at = datetime.now(UTC)
        await queue_service.request_cancel(session.id)
        snapshot = await load_session_dag(db, session.id)
        for task in snapshot.tasks:
            if task.status in {
                TaskStatus.PENDING.value,
                TaskStatus.QUEUED.value,
                TaskStatus.RUNNING.value,
                TaskStatus.BLOCKED.value,
            }:
                task.status = TaskStatus.CANCELLED.value
                task.completed_at = datetime.now(UTC)
        await event_service.emit_event(
            db,
            session_id=session.id,
            event_type=AgentEventType.EXECUTION_CANCELLED,
            message="Execution cancelled",
        )
        await db.flush()
        return session

    async def rollback_worktree(
        self,
        db: AsyncSession,
        session: ExecutionSession,
        *,
        cleanup: bool = False,
        allow_discard_uncommitted: bool = False,
    ) -> ExecutionSession:
        """Reset isolated worktree to baseline. Never touches the original checkout."""
        mgr = get_worktree_manager(db)
        info = await mgr.get_for_session(session.id)
        if info is None:
            raise OrchestratorError("No worktree for this execution")
        try:
            await mgr.rollback(info.id, force_discard=True)
            await event_service.emit_event(
                db,
                session_id=session.id,
                event_type=AgentEventType.WORKTREE_ROLLBACK,
                message="Worktree rolled back to base commit",
                payload={"worktree_id": str(info.id)},
            )
            if cleanup:
                await mgr.cleanup(
                    info.id, allow_discard_uncommitted=allow_discard_uncommitted
                )
            session.status = ExecutionStatus.ROLLED_BACK.value
            session.completed_at = datetime.now(UTC)
            await db.flush()
        except WorktreeError as exc:
            raise OrchestratorError(str(exc)) from exc
        return session


def get_orchestrator() -> Orchestrator:
    return Orchestrator()
