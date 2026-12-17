"""Real-world Phase 4 validation against three registered Git repositories.

Uses isolated worktrees only — never mutates the original checkouts.
Skips a repo if the path is missing on this machine.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import ExecutionStatus
from app.models.execution import ExecutionSession
from app.models.project import Project
from app.services import fs_ops
from app.services.changes import capture_changeset
from app.services import review as review_service
from app.services.intelligence import get_project_intelligence
from app.services.worktrees import get_worktree_manager

REAL_REPOS = [
    {
        "name": "small-python-validation",
        "path": None,  # created in fixture
        "kind": "python",
        "request_file": "devos_validation_helper.py",
        "content": '"""DevOS Phase 4 validation helper — safe to delete."""\n\nVALUE = 42\n',
    },
    {
        "name": "Agent Mesh / Capstone",
        "path": "/Users/brainwavez/Desktop/Capstone Project",
        "kind": "capstone",
        "request_file": "docs/DEVOS_PHASE4_VALIDATION.md",
        "content": "# DevOS Phase 4 validation\n\nIsolated worktree marker. Safe to discard.\n",
    },
    {
        "name": "Bosque Records",
        "path": "/Users/brainwavez/Projects/cus_bosque-records",
        "kind": "bosque",
        "request_file": "DEVOS_PHASE4_VALIDATION.md",
        "content": "# DevOS Phase 4 validation\n\nIsolated worktree marker. Safe to discard.\n",
    },
]


def _fingerprint(repo: Path) -> str:
    """Hash of tracked file listing + HEAD — detects original checkout mutation."""
    import subprocess

    head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    status = subprocess.check_output(
        ["git", "-C", str(repo), "status", "--porcelain"], text=True
    )
    listing = subprocess.check_output(
        ["git", "-C", str(repo), "ls-files"], text=True
    )
    blob = f"{head}\n{status}\n{listing}"
    return hashlib.sha256(blob.encode()).hexdigest()


@pytest_asyncio.fixture
async def small_python_repo(tmp_path: Path) -> Path:
    import asyncio

    repo = tmp_path / "small-python"
    repo.mkdir()
    (repo / "README.md").write_text("# small python\n", encoding="utf-8")
    (repo / "main.py").write_text("def main():\n    return 'ok'\n", encoding="utf-8")
    (repo / "test_main.py").write_text(
        "from main import main\n\ndef test_main():\n    assert main() == 'ok'\n",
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
            cwd=str(repo),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.communicate()
    return repo


@pytest.mark.asyncio
async def test_realworld_three_repos_worktree_isolation(
    db_session: AsyncSession,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    small_python_repo: Path,
):
    monkeypatch.setenv("DEVOS_WORKTREE_ROOT", str(tmp_path / "rw-worktrees"))
    from app.core.config import get_settings

    get_settings.cache_clear()

    results: list[dict] = []
    repos = []
    for spec in REAL_REPOS:
        if spec["kind"] == "python":
            path = small_python_repo
        else:
            path = Path(spec["path"] or "")
            if not path.is_dir() or not (path / ".git").exists() and not (path / ".git").is_file():
                # also allow .git file (worktree) / directory
                import subprocess

                try:
                    subprocess.check_call(
                        ["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                except Exception:
                    results.append(
                        {
                            "name": spec["name"],
                            "status": "SKIPPED",
                            "reason": f"path missing or not a git repo: {path}",
                        }
                    )
                    continue
        repos.append({**spec, "path": path})

    assert any(r["kind"] == "python" for r in repos), "small python fixture required"

    for spec in repos:
        repo: Path = spec["path"]  # type: ignore[assignment]
        before = _fingerprint(repo)
        # Detect default branch
        import subprocess

        branch = subprocess.check_output(
            ["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"], text=True
        ).strip()

        project = Project(
            name=f"RW-{spec['kind']}",
            local_path=str(repo),
            default_branch=branch,
            description=f"Phase 4 real-world validation: {spec['name']}",
        )
        db_session.add(project)
        await db_session.flush()

        # Index (project intelligence) — read-only on original path by design of indexer
        # For large repos, cap files via settings already.
        try:
            snap = await get_project_intelligence(db_session).index_repository(
                project.id, write_project_memory=False
            )
            index_status = snap.status
        except Exception as exc:  # noqa: BLE001
            index_status = f"error:{exc}"

        session = ExecutionSession(
            project_id=project.id,
            request_text=f"Add validation marker for {spec['name']}",
            mode="full",
            status=ExecutionStatus.RUNNING.value,
            plan_json={
                "summary": "validation",
                "tasks": [
                    {
                        "key": "impl",
                        "title": "Add marker",
                        "description": "Write validation file",
                        "agent": "software_developer",
                        "files_write": [spec["request_file"]],
                    }
                ],
            },
        )
        db_session.add(session)
        await db_session.flush()

        mgr = get_worktree_manager(db_session)
        wt = await mgr.create_worktree(
            project_id=project.id,
            execution_session_id=session.id,
            source_repo_path=str(repo),
            base_branch=branch,
        )
        assert Path(wt.path).is_dir()
        assert Path(wt.path).resolve() != repo.resolve()

        # Agent-like file change ONLY in worktree
        fs_ops.write_file(wt.path, spec["request_file"], spec["content"])
        assert (Path(wt.path) / spec["request_file"]).is_file()
        assert not (repo / spec["request_file"]).exists() or (
            # Capstone/Bosque must not gain the file in original checkout
            (repo / spec["request_file"]).read_text(encoding="utf-8", errors="replace")
            != spec["content"]
            if (repo / spec["request_file"]).exists()
            else True
        )

        # Prefer strict: file must not exist on original
        assert not (repo / spec["request_file"]).exists(), (
            f"Original checkout was modified for {spec['name']}"
        )

        cs = await capture_changeset(
            db_session,
            execution_session_id=session.id,
            worktree_id=wt.id,
            agent_id="software_developer",
            summary="validation marker",
        )
        assert cs.changed_files or cs.diff_text

        # Independent review + human reject path then rollback
        review = await review_service.start_review(
            db_session, execution_session_id=session.id, reviewer_agent="code_reviewer"
        )
        assert review.self_review_blocked is False

        await mgr.rollback(wt.id, force_discard=True)
        assert not (Path(wt.path) / spec["request_file"]).exists()

        after = _fingerprint(repo)
        assert before == after, f"Original repo fingerprint changed for {spec['name']}"

        # Cleanup worktree (clean after rollback)
        await mgr.cleanup(wt.id, allow_discard_uncommitted=False)

        results.append(
            {
                "name": spec["name"],
                "status": "PASSED",
                "index_status": index_status,
                "worktree": wt.path,
                "branch": wt.branch_name,
                "changeset_files": len(cs.changed_files or []),
                "fingerprint_unchanged": True,
            }
        )

    # Persist a machine-readable summary for the validation report
    report_path = Path(__file__).resolve().parents[3] / "docs" / "PHASE4_REALWORLD_RESULTS.json"
    import json

    report_path.write_text(json.dumps(results, indent=2), encoding="utf-8")

    passed = [r for r in results if r["status"] == "PASSED"]
    assert len(passed) >= 1
    # Prefer all three when Capstone + Bosque are present
    kinds = {s["kind"] for s in repos}
    if {"python", "capstone", "bosque"} <= kinds:
        assert len(passed) == 3
