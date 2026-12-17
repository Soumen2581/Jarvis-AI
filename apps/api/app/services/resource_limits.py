"""OS / container resource limit helpers for sandbox execution."""

from __future__ import annotations

import resource
import sys
from typing import Callable


def make_rlimit_preexec(
    *,
    max_memory_mb: int,
    max_cpu_seconds: int,
    max_pids: int,
    enforce_nproc: bool = False,
) -> Callable[[], None]:
    """Return a preexec_fn that applies soft/hard rlimits in the child process.

    RLIMIT_NPROC is per-user and shared with the host process tree. Enabling it
    with a low ceiling easily causes EAGAIN under pytest/Docker. Prefer Docker
    `--pids-limit` for reliable process-count enforcement; local NPROC is opt-in.
    """

    memory_bytes = max(1, int(max_memory_mb)) * 1024 * 1024
    cpu_seconds = max(1, int(max_cpu_seconds))
    nproc = max(1, int(max_pids))
    # On macOS, leave headroom above current process count when opting in.
    if enforce_nproc and sys.platform == "darwin":
        nproc = max(nproc, 256)

    def _apply() -> None:
        try:
            resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
        except (ValueError, OSError):
            pass
        try:
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        except (ValueError, OSError):
            pass
        if enforce_nproc:
            try:
                resource.setrlimit(resource.RLIMIT_NPROC, (nproc, nproc))
            except (ValueError, OSError, AttributeError):
                pass
        try:
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        except (ValueError, OSError):
            pass

    return _apply
