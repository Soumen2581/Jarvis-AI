"""Allow-list sandbox for approved commands inside worktrees.

Primary security: explicit command allow-list + argv validation + cwd jail.
Never uses shell=True. Never exposes credentials via inherited env secrets.

Adapters:
- LocalProcessSandbox — process-level jail (dev / explicitly selected)
- DockerSandbox — container isolation with network disabled by default
"""

from __future__ import annotations

import asyncio
import os
import re
import signal
import shutil
import sys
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
from app.services.resource_limits import make_rlimit_preexec

# Reject argv elements that attempt nested shell/command substitution.
# Plain `;` inside a single argv (e.g. python -c code) is safe with shell=False.
_FORBIDDEN_ARG_RE = re.compile(
    r"(\$\(|`|\n|\r|<\(|>\()",
)

# Allow-listed program names → optional argv constraints
ALLOWED_COMMANDS: dict[str, dict[str, Any]] = {
    "git": {
        "subcommands": {
            "status",
            "diff",
            "log",
            "show",
            "rev-parse",
            "add",
            "commit",
            "checkout",
            "branch",
            "reset",
            "clean",
            "worktree",
        },
        "requires_approval_subcommands": {"commit", "reset", "clean", "checkout", "worktree"},
        "deny_subcommands": {"push", "remote", "config", "credential", "clone"},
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


def _truncate(text: str, limit: int) -> str:
    encoded = text.encode("utf-8", errors="replace")
    if len(encoded) <= limit:
        return text
    return encoded[:limit].decode("utf-8", errors="replace") + "\n…[truncated]"


def _safe_env(settings: Settings, extra: dict[str, str]) -> dict[str, str]:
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
    blocked_exact = {
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
        "SSH_AUTH_SOCK",
        "DOCKER_HOST",
    }
    # Keep host PATH so allow-listed tools (python3, pytest, node) resolve,
    # but never inherit secrets (filtered below). Prefer the API interpreter dir.
    path_parts = [
        str(Path(sys.executable).resolve().parent),
        os.environ.get("PATH", "/usr/bin:/bin:/usr/local/bin"),
    ]
    base = {
        "PATH": os.pathsep.join(p for p in path_parts if p),
        "HOME": "/tmp",
        "LANG": "C.UTF-8",
        "DEVOS_SANDBOX": "1",
    }
    if not settings.sandbox_enable_network:
        base["DEVOS_NETWORK"] = "disabled"
    for key, value in extra.items():
        if key in blocked_exact:
            continue
        if any(key.startswith(p) or key == p.rstrip("_") for p in blocked_prefixes):
            continue
        if key in blocked_prefixes or "API_KEY" in key or "SECRET" in key or "TOKEN" in key:
            continue
        if not settings.sandbox_enable_network and "PROXY" in key.upper():
            continue
        base[key] = value
    return base


def _validate_git_path_flags(argv: list[str], root: Path) -> None:
    dangerous = {"-C", "--git-dir", "--work-tree"}
    i = 1
    while i < len(argv):
        arg = argv[i]
        key = arg.split("=", 1)[0]
        if key in dangerous or arg.startswith("--git-dir=") or arg.startswith("--work-tree="):
            if "=" in arg:
                path_s = arg.split("=", 1)[1]
            else:
                if i + 1 >= len(argv):
                    raise SandboxDenied(f"git {arg} missing path argument")
                path_s = argv[i + 1]
                i += 1
            try:
                path = Path(path_s).resolve()
                path.relative_to(root)
            except Exception as exc:  # noqa: BLE001
                raise SandboxDenied(f"git path flag escapes worktree: {arg}") from exc
        i += 1


async def validate_sandbox_request(
    db: AsyncSession,
    settings: Settings,
    request: SandboxRequest,
) -> Path:
    """Shared argv/cwd validation. Returns resolved worktree root."""
    if not request.argv:
        raise SandboxDenied("empty argv")
    prog = Path(request.argv[0]).name
    if prog not in ALLOWED_COMMANDS:
        raise SandboxDenied(f"command '{prog}' is not on the allow-list")

    meta = ALLOWED_COMMANDS[prog]
    setting = meta.get("enabled_setting")
    if setting and not bool(getattr(settings, setting, False)):
        raise SandboxDenied(f"command '{prog}' is disabled by configuration")

    for arg in request.argv[1:]:
        if _FORBIDDEN_ARG_RE.search(arg) or "$(" in arg or "${" in arg or "`" in arg:
            raise SandboxDenied("command substitution / nested shell is not permitted in argv")
        if arg in {";", "&&", "||", "|", "&"}:
            raise SandboxDenied("shell operators are not permitted as argv tokens")

    if "subcommands" in meta and len(request.argv) >= 2:
        sub = request.argv[1]
        deny = meta.get("deny_subcommands") or set()
        if sub in deny:
            raise SandboxDenied(f"subcommand '{prog} {sub}' is denied")
        allowed = meta["subcommands"] | set(meta.get("requires_approval_subcommands") or [])
        if sub.startswith("-"):
            pass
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

    if request.worktree_id is not None:
        wt = await db.get(ExecutionWorktree, request.worktree_id)
        if wt is None:
            raise SandboxDenied("unknown worktree_id")
        root = Path(wt.path).resolve()
        try:
            cwd.relative_to(root)
        except ValueError as exc:
            raise SandboxDenied("cwd escapes approved worktree") from exc
    else:
        root = Path(settings.worktree_root).expanduser().resolve()
        try:
            cwd.relative_to(root)
        except ValueError as exc:
            raise SandboxDenied("cwd is outside DEVOS_WORKTREE_ROOT") from exc

    if prog == "git":
        _validate_git_path_flags(request.argv, root)

    return root


def _kill_process_group(proc: asyncio.subprocess.Process) -> None:
    """Kill the process and all descendants via process group."""
    try:
        if proc.returncode is None and proc.pid:
            os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.kill()
        except ProcessLookupError:
            pass


class LocalProcessSandbox(SandboxAdapter):
    """Process-level jail: cwd must be inside an approved worktree path.

    This is NOT container isolation. Use DockerSandbox (SANDBOX_BACKEND=docker)
    when network/filesystem namespace isolation is required.
    """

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
            "resource_limits": {
                "max_memory_mb": self.settings.sandbox_max_memory_mb,
                "max_cpus": self.settings.sandbox_max_cpus,
                "max_pids": self.settings.sandbox_max_pids,
                "max_output_bytes": self.settings.sandbox_max_output_bytes,
                "default_timeout_seconds": self.settings.sandbox_default_timeout_seconds,
            },
            "note": (
                "LocalProcessSandbox jails cwd to worktrees, uses argv allow-lists, "
                "applies rlimits, and kills process groups on cancel/timeout. "
                "It does NOT provide container/network namespace isolation."
            ),
            "limitations": [
                "Not a container/VM sandbox",
                "Network namespace is not applied (proxy/env stripped only)",
                "RLIMIT_NPROC is opt-in (SANDBOX_ENFORCE_NPROC); Docker --pids-limit is preferred",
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
            await validate_sandbox_request(self.db, self.settings, request)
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

        env = _safe_env(self.settings, request.env)
        timeout = audit.timeout_seconds
        cwd = str(Path(request.cwd).resolve())
        preexec = make_rlimit_preexec(
            max_memory_mb=self.settings.sandbox_max_memory_mb,
            max_cpu_seconds=max(1, int(timeout)),
            max_pids=self.settings.sandbox_max_pids,
            enforce_nproc=self.settings.sandbox_enforce_nproc,
        )

        try:
            proc = await asyncio.create_subprocess_exec(
                *request.argv,
                cwd=cwd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
                start_new_session=True,
                preexec_fn=preexec,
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
            stdout = _truncate(
                stdout_b.decode("utf-8", errors="replace"),
                self.settings.sandbox_max_output_bytes,
            )
            stderr = _truncate(
                stderr_b.decode("utf-8", errors="replace"),
                self.settings.sandbox_max_output_bytes,
            )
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
            _kill_process_group(proc)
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
            _kill_process_group(proc)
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
        _kill_process_group(proc)
        return True


class DockerSandbox(SandboxAdapter):
    """Container-backed sandbox: network off by default, worktree-only mount.

    Requires Docker CLI on the host. Does not mount Docker socket, home, or
    credential directories into the container.
    """

    def __init__(self, db: AsyncSession, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self._running: dict[UUID, asyncio.subprocess.Process] = {}
        self._container_ids: dict[UUID, str] = {}

    def describe(self) -> dict[str, Any]:
        network = "bridge" if self.settings.sandbox_enable_network else "none"
        return {
            "adapter": "docker",
            "shell": False,
            "network_enabled": self.settings.sandbox_enable_network,
            "network_mode": network,
            "docker_enabled": True,
            "image": self.settings.sandbox_docker_image,
            "user": self.settings.sandbox_docker_user,
            "allowed_commands": sorted(ALLOWED_COMMANDS.keys()),
            "resource_limits": {
                "max_memory_mb": self.settings.sandbox_max_memory_mb,
                "max_cpus": self.settings.sandbox_max_cpus,
                "max_pids": self.settings.sandbox_max_pids,
                "max_output_bytes": self.settings.sandbox_max_output_bytes,
                "default_timeout_seconds": self.settings.sandbox_default_timeout_seconds,
            },
            "note": (
                "DockerSandbox runs allow-listed commands in an ephemeral container. "
                "Only the execution worktree is bind-mounted. Network is disabled "
                "unless SANDBOX_ENABLE_NETWORK=true (explicit capability)."
            ),
            "limitations": [
                "Requires Docker daemon availability",
                "Host kernel still shared with containers",
                "Image must contain required tool binaries",
            ],
        }

    async def run(self, request: SandboxRequest) -> SandboxResult:
        if shutil.which("docker") is None:
            return SandboxResult(
                ok=False,
                executed=False,
                status=CommandAuditStatus.FAILED.value,
                argv=list(request.argv),
                cwd=request.cwd,
                denial_reason="docker CLI not available on host",
                exit_code=127,
            )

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
            root = await validate_sandbox_request(self.db, self.settings, request)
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

        # Nested docker inside the sandbox is never allowed as the guest command.
        if Path(request.argv[0]).name == "docker":
            audit.status = CommandAuditStatus.DENIED.value
            audit.denial_reason = "docker command cannot run inside DockerSandbox"
            audit.finished_at = datetime.now(UTC)
            await self.db.flush()
            return SandboxResult(
                ok=False,
                executed=False,
                status=CommandAuditStatus.DENIED.value,
                argv=list(request.argv),
                cwd=request.cwd,
                denial_reason=audit.denial_reason,
                audit_id=audit.id,
            )

        network_enabled = bool(
            self.settings.sandbox_enable_network
            and request.env.get("DEVOS_APPROVED_NETWORK") == "1"
        )
        env = _safe_env(self.settings, request.env)
        timeout = audit.timeout_seconds
        cwd = Path(request.cwd).resolve()
        container_name = f"devos-sbx-{audit.id.hex[:12]}"

        try:
            rel = cwd.relative_to(root.resolve())
            workdir = f"/work/{rel.as_posix()}" if str(rel) != "." else "/work"
        except ValueError:
            workdir = "/work"

        network = "bridge" if network_enabled else "none"
        docker_cmd = [
            "docker",
            "run",
            "--rm",
            "-i",
            f"--network={network}",
            f"--user={self.settings.sandbox_docker_user}",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            f"--memory={self.settings.sandbox_max_memory_mb}m",
            f"--cpus={self.settings.sandbox_max_cpus}",
            f"--pids-limit={self.settings.sandbox_max_pids}",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "-v",
            f"{root.resolve()}:/work:rw",
            "-w",
            workdir,
            "--name",
            container_name,
        ]
        for key, value in env.items():
            docker_cmd.extend(["-e", f"{key}={value}"])
        docker_cmd.append(self.settings.sandbox_docker_image)
        # Resolve host binary name to PATH lookup inside container
        guest_argv = [Path(request.argv[0]).name, *request.argv[1:]]
        docker_cmd.extend(guest_argv)

        self._container_ids[audit.id] = container_name
        try:
            proc = await asyncio.create_subprocess_exec(
                *docker_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
            )
        except FileNotFoundError:
            audit.status = CommandAuditStatus.FAILED.value
            audit.stderr = "docker executable not found"
            audit.exit_code = 127
            audit.finished_at = datetime.now(UTC)
            await self.db.flush()
            self._container_ids.pop(audit.id, None)
            return SandboxResult(
                ok=False,
                executed=False,
                status=audit.status,
                argv=list(request.argv),
                cwd=str(cwd),
                exit_code=127,
                stderr=audit.stderr,
                audit_id=audit.id,
                extra={"adapter": "docker"},
            )

        self._running[audit.id] = proc
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
            status = (
                CommandAuditStatus.SUCCEEDED.value
                if proc.returncode == 0
                else CommandAuditStatus.FAILED.value
            )
            stdout = _truncate(
                stdout_b.decode("utf-8", errors="replace"),
                self.settings.sandbox_max_output_bytes,
            )
            stderr = _truncate(
                stderr_b.decode("utf-8", errors="replace"),
                self.settings.sandbox_max_output_bytes,
            )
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
                cwd=str(cwd),
                exit_code=proc.returncode,
                stdout=stdout,
                stderr=stderr,
                audit_id=audit.id,
                extra={
                    "adapter": "docker",
                    "network_mode": network,
                    "container_name": container_name,
                },
            )
        except TimeoutError:
            await self._force_stop_container(container_name)
            _kill_process_group(proc)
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
                cwd=str(cwd),
                exit_code=-1,
                stderr=audit.stderr,
                audit_id=audit.id,
                extra={"adapter": "docker"},
            )
        except asyncio.CancelledError:
            await self._force_stop_container(container_name)
            _kill_process_group(proc)
            audit.status = CommandAuditStatus.CANCELLED.value
            audit.finished_at = datetime.now(UTC)
            await self.db.flush()
            raise
        finally:
            self._running.pop(audit.id, None)
            self._container_ids.pop(audit.id, None)

    async def cancel(self, audit_id: UUID) -> bool:
        name = self._container_ids.get(audit_id)
        if name:
            await self._force_stop_container(name)
        proc = self._running.get(audit_id)
        if proc is None and name is None:
            return False
        if proc is not None:
            _kill_process_group(proc)
        return True

    @staticmethod
    async def _force_stop_container(name: str) -> None:
        try:
            stop = await asyncio.create_subprocess_exec(
                "docker",
                "rm",
                "-f",
                name,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(stop.wait(), timeout=10)
        except Exception:  # noqa: BLE001
            pass


def get_sandbox(db: AsyncSession, settings: Settings | None = None) -> SandboxAdapter:
    cfg = settings or get_settings()
    backend = (cfg.sandbox_backend or "local_process").strip().lower()
    if backend in {"docker", "container"}:
        return DockerSandbox(db, cfg)
    return LocalProcessSandbox(db, cfg)
