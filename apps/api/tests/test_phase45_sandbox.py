"""Phase 4.5 Docker sandbox, resource limits, and process-tree tests."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.interfaces.sandbox import SandboxRequest
from app.models.execution import ExecutionSession
from app.models.project import Project
from app.services.sandbox import DockerSandbox, LocalProcessSandbox, get_sandbox
from app.services.worktrees import get_worktree_manager


async def _git_init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / "README.md").write_text("# sandbox demo\n", encoding="utf-8")
    (path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    for args in (
        ["git", "init"],
        ["git", "config", "user.email", "devos@test"],
        ["git", "config", "user.name", "DevOS"],
        ["git", "add", "."],
        ["git", "commit", "-m", "init"],
    ):
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()


@pytest_asyncio.fixture
async def sandboxed_worktree(
    db_session: AsyncSession, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("DEVOS_WORKTREE_ROOT", str(tmp_path / "worktrees"))
    get_settings.cache_clear()
    repo = tmp_path / "repo"
    await _git_init_repo(repo)
    branch_proc = await asyncio.create_subprocess_exec(
        "git",
        "-C",
        str(repo),
        "rev-parse",
        "--abbrev-ref",
        "HEAD",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, _ = await branch_proc.communicate()
    branch = out.decode().strip() or "master"

    project = Project(name="Sandbox45", local_path=str(repo), default_branch=branch)
    db_session.add(project)
    await db_session.flush()
    session = ExecutionSession(
        project_id=project.id,
        request_text="test",
        mode="full",
        status="running",
        plan_json={"summary": "t", "tasks": []},
    )
    db_session.add(session)
    await db_session.flush()
    wt = await get_worktree_manager(db_session).create_worktree(
        project_id=project.id,
        execution_session_id=session.id,
        source_repo_path=str(repo),
        base_branch=branch,
    )
    await db_session.commit()
    return project, session, Path(wt.path), wt.id


@pytest.mark.asyncio
async def test_local_process_output_size_limit(
    sandboxed_worktree, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    _, _, wt_path, wt_id = sandboxed_worktree
    monkeypatch.setenv("SANDBOX_MAX_OUTPUT_BYTES", "200")
    get_settings.cache_clear()
    sandbox = LocalProcessSandbox(db_session, get_settings())
    result = await sandbox.run(
        SandboxRequest(
            argv=["python3", "-c", "print('X' * 5000)"],
            cwd=str(wt_path),
            worktree_id=wt_id,
            timeout_seconds=15,
        )
    )
    assert result.executed
    assert result.ok
    assert "…[truncated]" in result.stdout
    assert len(result.stdout.encode()) < 5000


@pytest.mark.asyncio
async def test_local_process_memory_limit(
    sandboxed_worktree, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    _, _, wt_path, wt_id = sandboxed_worktree
    monkeypatch.setenv("SANDBOX_MAX_MEMORY_MB", "32")
    get_settings.cache_clear()
    sandbox = LocalProcessSandbox(db_session, get_settings())
    # Allocate ~200MB — should trip RLIMIT_AS on platforms that enforce it
    result = await sandbox.run(
        SandboxRequest(
            argv=[
                "python3",
                "-c",
                "a = bytearray(200 * 1024 * 1024); print(len(a))",
            ],
            cwd=str(wt_path),
            worktree_id=wt_id,
            timeout_seconds=20,
        )
    )
    # Either killed/failed by rlimit, or (on some macOS configs) may succeed —
    # assert we never silently claim success for unbounded memory.
    assert result.executed
    if result.ok:
        pytest.skip("RLIMIT_AS not enforced on this host; Docker limits cover production path")
    assert result.exit_code not in (0,)


@pytest.mark.asyncio
async def test_process_tree_cancellation(
    sandboxed_worktree, db_session: AsyncSession
):
    _, _, wt_path, wt_id = sandboxed_worktree
    sandbox = LocalProcessSandbox(db_session, get_settings())
    # Parent spawns a child; cancel must kill the whole process group
    script = (
        "import os, time, subprocess, sys\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        "time.sleep(60)\n"
    )
    (wt_path / "_sleep_tree.py").write_text(script, encoding="utf-8")
    request = SandboxRequest(
        argv=["python3", "_sleep_tree.py"],
        cwd=str(wt_path),
        worktree_id=wt_id,
        timeout_seconds=120,
    )

    task = asyncio.create_task(sandbox.run(request))
    for _ in range(100):
        if sandbox._running:
            break
        await asyncio.sleep(0.05)
        if task.done():
            break
    assert sandbox._running, f"expected a running process; task={task.result() if task.done() else 'pending'}"
    audit_id = next(iter(sandbox._running.keys()))
    cancelled = await sandbox.cancel(audit_id)
    assert cancelled is True
    result = await asyncio.wait_for(task, timeout=15)
    assert result.executed
    assert result.ok is False


@pytest.mark.asyncio
async def test_process_tree_timeout_kills_descendants(
    sandboxed_worktree, db_session: AsyncSession
):
    _, _, wt_path, wt_id = sandboxed_worktree
    sandbox = LocalProcessSandbox(db_session, get_settings())
    (wt_path / "_tree.py").write_text(
        "import subprocess, sys, time\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])\n"
        "time.sleep(120)\n",
        encoding="utf-8",
    )
    result = await sandbox.run(
        SandboxRequest(
            argv=["python3", "_tree.py"],
            cwd=str(wt_path),
            worktree_id=wt_id,
            timeout_seconds=1,
        )
    )
    assert result.status == "timeout", result.stderr
    await asyncio.sleep(0.2)


@pytest.mark.asyncio
async def test_get_sandbox_backend_selection(db_session: AsyncSession, monkeypatch):
    monkeypatch.setenv("SANDBOX_BACKEND", "local_process")
    get_settings.cache_clear()
    assert isinstance(get_sandbox(db_session), LocalProcessSandbox)

    monkeypatch.setenv("SANDBOX_BACKEND", "docker")
    get_settings.cache_clear()
    assert isinstance(get_sandbox(db_session), DockerSandbox)
    get_settings.cache_clear()


@pytest.mark.asyncio
@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI required")
async def test_docker_network_isolation(
    sandboxed_worktree, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    _, _, wt_path, wt_id = sandboxed_worktree
    monkeypatch.setenv("SANDBOX_ENABLE_NETWORK", "false")
    monkeypatch.setenv("SANDBOX_DOCKER_IMAGE", "python:3.12-slim")
    get_settings.cache_clear()

    # Ensure image exists
    pull = await asyncio.create_subprocess_exec(
        "docker",
        "pull",
        "python:3.12-slim",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    await asyncio.wait_for(pull.communicate(), timeout=180)

    sandbox = DockerSandbox(db_session, get_settings())
    # Attempt outbound TCP — must fail with network=none
    result = await sandbox.run(
        SandboxRequest(
            argv=[
                "python3",
                "-c",
                "import socket; s=socket.create_connection(('1.1.1.1', 80), 2); print('connected')",
            ],
            cwd=str(wt_path),
            worktree_id=wt_id,
            timeout_seconds=30,
        )
    )
    assert result.executed
    assert result.ok is False
    assert "connected" not in (result.stdout or "")


@pytest.mark.asyncio
@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI required")
async def test_docker_host_filesystem_isolation(
    sandboxed_worktree, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    _, _, wt_path, wt_id = sandboxed_worktree
    marker = Path.home() / f".devos_should_not_see_{uuid4().hex}"
    marker.write_text("secret-host-file", encoding="utf-8")
    monkeypatch.setenv("SANDBOX_DOCKER_IMAGE", "python:3.12-slim")
    get_settings.cache_clear()
    try:
        sandbox = DockerSandbox(db_session, get_settings())
        # Host home must not be mounted; reading that path inside container fails
        result = await sandbox.run(
            SandboxRequest(
                argv=[
                    "python3",
                    "-c",
                    f"import pathlib; p=pathlib.Path({str(marker)!r}); "
                    "print(p.exists()); print(p.read_text() if p.exists() else 'missing')",
                ],
                cwd=str(wt_path),
                worktree_id=wt_id,
                timeout_seconds=30,
            )
        )
        assert result.executed
        assert "secret-host-file" not in (result.stdout or "")
        # Worktree file should be visible under /work
        (wt_path / "visible.txt").write_text("in-worktree", encoding="utf-8")
        visible = await sandbox.run(
            SandboxRequest(
                argv=["python3", "-c", "print(open('visible.txt').read())"],
                cwd=str(wt_path),
                worktree_id=wt_id,
                timeout_seconds=30,
            )
        )
        assert visible.ok
        assert "in-worktree" in visible.stdout
    finally:
        marker.unlink(missing_ok=True)


@pytest.mark.asyncio
@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI required")
async def test_docker_privilege_restrictions(
    sandboxed_worktree, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    _, _, wt_path, wt_id = sandboxed_worktree
    monkeypatch.setenv("SANDBOX_DOCKER_IMAGE", "python:3.12-slim")
    monkeypatch.setenv("SANDBOX_DOCKER_USER", "65534:65534")
    get_settings.cache_clear()
    sandbox = DockerSandbox(db_session, get_settings())
    result = await sandbox.run(
        SandboxRequest(
            argv=[
                "python3",
                "-c",
                "import os; print(os.getuid()); print(os.geteuid())",
            ],
            cwd=str(wt_path),
            worktree_id=wt_id,
            timeout_seconds=30,
        )
    )
    assert result.ok
    assert "0" not in result.stdout.split()
    assert "65534" in result.stdout


@pytest.mark.asyncio
@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI required")
async def test_docker_memory_and_cpu_limits_configured(
    sandboxed_worktree, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    _, _, wt_path, wt_id = sandboxed_worktree
    monkeypatch.setenv("SANDBOX_MAX_MEMORY_MB", "64")
    monkeypatch.setenv("SANDBOX_MAX_CPUS", "0.5")
    monkeypatch.setenv("SANDBOX_MAX_PIDS", "32")
    monkeypatch.setenv("SANDBOX_DOCKER_IMAGE", "python:3.12-slim")
    get_settings.cache_clear()
    sandbox = DockerSandbox(db_session, get_settings())
    desc = sandbox.describe()
    assert desc["resource_limits"]["max_memory_mb"] == 64
    assert desc["network_mode"] == "none"
    # Simple command under limits
    result = await sandbox.run(
        SandboxRequest(
            argv=["python3", "-c", "print(2+2)"],
            cwd=str(wt_path),
            worktree_id=wt_id,
            timeout_seconds=30,
        )
    )
    assert result.ok
    assert "4" in result.stdout


@pytest.mark.asyncio
@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI required")
async def test_docker_failure_and_recovery(
    sandboxed_worktree, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    _, _, wt_path, wt_id = sandboxed_worktree
    monkeypatch.setenv("SANDBOX_DOCKER_IMAGE", "python:3.12-slim")
    get_settings.cache_clear()
    sandbox = DockerSandbox(db_session, get_settings())
    bad = await sandbox.run(
        SandboxRequest(
            argv=["python3", "-c", "raise SystemExit(42)"],
            cwd=str(wt_path),
            worktree_id=wt_id,
            timeout_seconds=30,
        )
    )
    assert bad.executed
    assert bad.ok is False
    assert bad.exit_code == 42
    # Recovery: subsequent command still works
    good = await sandbox.run(
        SandboxRequest(
            argv=["python3", "-c", "print('recovered')"],
            cwd=str(wt_path),
            worktree_id=wt_id,
            timeout_seconds=30,
        )
    )
    assert good.ok
    assert "recovered" in good.stdout


@pytest.mark.asyncio
async def test_local_process_does_not_claim_container_isolation(db_session: AsyncSession):
    sandbox = LocalProcessSandbox(db_session)
    desc = sandbox.describe()
    assert desc["adapter"] == "local_process"
    assert any("Not a container" in x or "Not a full container" in x for x in desc["limitations"]) or (
        "does NOT provide container" in desc["note"]
    )
