#!/usr/bin/env python3
"""Controlled real LLM FULL-mode validation on a disposable repository.

Writes results to docs/PHASE45_LLM_FULL_RESULTS.json.
Never mutates Capstone/Bosque. Never claims success without a real provider.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps" / "api"))
os.chdir(ROOT / "apps" / "api")

# Force test DB; never touch/reset the development database.
# Override any DATABASE_URL inherited from .env.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://devos:devos@localhost:5432/devos_test",
)
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/1")
os.environ["DEVOS_ENV"] = "test"

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.db.session import AsyncSessionLocal  # noqa: E402
from app.models.enums import ExecutionMode, ExecutionStatus  # noqa: E402
from app.schemas.execution import ExecutionCreate  # noqa: E402
from app.schemas.project import ProjectCreate  # noqa: E402
from app.services import projects as project_service  # noqa: E402
from app.services import review as review_service  # noqa: E402
from app.services.intelligence import get_project_intelligence  # noqa: E402
from app.services.orchestrator import Orchestrator  # noqa: E402
from app.services.worktrees import get_worktree_manager  # noqa: E402
from app.workers.runner import Worker  # noqa: E402


async def _git_init(path: Path) -> str:
    path.mkdir(parents=True)
    (path / "README.md").write_text(
        "# Disposable Phase 4.5 LLM fixture\n\nSmall Python module for FULL validation.\n",
        encoding="utf-8",
    )
    (path / "mathutil.py").write_text(
        "def add(a: int, b: int) -> int:\n    return a + b\n",
        encoding="utf-8",
    )
    (path / "tests").mkdir()
    (path / "tests" / "test_mathutil.py").write_text(
        "from mathutil import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )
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
    branch = await asyncio.create_subprocess_exec(
        "git",
        "-C",
        str(path),
        "rev-parse",
        "--abbrev-ref",
        "HEAD",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, _ = await branch.communicate()
    return out.decode().strip() or "master"


def _fingerprint(repo: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(repo.rglob("*")):
        if p.is_file() and ".git" not in p.parts:
            h.update(p.relative_to(repo).as_posix().encode())
            h.update(p.read_bytes())
    return h.hexdigest()


async def _drain_jobs(worker: Worker, max_jobs: int = 20) -> int:
    from app.services import queue as queue_service

    processed = 0
    for _ in range(max_jobs):
        async with AsyncSessionLocal() as db:
            job = await queue_service.claim_next_job(db, worker.worker_id)
            await db.commit()
            if job is None:
                break
            job_id = job.id
        await worker._process_job(job_id)
        processed += 1
    return processed


async def main() -> int:
    get_settings.cache_clear()
    settings = get_settings()
    results: dict = {
        "started_at": datetime.now(UTC).isoformat(),
        "database": settings.database_url.split("@")[-1],
        "real_llm": False,
        "provider": None,
        "checks": {},
        "errors": [],
        "status": "incomplete",
    }

    if "devos_test" not in settings.database_url:
        results["errors"].append("Refusing to run against non-test database")
        _write(results)
        return 2

    if not (settings.openai_configured or settings.anthropic_configured):
        results["errors"].append(
            "No OPENAI_API_KEY or ANTHROPIC_API_KEY configured. "
            "Live LLM FULL validation cannot proceed without fabricating results."
        )
        results["status"] = "blocked_missing_api_keys"
        _write(results)
        print(json.dumps(results, indent=2))
        return 1

    results["real_llm"] = True
    results["provider"] = "openai" if settings.openai_configured else "anthropic"

    with tempfile.TemporaryDirectory(prefix="devos-llm-full-") as tmp:
        tmp_path = Path(tmp)
        repo = tmp_path / "repo"
        work_root = tmp_path / "worktrees"
        work_root.mkdir()
        os.environ["DEVOS_WORKTREE_ROOT"] = str(work_root)
        get_settings.cache_clear()

        branch = await _git_init(repo)
        before = _fingerprint(repo)

        async with AsyncSessionLocal() as db:
            project = await project_service.create_project(
                db,
                ProjectCreate(
                    name=f"phase45-llm-{datetime.now(UTC).strftime('%H%M%S')}",
                    local_path=str(repo),
                    default_branch=branch,
                ),
            )
            await db.commit()

            intel = get_project_intelligence(db)
            snapshot = await intel.index_repository(project.id, write_project_memory=True)
            await db.commit()
            results["checks"]["intelligence_indexed"] = snapshot.chunk_count > 0
            results["checks"]["intelligence_chunk_count"] = snapshot.chunk_count

            orch = Orchestrator()
            session = await orch.create_and_plan(
                db,
                ExecutionCreate(
                    project_id=project.id,
                    request_text=(
                        "Add a subtract(a, b) function to mathutil.py that returns a - b, "
                        "and add a matching unit test in tests/test_mathutil.py. "
                        "Keep changes minimal."
                    ),
                    mode=ExecutionMode.FULL,
                ),
            )
            await db.commit()
            results["checks"]["plan_created"] = bool(session.plan_json)
            results["execution_id"] = str(session.id)
            results["plan_summary"] = (session.plan_json or {}).get("summary")

            session = await orch.approve_and_start(db, session)
            await db.commit()
            results["checks"]["worktree_created"] = session.status == ExecutionStatus.RUNNING.value

            worker = Worker()
            # Process DAG jobs until terminal or budget exhausted
            for _ in range(30):
                await _drain_jobs(worker, max_jobs=5)
                await db.refresh(session)
                if session.status in {
                    ExecutionStatus.AWAITING_CHANGE_REVIEW.value,
                    ExecutionStatus.COMPLETED.value,
                    ExecutionStatus.FAILED.value,
                    ExecutionStatus.CANCELLED.value,
                }:
                    break
                await asyncio.sleep(0.5)

            await db.refresh(session)
            results["final_status"] = session.status

            wts = await get_worktree_manager(db).list_active(project.id)
            results["checks"]["worktree_present"] = len(wts) > 0
            if wts:
                wt_path = Path(wts[0].path)
                results["checks"]["subtract_in_worktree"] = (
                    "def subtract" in (wt_path / "mathutil.py").read_text(encoding="utf-8")
                    if (wt_path / "mathutil.py").exists()
                    else False
                )
                results["checks"]["original_unchanged"] = _fingerprint(repo) == before
                # Run tests via configured sandbox
                from app.interfaces.sandbox import SandboxRequest
                from app.services.sandbox import get_sandbox

                sandbox = get_sandbox(db)
                test_result = await sandbox.run(
                    SandboxRequest(
                        argv=["python3", "-m", "pytest", "-q"],
                        cwd=str(wt_path),
                        worktree_id=wts[0].id,
                        timeout_seconds=60,
                    )
                )
                results["checks"]["tests_via_sandbox"] = test_result.executed
                results["sandbox_adapter"] = sandbox.describe().get("adapter")
                results["test_exit_code"] = test_result.exit_code

            # Human review + rollback
            try:
                if session.status == ExecutionStatus.AWAITING_CHANGE_REVIEW.value:
                    await review_service.human_approve_changes(db, session.id)
                    await db.commit()
                    results["checks"]["human_approve"] = True
                else:
                    results["checks"]["human_approve"] = False
                    results["errors"].append(
                        f"Expected awaiting_change_review, got {session.status}"
                    )
            except Exception as exc:  # noqa: BLE001
                results["errors"].append(f"review/approve: {exc}")

            try:
                await orch.rollback_worktree(
                    db, session, cleanup=True, allow_discard_uncommitted=True
                )
                await db.commit()
                results["checks"]["rollback"] = True
            except Exception as exc:  # noqa: BLE001
                results["errors"].append(f"rollback: {exc}")
                results["checks"]["rollback"] = False

            results["checks"]["original_unchanged_after"] = _fingerprint(repo) == before

    ok_keys = [
        "intelligence_indexed",
        "plan_created",
        "worktree_created",
        "original_unchanged",
        "original_unchanged_after",
        "rollback",
    ]
    results["status"] = (
        "passed"
        if results["real_llm"] and all(results["checks"].get(k) for k in ok_keys)
        else "failed"
    )
    results["finished_at"] = datetime.now(UTC).isoformat()
    _write(results)
    print(json.dumps(results, indent=2))
    return 0 if results["status"] == "passed" else 1


def _write(results: dict) -> None:
    out = ROOT / "docs" / "PHASE45_LLM_FULL_RESULTS.json"
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
