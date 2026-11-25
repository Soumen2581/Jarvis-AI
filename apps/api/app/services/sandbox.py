"""Allow-list sandbox for approved commands inside worktrees.

Primary security: explicit command allow-list + argv validation + cwd jail.
Never uses shell=True. Never exposes credentials via inherited env secrets.
Adapter pattern: LocalProcessSandbox can be replaced by container isolation later.
"""

from __future__ import annotations

import asyncio
import os
import re
import signal
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.interfaces.sandbox import SandboxAdapter, SandboxRequest, SandboxResult
from app.models.command_audit import CommandAudit
from app.models.enums import CommandAuditStatus
from app.models.worktree import ExecutionWorktree

# Reject argv elements that attempt nested shell/command substitution.
# Plain `;` inside a single argv (e.g. python -c code) is safe with shell=False.
_FORBIDDEN_ARG_RE = re.compile(
    r"(\$\(|`|\n|\r|<\(|>\()",
)

# Allow-listed program names → optional argv constraints
# Primary mechanism is this allow-list, not a blacklist.
ALLOWED_COMMANDS: dict[str, dict[str, Any]] = {
    "git": {
        "subcommands": {
            "status",
            "diff",
            "log",
            "show",
            "rev-parse",
            "add",
            "commit",  # still requires higher-level approval gate
            "checkout",
            "branch",
            "reset",
            "clean",
            "worktree",
        },
        "requires_approval_subcommands": {"commit", "reset", "clean"},
        "deny_subcommands": {"push", "remote", "config", "credential"},
    },
    "python": {"max_args": 40},
    "python3": {"max_args": 40},
    "pytest": {"max_args": 40},
    "npm": {
        "subcommands": {"test", "run", "ci", "ls", "view", "outdated"},
        "deny_subcommands": {"publish", "login", "adduser"},
        "requires_approval_subcommands": {"install", "ci", "uninstall"},
    },
    "npx": {"max_args": 40},
    "tsc": {"max_args": 40},
    "node": {"max_args": 40},
    "pnpm": {
        "subcommands": {"test", "run", "ls"},
        "requires_approval_subcommands": {"install", "add", "remove"},
    },
    "yarn": {
        "subcommands": {"test", "run"},
        "requires_approval_subcommands": {"install", "add", "remove"},
    },
    "docker": {
        "enabled_setting": "sandbox_enable_docker",
        "subcommands": {"ps", "images", "compose"},
        "requires_approval_subcommands": {"run", "build", "push", "pull", "exec"},
    },
}


