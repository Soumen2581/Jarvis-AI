"""Worktree-scoped filesystem operations with path jail."""

from __future__ import annotations

from pathlib import Path


class FsOpsError(Exception):
    pass


class PathEscapeError(FsOpsError):
    pass


def resolve_in_worktree(worktree_root: str | Path, relative_path: str) -> Path:
    root = Path(worktree_root).resolve()
    # Disallow absolute paths and parent traversal
    rel = relative_path.strip().lstrip("/")
    if not rel or rel.startswith("..") or "/../" in f"/{rel}/" or "\\" in rel:
        # Still allow normal nested paths; block .. segments
        parts = Path(rel).parts
        if any(p == ".." for p in parts):
            raise PathEscapeError("path traversal is not allowed")
    candidate = (root / rel).resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise PathEscapeError("path escapes worktree") from exc
    return candidate


def read_file(worktree_root: str | Path, relative_path: str, *, max_bytes: int = 256_000) -> str:
    path = resolve_in_worktree(worktree_root, relative_path)
    if not path.is_file():
        raise FsOpsError(f"file not found: {relative_path}")
    data = path.read_bytes()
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
    path = resolve_in_worktree(worktree_root, relative_path)
    existed = path.exists()
    if existed and path.is_dir():
        raise FsOpsError("path is a directory")
    if not existed and not create:
        raise FsOpsError("file does not exist")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return {
        "path": relative_path,
        "action": "modify" if existed else "create",
        "bytes": len(content.encode("utf-8")),
    }


def delete_file(worktree_root: str | Path, relative_path: str) -> dict:
    path = resolve_in_worktree(worktree_root, relative_path)
    if not path.exists():
        raise FsOpsError(f"file not found: {relative_path}")
    if path.is_dir():
        raise FsOpsError("refusing to delete directories via fs_delete")
    path.unlink()
    return {"path": relative_path, "action": "delete"}
