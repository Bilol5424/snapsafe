"""Create an incremental, deduplicated snapshot of a directory."""

from __future__ import annotations

import fnmatch
import os
from datetime import datetime, timezone
from dataclasses import dataclass, field
from pathlib import Path

from .repo import Repository, hash_file

# Things almost nobody wants in a backup.
DEFAULT_EXCLUDES = ("__pycache__", "*.pyc", ".DS_Store", ".git")


@dataclass
class BackupStats:
    files: int = 0
    total_bytes: int = 0
    new_blobs: int = 0
    stored_bytes: int = 0   # bytes actually written (new blobs only)
    deduped: int = 0        # files whose content was already stored
    excluded: int = 0
    snapshot_id: str = ""
    errors: list[str] = field(default_factory=list)


def _excluded(rel: str, name: str, patterns: tuple[str, ...]) -> bool:
    for pat in patterns:
        if fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(rel, pat):
            return True
        # match any path component (e.g. exclude a "node_modules" dir anywhere)
        if pat in Path(rel).parts:
            return True
    return False


def _unique_snapshot_id(repo: Repository) -> str:
    """A readable, second-resolution id, disambiguated if two land in one second."""
    base = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    existing = {s["id"] for s in repo.list_snapshots()}
    if base not in existing:
        return base
    n = 1
    while f"{base}-{n}" in existing:
        n += 1
    return f"{base}-{n}"


def create_backup(
    repo: Repository,
    source: str | os.PathLike,
    *,
    excludes: tuple[str, ...] = DEFAULT_EXCLUDES,
    on_file=None,
) -> BackupStats:
    source = Path(source).resolve()
    if not source.is_dir():
        raise NotADirectoryError(f"not a directory: {source}")
    repo.init()
    repo_resolved = repo.path.resolve()

    stats = BackupStats()
    files: list[dict] = []

    for root, dirs, names in os.walk(source):
        root_path = Path(root)
        # never back up the repository into itself
        dirs[:] = [d for d in dirs if (root_path / d).resolve() != repo_resolved]
        # prune excluded directories early
        dirs[:] = [d for d in dirs if not _excluded(str((root_path / d).relative_to(source)), d, excludes)]

        for name in names:
            full = root_path / name
            rel = str(full.relative_to(source))
            if _excluded(rel, name, excludes):
                stats.excluded += 1
                continue
            if full.is_symlink() or not full.is_file():
                continue
            try:
                digest, size = hash_file(full)
                st = full.stat()
                newly = repo.add_blob_from_file(full, digest)
            except OSError as exc:
                stats.errors.append(f"{rel}: {exc}")
                continue

            if newly:
                stats.new_blobs += 1
                stats.stored_bytes += size
            else:
                stats.deduped += 1

            files.append({
                "path": rel,
                "hash": digest,
                "size": size,
                "mtime": st.st_mtime,
                "mode": st.st_mode & 0o777,
            })
            stats.files += 1
            stats.total_bytes += size
            if on_file:
                on_file(rel, newly)

    sid = _unique_snapshot_id(repo)
    manifest = {
        "id": sid,
        "created": datetime.now(timezone.utc).isoformat(),
        "source": str(source),
        "files": sorted(files, key=lambda f: f["path"]),
        "stats": {
            "files": stats.files,
            "total_bytes": stats.total_bytes,
            "new_blobs": stats.new_blobs,
            "stored_bytes": stats.stored_bytes,
            "deduped": stats.deduped,
        },
    }
    repo.write_snapshot(manifest)
    stats.snapshot_id = sid
    return stats