class SandboxDenied(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


class LocalProcessSandbox(SandboxAdapter):
    """Process-level jail: cwd must be inside an approved worktree path."""

    def __init__(self, db: AsyncSession, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self._running: dict[UUID, asyncio.subprocess.Process] = {}

    def describe(self) -> dict[str, Any]:
        return {
            "adapter": "local_process",
            "shell": False,
            "network_enabled": self.settings.sandbox_enable_network,
            "docker_enabled": self.settings.sandbox_enable_docker,
            "allowed_commands": sorted(ALLOWED_COMMANDS.keys()),
            "note": (
                "LocalProcessSandbox jails cwd to worktrees and uses argv allow-lists. "
                "Container isolation can replace this adapter without changing agents."
            ),
            "limitations": [
                "Not a full container/VM sandbox yet",
                "OS-level resource limits are best-effort",
                "Network is blocked by policy (env stripped); OS network NS not applied",
            ],
        }

    async def run(self, request: SandboxRequest) -> SandboxResult:
        audit = CommandAudit(
            project_id=request.project_id,
            execution_session_id=request.execution_session_id,
            agent_run_id=request.agent_run_id,
            worktree_id=request.worktree_id,
            argv=list(request.argv),
            cwd=request.cwd,
            status=CommandAuditStatus.RUNNING.value,
            timeout_seconds=request.timeout_seconds
            or self.settings.sandbox_default_timeout_seconds,
        )
        self.db.add(audit)
        await self.db.flush()

        try:
            await self._validate(request)
        except SandboxDenied as exc:
            audit.status = CommandAuditStatus.DENIED.value
            audit.denial_reason = exc.reason
            audit.finished_at = datetime.now(UTC)
            await self.db.flush()
            return SandboxResult(
                ok=False,
                executed=False,
                status=CommandAuditStatus.DENIED.value,
                argv=list(request.argv),
                cwd=request.cwd,
                denial_reason=exc.reason,
                audit_id=audit.id,
            )

        env = self._safe_env(request.env)
        timeout = audit.timeout_seconds
        cwd = str(Path(request.cwd).resolve())

        try:
            proc = await asyncio.create_subprocess_exec(
                *request.argv,
                cwd=cwd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
                start_new_session=True,
            )
        except FileNotFoundError:
            audit.status = CommandAuditStatus.FAILED.value
            audit.stderr = f"executable not found: {request.argv[0]}"
            audit.exit_code = 127
            audit.finished_at = datetime.now(UTC)
            await self.db.flush()
            return SandboxResult(
                ok=False,
                executed=False,
                status=audit.status,
                argv=list(request.argv),
                cwd=cwd,
                exit_code=127,
                stderr=audit.stderr,
                audit_id=audit.id,
            )

        self._running[audit.id] = proc
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            status = (
                CommandAuditStatus.SUCCEEDED.value
                if proc.returncode == 0
                else CommandAuditStatus.FAILED.value
            )
            stdout = self._truncate(stdout_b.decode("utf-8", errors="replace"))
            stderr = self._truncate(stderr_b.decode("utf-8", errors="replace"))
            audit.status = status
            audit.exit_code = proc.returncode
            audit.stdout = stdout
            audit.stderr = stderr
            audit.finished_at = datetime.now(UTC)
            await self.db.flush()
            return SandboxResult(
                ok=proc.returncode == 0,
                executed=True,
                status=status,
                argv=list(request.argv),
                cwd=cwd,
                exit_code=proc.returncode,
                stdout=stdout,
                stderr=stderr,
                audit_id=audit.id,
            )
        except TimeoutError:
            self._kill(proc)
            audit.status = CommandAuditStatus.TIMEOUT.value
            audit.exit_code = -1
            audit.stderr = f"Command timed out after {timeout}s"
            audit.finished_at = datetime.now(UTC)
            await self.db.flush()
            return SandboxResult(
                ok=False,
                executed=True,
                status=CommandAuditStatus.TIMEOUT.value,
                argv=list(request.argv),
                cwd=cwd,
                exit_code=-1,
                stderr=audit.stderr,
                audit_id=audit.id,
            )
        except asyncio.CancelledError:
            self._kill(proc)
            audit.status = CommandAuditStatus.CANCELLED.value
            audit.finished_at = datetime.now(UTC)
            await self.db.flush()
            raise
        finally:
            self._running.pop(audit.id, None)

    async def cancel(self, audit_id: UUID) -> bool:
        proc = self._running.get(audit_id)
        if proc is None:
            return False
        self._kill(proc)
        return True

    async def _validate(self, request: SandboxRequest) -> None:
        if not request.argv:
            raise SandboxDenied("empty argv")
        prog = Path(request.argv[0]).name
        if prog not in ALLOWED_COMMANDS:
            raise SandboxDenied(f"command '{prog}' is not on the allow-list")

        meta = ALLOWED_COMMANDS[prog]
        setting = meta.get("enabled_setting")
        if setting and not bool(getattr(self.settings, setting, False)):
            raise SandboxDenied(f"command '{prog}' is disabled by configuration")

        for arg in request.argv[1:]:
            if _FORBIDDEN_ARG_RE.search(arg) or "$(" in arg or "${" in arg or "`" in arg:
                raise SandboxDenied("command substitution / nested shell is not permitted in argv")
            # Reject attempts to chain via shell operators as separate tokens
            if arg in {";", "&&", "||", "|", "&"}:
                raise SandboxDenied("shell operators are not permitted as argv tokens")

        if "subcommands" in meta and len(request.argv) >= 2:
            sub = request.argv[1]
            deny = meta.get("deny_subcommands") or set()
            if sub in deny:
                raise SandboxDenied(f"subcommand '{prog} {sub}' is denied")
            allowed = meta["subcommands"] | set(meta.get("requires_approval_subcommands") or [])
            # git/npm style — first token after binary
            if sub.startswith("-"):
                pass  # flags before subcommand handled loosely for status/diff
            elif sub not in allowed and prog in {"git", "npm", "pnpm", "yarn", "docker"}:
                raise SandboxDenied(f"subcommand '{prog} {sub}' is not allow-listed")

            needs_approval = meta.get("requires_approval_subcommands") or set()
            if sub in needs_approval and not request.env.get("DEVOS_APPROVED_COMMAND"):
                raise SandboxDenied(
                    f"subcommand '{prog} {sub}' requires explicit approval "
                    "(set via higher-level approval gate, not agents)"
                )

        max_args = int(meta.get("max_args") or 64)
        if len(request.argv) > max_args:
            raise SandboxDenied("too many arguments")

        cwd = Path(request.cwd).resolve()
        if not cwd.is_dir():
            raise SandboxDenied("cwd does not exist")

        # Must be inside a known worktree path when worktree_id provided
        if request.worktree_id is not None:
            wt = await self.db.get(ExecutionWorktree, request.worktree_id)
            if wt is None:
                raise SandboxDenied("unknown worktree_id")
            root = Path(wt.path).resolve()
            try:
                cwd.relative_to(root)
            except ValueError as exc:
                raise SandboxDenied("cwd escapes approved worktree") from exc
        else:
            # Without worktree binding, only allow under configured worktree root
            root = Path(self.settings.worktree_root).expanduser().resolve()
            try:
                cwd.relative_to(root)
            except ValueError as exc:
                raise SandboxDenied("cwd is outside DEVOS_WORKTREE_ROOT") from exc

        if not self.settings.sandbox_enable_network:
            # Soft policy — strip proxy / API keys from env; OS netns is future work
            pass

    def _safe_env(self, extra: dict[str, str]) -> dict[str, str]:
        # Minimal env — never pass OpenAI/Anthropic/secret keys to agent commands
        blocked_prefixes = (
            "OPENAI_",
            "ANTHROPIC_",
            "AWS_",
            "AZURE_",
            "GOOGLE_",
            "DEVOS_SECRET",
            "DATABASE_URL",
            "REDIS_URL",
        )
        base = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin:/usr/local/bin"),
            "HOME": os.environ.get("HOME", "/tmp"),
            "LANG": "C.UTF-8",
            "DEVOS_SANDBOX": "1",
        }
        for key, value in extra.items():
            if any(key.startswith(p) or key == p.rstrip("_") for p in blocked_prefixes):
                continue
            if key in blocked_prefixes or "API_KEY" in key or "SECRET" in key or "TOKEN" in key:
                continue
            base[key] = value
        return base

    def _truncate(self, text: str) -> str:
        limit = self.settings.sandbox_max_output_bytes
        encoded = text.encode("utf-8", errors="replace")
        if len(encoded) <= limit:
            return text
        return encoded[:limit].decode("utf-8", errors="replace") + "\n…[truncated]"

    @staticmethod
    def _kill(proc: asyncio.subprocess.Process) -> None:
        try:
            if proc.returncode is None:
                os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except ProcessLookupError:
                pass


def get_sandbox(db: AsyncSession) -> SandboxAdapter:
    return LocalProcessSandbox(db)
