"""Phase 4 Autonomous Developer Engine tests."""

from __future__ import annotations

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.interfaces.sandbox import SandboxRequest
from app.models.enums import ChangeReviewStatus, ExecutionStatus, WorktreeStatus
from app.models.execution import ExecutionSession
from app.models.project import Project
from app.services import fs_ops
from app.services import review as review_service
from app.services.changes import capture_changeset
from app.services.sandbox import LocalProcessSandbox
from app.services.worktrees import (
    WorktreeConflictError,
    WorktreeDirtyError,
    get_worktree_manager,
)


async def _git_init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "README.md").write_text("# demo\n", encoding="utf-8")
    (path / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    proc = await asyncio.create_subprocess_exec(
        "git",
        "init",
        cwd=str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    await proc.communicate()
    await asyncio.create_subprocess_exec(
        "git", "-C", str(path), "config", "user.email", "devos@test"
    )
    await asyncio.create_subprocess_exec(
        "git", "-C", str(path), "config", "user.name", "DevOS Test"
    )
    add = await asyncio.create_subprocess_exec(
        "git", "-C", str(path), "add", ".", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    await add.communicate()
    commit = await asyncio.create_subprocess_exec(
        "git",
        "-C",
        str(path),
        "commit",
        "-m",
        "init",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    await commit.communicate()


@pytest_asyncio.fixture
async def git_project(db_session: AsyncSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DEVOS_WORKTREE_ROOT", str(tmp_path / "worktrees"))
    from app.core.config import get_settings

    get_settings.cache_clear()

    repo = tmp_path / "repo"
    await _git_init_repo(repo)
    project = Project(name="Phase4", local_path=str(repo), default_branch="master")
    # default branch may be master or main depending on git version
    db_session.add(project)
    await db_session.flush()
    # Detect actual branch
    proc = await asyncio.create_subprocess_exec(
        "git",
        "-C",
        str(repo),
        "rev-parse",
        "--abbrev-ref",
        "HEAD",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, _ = await proc.communicate()
    project.default_branch = out.decode().strip() or "master"
    await db_session.flush()

    session = ExecutionSession(
        project_id=project.id,
        request_text="Add a helper",
        mode="full",
        status=ExecutionStatus.AWAITING_APPROVAL.value,
        plan_json={
            "summary": "test",
            "tasks": [
                {
                    "key": "impl",
                    "title": "Implement",
                    "description": "Add helper",
                    "agent": "software_developer",
                    "files_write": ["helper.py"],
                }
            ],
        },
    )
    db_session.add(session)
    await db_session.flush()
    return project, session, repo


@pytest.mark.asyncio
async def test_worktree_create_and_cleanup(git_project, db_session: AsyncSession):
    project, session, repo = git_project
    mgr = get_worktree_manager(db_session)
    info = await mgr.create_worktree(
        project_id=project.id,
        execution_session_id=session.id,
        source_repo_path=str(repo),
        base_branch=project.default_branch,
    )
    assert info.status == WorktreeStatus.ACTIVE.value
    assert Path(info.path).is_dir()
    assert (Path(info.path) / "README.md").exists()
    # Original repo untouched content
    assert (repo / "app.py").read_text() == "VALUE = 1\n"

    with pytest.raises(WorktreeConflictError):
        await mgr.create_worktree(
            project_id=project.id,
            execution_session_id=session.id,
            source_repo_path=str(repo),
            base_branch=project.default_branch,
        )

    # Modify worktree only
    (Path(info.path) / "helper.py").write_text("x=1\n", encoding="utf-8")
    dirty = await mgr.refresh_dirty_flag(info.id)
    assert dirty.has_uncommitted_changes is True

    with pytest.raises(WorktreeDirtyError):
        await mgr.cleanup(info.id, allow_discard_uncommitted=False)

    await mgr.rollback(info.id, force_discard=True)
    clean = await mgr.refresh_dirty_flag(info.id)
    assert clean.has_uncommitted_changes is False
    assert not (Path(info.path) / "helper.py").exists()

    removed = await mgr.cleanup(info.id, allow_discard_uncommitted=False)
    assert removed.status == WorktreeStatus.REMOVED.value


@pytest.mark.asyncio
async def test_concurrent_worktree_protection(git_project, db_session: AsyncSession, tmp_path: Path):
    project, session, repo = git_project
    mgr = get_worktree_manager(db_session)
    await mgr.create_worktree(
        project_id=project.id,
        execution_session_id=session.id,
        source_repo_path=str(repo),
        base_branch=project.default_branch,
    )
    other = ExecutionSession(
        project_id=project.id,
        request_text="other",
        mode="full",
        status=ExecutionStatus.AWAITING_APPROVAL.value,
        plan_json={"summary": "x", "tasks": [{"key": "a", "title": "t", "description": "d", "agent": "research"}]},
    )
    db_session.add(other)
    await db_session.flush()
    # Second session can create its own worktree
    info2 = await mgr.create_worktree(
        project_id=project.id,
        execution_session_id=other.id,
        source_repo_path=str(repo),
        base_branch=project.default_branch,
    )
    assert info2.execution_session_id == other.id
    active = await mgr.list_active(project.id)
    assert len(active) >= 2


@pytest.mark.asyncio
async def test_file_ops_and_path_jail(git_project, db_session: AsyncSession):
    project, session, repo = git_project
    mgr = get_worktree_manager(db_session)
    info = await mgr.create_worktree(
        project_id=project.id,
        execution_session_id=session.id,
        source_repo_path=str(repo),
        base_branch=project.default_branch,
    )
    meta = fs_ops.write_file(info.path, "helper.py", "def hi():\n    return 1\n")
    assert meta["action"] == "create"
    assert fs_ops.read_file(info.path, "helper.py").startswith("def hi")
    with pytest.raises(fs_ops.PathEscapeError):
        fs_ops.read_file(info.path, "../README.md")
    with pytest.raises(fs_ops.PathEscapeError):
        fs_ops.write_file(info.path, "../../outside.py", "nope")


@pytest.mark.asyncio
async def test_sandbox_allowlist_and_timeout(git_project, db_session: AsyncSession):
    project, session, repo = git_project
    mgr = get_worktree_manager(db_session)
    info = await mgr.create_worktree(
        project_id=project.id,
        execution_session_id=session.id,
        source_repo_path=str(repo),
        base_branch=project.default_branch,
    )
    sandbox = LocalProcessSandbox(db_session)

    denied = await sandbox.run(
        SandboxRequest(
            argv=["rm", "-rf", "/"],
            cwd=info.path,
            worktree_id=info.id,
            execution_session_id=session.id,
            project_id=project.id,
        )
    )
    assert denied.executed is False
    assert denied.status == "denied"

    escaped = await sandbox.run(
        SandboxRequest(
            argv=["git", "status"],
            cwd=str(repo),  # original repo — outside worktree root binding
            worktree_id=info.id,
            execution_session_id=session.id,
            project_id=project.id,
        )
    )
    assert escaped.executed is False
    assert "escapes" in (escaped.denial_reason or "")

    ok = await sandbox.run(
        SandboxRequest(
            argv=["git", "status", "--porcelain"],
            cwd=info.path,
            worktree_id=info.id,
            execution_session_id=session.id,
            project_id=project.id,
        )
    )
    assert ok.executed is True
    assert ok.exit_code == 0

    # push denied
    push = await sandbox.run(
        SandboxRequest(
            argv=["git", "push", "origin", "main"],
            cwd=info.path,
            worktree_id=info.id,
        )
    )
    assert push.executed is False

    # timeout
    timed = await sandbox.run(
        SandboxRequest(
            argv=["python3", "-c", "import time; time.sleep(5)"],
            cwd=info.path,
            worktree_id=info.id,
            timeout_seconds=1,
        )
    )
    assert timed.status == "timeout"
    assert timed.executed is True


@pytest.mark.asyncio
async def test_diff_review_approve_rollback(git_project, db_session: AsyncSession):
    project, session, repo = git_project
    mgr = get_worktree_manager(db_session)
    info = await mgr.create_worktree(
        project_id=project.id,
        execution_session_id=session.id,
        source_repo_path=str(repo),
        base_branch=project.default_branch,
    )
    fs_ops.write_file(info.path, "helper.py", "X=2\n")
    cs = await capture_changeset(
        db_session,
        execution_session_id=session.id,
        worktree_id=info.id,
        agent_id="software_developer",
        summary="added helper",
    )
    assert cs.files_added >= 1 or cs.files_modified >= 0
    assert "helper.py" in cs.diff_text or any(
        f.get("path") == "helper.py" for f in cs.changed_files
    )

    # Self-review blocked
    blocked = await review_service.start_review(
        db_session,
        execution_session_id=session.id,
        reviewer_agent="software_developer",
    )
    assert blocked.self_review_blocked is True

    review = await review_service.start_review(
        db_session,
        execution_session_id=session.id,
        reviewer_agent="code_reviewer",
    )
    assert review.self_review_blocked is False
    assert session.status == ExecutionStatus.AWAITING_CHANGE_REVIEW.value

    await review_service.human_approve_changes(db_session, session.id)
    assert session.status == ExecutionStatus.CHANGES_APPROVED.value

    # Rollback still works on worktree (original repo unchanged)
    await mgr.rollback(info.id, force_discard=True)
    assert not (Path(info.path) / "helper.py").exists()
    assert (repo / "app.py").read_text() == "VALUE = 1\n"


@pytest.mark.asyncio
async def test_lease_conflict_still_enforced(db_session: AsyncSession):
    from app.services import leases as lease_service
    from app.services.leases import LeaseConflictError

    session_id = uuid4()
    task_a = uuid4()
    task_b = uuid4()
    run_a = uuid4()
    run_b = uuid4()
    # Need FK rows? FileLease may require execution_session FK.
    # Use existing lease tests pattern — skip if FK required.
    # Create minimal project/session
    project = Project(name="LeaseP4", local_path="/tmp")
    db_session.add(project)
    await db_session.flush()
    session = ExecutionSession(
        id=session_id,
        project_id=project.id,
        request_text="x",
        mode="analyze",
        status="running",
        plan_json={"summary": "s", "tasks": [{"key": "a", "title": "t", "description": "d", "agent": "research"}]},
    )
    db_session.add(session)
    await db_session.flush()

    from app.models.task import Task
    from app.models.agent_run import AgentRun

    t1 = Task(id=task_a, project_id=project.id, execution_session_id=session.id, title="a", status="running")
    t2 = Task(id=task_b, project_id=project.id, execution_session_id=session.id, title="b", status="running")
    db_session.add_all([t1, t2])
    await db_session.flush()
    r1 = AgentRun(id=run_a, task_id=task_a, execution_session_id=session.id, agent_type="backend_developer", status="running")
    r2 = AgentRun(id=run_b, task_id=task_b, execution_session_id=session.id, agent_type="frontend_developer", status="running")
    db_session.add_all([r1, r2])
    await db_session.flush()

    await lease_service.acquire_leases(
        db_session,
        session_id=session.id,
        task_id=task_a,
        agent_run_id=run_a,
        holder_agent="backend_developer",
        read_paths=[],
        write_paths=["apps/api/app/main.py"],
    )
    with pytest.raises(LeaseConflictError):
        await lease_service.acquire_leases(
            db_session,
            session_id=session.id,
            task_id=task_b,
            agent_run_id=run_b,
            holder_agent="frontend_developer",
            read_paths=[],
            write_paths=["apps/api/app/main.py"],
        )


@pytest.mark.asyncio
async def test_phase1_to_3_still_pass_smoke(client: AsyncClient):
    health = await client.get("/health")
    assert health.status_code == 200
    tools = await client.get("/api/v1/tools")
    assert tools.status_code == 200
    assert any(t["id"] == "fs_write" for t in tools.json())
    assert any(t["id"] == "shell" and t["enabled"] is False for t in tools.json())
    sandbox = await client.get("/api/v1/sandbox/status")
    assert sandbox.status_code == 200
    assert sandbox.json()["shell"] is False
    agents = await client.get("/api/v1/agents")
    ids = {a["id"] for a in agents.json()}
    assert "software_developer" in ids
    assert "code_reviewer" in ids


@pytest.mark.asyncio
async def test_fs_write_tool_requires_approval_flag(client: AsyncClient, tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DEVOS_WORKTREE_ROOT", str(tmp_path / "wt"))
    from app.core.config import get_settings

    get_settings.cache_clear()
    # Without approved=true / dry_run, tool executor blocks on requires_approval
    denied = await client.post(
        "/api/v1/tools/invoke",
        json={
            "tool_id": "fs_write",
            "agent_id": "software_developer",
            "dry_run": False,
            "arguments": {"worktree_path": str(tmp_path), "path": "x.py", "content": "1"},
        },
    )
    assert denied.status_code == 200
    assert denied.json()["executed"] is False
    assert denied.json()["error"] == "approval_required"
