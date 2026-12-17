"""Worktree-scoped filesystem operations with path jail.

Defense in depth against path traversal and symlink escapes.
Process-level only — not equivalent to container/VM isolation.
"""

from __future__ import annotations

import os
from pathlib import Path


class FsOpsError(Exception):
    pass


class PathEscapeError(FsOpsError):
    pass


def _reject_dangerous_relative(relative_path: str) -> str:
    if not relative_path or not str(relative_path).strip():
        raise PathEscapeError("empty path")
    if "\x00" in relative_path:
        raise PathEscapeError("null byte in path")
    # Normalize separators; reject absolute paths and drive letters
    raw = relative_path.strip().replace("\\", "/")
    if raw.startswith("/") or raw.startswith("~") or (len(raw) > 1 and raw[1] == ":"):
        raise PathEscapeError("absolute paths are not allowed")
    parts = [p for p in Path(raw).parts if p not in (".",)]
    if any(p == ".." for p in parts):
        raise PathEscapeError("path traversal is not allowed")
    if any(p == "" for p in parts):
        raise PathEscapeError("invalid path")
    return "/".join(parts)


def _assert_under_root(root: Path, candidate: Path) -> None:
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise PathEscapeError("path escapes worktree") from exc


def resolve_in_worktree(
    worktree_root: str | Path,
    relative_path: str,
    *,
    follow_symlinks: bool = False,
) -> Path:
    """Resolve a relative path inside the worktree.

    By default does NOT follow the final symlink (O_NOFOLLOW-style) so writes
    cannot clobber targets outside the worktree via planted symlinks.
    Intermediate symlink components that resolve outside the root are rejected.
    """
    root = Path(worktree_root).resolve()
    if not root.is_dir():
        raise PathEscapeError("worktree root is not a directory")

    rel = _reject_dangerous_relative(relative_path)
    # Walk components without following escapes
    current = root
    parts = Path(rel).parts
    for i, part in enumerate(parts):
        nxt = current / part
        is_last = i == len(parts) - 1
        if nxt.is_symlink():
            # Resolve the symlink target and ensure it stays inside root
            try:
                target = nxt.resolve(strict=False)
            except (OSError, RuntimeError) as exc:
                raise PathEscapeError("cannot resolve symlink") from exc
            _assert_under_root(root, target)
            if is_last and not follow_symlinks:
                # Operate on the symlink node itself only when allowed; for
                # content IO we require a real file under the root.
                raise PathEscapeError("refusing to follow final-path symlink")
            current = target if not is_last else nxt
        else:
            if nxt.exists():
                try:
                    resolved = nxt.resolve(strict=True)
                except OSError as exc:
                    raise PathEscapeError("cannot resolve path") from exc
                _assert_under_root(root, resolved)
                current = resolved
            else:
                # Parent must exist and stay inside root; file may be created
                parent = current.resolve()
                _assert_under_root(root, parent)
                current = parent / part
                _assert_under_root(root, current.resolve(strict=False))
    _assert_under_root(root, current.resolve(strict=False))
    return current


def read_file(worktree_root: str | Path, relative_path: str, *, max_bytes: int = 256_000) -> str:
    # Reads may follow a final symlink only if the target remains inside the worktree.
    root = Path(worktree_root).resolve()
    rel = _reject_dangerous_relative(relative_path)
    path = (root / rel)
    if path.is_symlink():
        target = path.resolve(strict=False)
        _assert_under_root(root, target)
        path = target
    else:
        path = resolve_in_worktree(worktree_root, relative_path, follow_symlinks=False)
        if path.is_symlink():
            target = path.resolve(strict=False)
            _assert_under_root(root, target)
            path = target
    if not path.is_file():
        raise FsOpsError(f"file not found: {relative_path}")
    # Open without following a replaced symlink (best-effort)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        data = os.read(fd, max_bytes + 1)
    finally:
        os.close(fd)
    if len(data) > max_bytes:
        raise FsOpsError("file too large")
    return data.decode("utf-8", errors="replace")


def write_file(
    worktree_root: str | Path,
    relative_path: str,
    content: str,
    *,
    create: bool = True,
) -> dict:
    root = Path(worktree_root).resolve()
    rel = _reject_dangerous_relative(relative_path)
    path = root / rel

    # Refuse writing through an existing symlink (even if target is inside).
    if path.exists() or path.is_symlink():
        if path.is_symlink():
            raise PathEscapeError("refusing to write through symlink")
        path = resolve_in_worktree(worktree_root, relative_path, follow_symlinks=False)
    else:
        # Ensure parent chain has no escaping symlinks
        parent_rel = str(Path(rel).parent) if Path(rel).parent != Path(".") else ""
        if parent_rel and parent_rel != ".":
            parent = resolve_in_worktree(worktree_root, parent_rel, follow_symlinks=False)
        else:
            parent = root
        if not parent.is_dir():
            parent.mkdir(parents=True, exist_ok=True)
            parent = parent.resolve()
            _assert_under_root(root, parent)
        path = parent / Path(rel).name
        _assert_under_root(root, path.resolve(strict=False))

    existed = path.exists() and not path.is_symlink()
    if path.is_symlink():
        raise PathEscapeError("refusing to write through symlink")
    if existed and path.is_dir():
        raise FsOpsError("path is a directory")
    if not existed and not create:
        raise FsOpsError("file does not exist")

    path.parent.mkdir(parents=True, exist_ok=True)
    # O_NOFOLLOW when replacing an existing file
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o644)
    try:
        os.write(fd, content.encode("utf-8"))
    finally:
        os.close(fd)
    return {
        "path": relative_path,
        "action": "modify" if existed else "create",
        "bytes": len(content.encode("utf-8")),
    }


def delete_file(worktree_root: str | Path, relative_path: str) -> dict:
    root = Path(worktree_root).resolve()
    rel = _reject_dangerous_relative(relative_path)
    path = root / rel
    if path.is_symlink():
        # Delete the symlink node only if its name is inside the worktree (always true
        # for root/rel), but refuse if it is a dangling escape attempt via tricky names.
        _assert_under_root(root, path.parent.resolve())
        path.unlink()
        return {"path": relative_path, "action": "delete", "symlink": True}
    path = resolve_in_worktree(worktree_root, relative_path, follow_symlinks=False)
    if not path.exists():
        raise FsOpsError(f"file not found: {relative_path}")
    if path.is_dir():
        raise FsOpsError("refusing to delete directories via fs_delete")
    path.unlink()
    return {"path": relative_path, "action": "delete"}
