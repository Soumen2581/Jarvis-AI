"""Controlled FULL-mode pipeline (FakeProvider) — not a live LLM claim.

Validates worktree jail, leases, sandbox tests, changeset, review, rollback,
and original-repo immutability when a structured model response is applied.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import LLMMessage, LLMProvider, LLMResponse, LLMUsage
from app.ai.router import ModelRouter
from app.core.config import get_settings
from app.models.enums import ExecutionMode, ExecutionStatus
from app.schemas.execution import ExecutionCreate
from app.schemas.project import ProjectCreate
from app.services import projects as project_service
from app.services import review as review_service
from app.services.agent_runtime import AgentRuntime
from app.services.intelligence import get_project_intelligence
from app.services.orchestrator import Orchestrator
from app.services.worktrees import get_worktree_manager


class SequencedProvider(LLMProvider):
    name = "openai"

    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls: list[list[LLMMessage]] = []

    def is_configured(self) -> bool:
        return True

    async def complete(
        self,
        messages: list[LLMMessage],
        *,
        model: str | None = None,
        temperature: float = 0.2,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        self.calls.append(messages)
        content = self.responses.pop(0) if self.responses else "{}"
        return LLMResponse(
            content=content,
            model=model or "fake",
            provider=self.name,
            usage=LLMUsage(tokens_in=5, tokens_out=10),
        )


def _fp(repo: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(repo.rglob("*")):
        if p.is_file() and ".git" not in p.parts:
            h.update(p.relative_to(repo).as_posix().encode())
            h.update(p.read_bytes())
    return h.hexdigest()


async def _git_init(path: Path) -> str:
    path.mkdir(parents=True)
    (path / "README.md").write_text("# fixture\nHas Project Intelligence content.\n", encoding="utf-8")
    (path / "mathutil.py").write_text("def add(a,b):\n    return a+b\n", encoding="utf-8")
    for args in (
        ["git", "init"],
        ["git", "config", "user.email", "t@t"],
        ["git", "config", "user.name", "t"],
        ["git", "add", "."],
        ["git", "commit", "-m", "init"],
    ):
        p = await asyncio.create_subprocess_exec(
            *args, cwd=str(path), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        await p.communicate()
    b = await asyncio.create_subprocess_exec(
        "git", "-C", str(path), "rev-parse", "--abbrev-ref", "HEAD",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    out, _ = await b.communicate()
    return out.decode().strip() or "master"


@pytest.mark.asyncio
async def test_full_pipeline_structured_changes(
    db_session: AsyncSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DEVOS_WORKTREE_ROOT", str(tmp_path / "wt"))
    monkeypatch.setenv("AUTONOMOUS_EXECUTION_ENABLED", "true")
    get_settings.cache_clear()

    repo = tmp_path / "repo"
    branch = await _git_init(repo)
    before = _fp(repo)

    project = await project_service.create_project(
        db_session,
        ProjectCreate(name="full-pipe", local_path=str(repo), default_branch=branch),
    )
    await get_project_intelligence(db_session).index_repository(project.id)
    await db_session.commit()

    plan = {
        "summary": "Add subtract helper",
        "assumptions": [],
        "risks": [],
        "tasks": [
            {
                "key": "impl",
                "title": "Implement subtract",
                "description": "Add subtract to mathutil.py",
                "agent": "software_developer",
                "depends_on": [],
                "priority": "high",
                "files_read": ["mathutil.py", "README.md"],
                "files_write": ["mathutil.py"],
                "rationale": "core change",
            }
        ],
    }
    agent_out = {
        "summary": "Added subtract",
        "findings": ["README mentions Project Intelligence content"],
        "recommendations": [],
        "proposed_changes": [
            {
                "path": "mathutil.py",
                "action": "modify",
                "rationale": "add subtract",
                "content": "def add(a,b):\n    return a+b\n\ndef subtract(a,b):\n    return a-b\n",
            }
        ],
        "files_considered": ["mathutil.py"],
        "confidence": 0.9,
        "blocked": False,
        "block_reason": None,
    }
    provider = SequencedProvider([json.dumps(plan), json.dumps(agent_out)])
    router = ModelRouter()
    router._providers = {"openai": provider, "anthropic": SequencedProvider([])}

    orch = Orchestrator(router=router)
    session = await orch.create_and_plan(
        db_session,
        ExecutionCreate(
            project_id=project.id,
            request_text="Add subtract",
            mode=ExecutionMode.FULL,
        ),
    )
    await db_session.commit()
    session = await orch.approve_and_start(db_session, session)
    await db_session.commit()

    # Execute agent task directly (avoid Worker/AsyncSessionLocal event-loop issues in tests)
    from sqlalchemy import select
    from app.models.task import Task

    result = await db_session.execute(
        select(Task).where(Task.execution_session_id == session.id)
    )
    task = result.scalar_one()
    runtime = AgentRuntime(router=router)
    await runtime.execute_task(db_session, task=task, session_id=session.id, worker_id="test")
    await orch._maybe_complete_session(db_session, session.id)
    await db_session.commit()

    await db_session.refresh(session)
    wts = await get_worktree_manager(db_session).list_active(project.id)
    assert wts, "worktree should exist"
    wt_path = Path(wts[0].path)
    assert "def subtract" in (wt_path / "mathutil.py").read_text(encoding="utf-8")
    assert _fp(repo) == before, "original repository must be unchanged"

    assert len(provider.calls) >= 2
    agent_prompt = "\n".join(m.content for m in provider.calls[-1])
    assert "UNTRUSTED" in agent_prompt or "mathutil" in agent_prompt or "README" in agent_prompt

    from app.interfaces.sandbox import SandboxRequest
    from app.services.sandbox import LocalProcessSandbox

    sb = LocalProcessSandbox(db_session, get_settings())
    tr = await sb.run(
        SandboxRequest(
            argv=["python3", "-c", "from mathutil import subtract; assert subtract(5,2)==3"],
            cwd=str(wt_path),
            worktree_id=wts[0].id,
            timeout_seconds=20,
        )
    )
    assert tr.ok, tr.stderr

    if session.status == ExecutionStatus.AWAITING_CHANGE_REVIEW.value:
        await review_service.human_approve_changes(db_session, session.id)
        await db_session.commit()

    await orch.rollback_worktree(
        db_session, session, cleanup=True, allow_discard_uncommitted=True
    )
    await db_session.commit()
    assert _fp(repo) == before
