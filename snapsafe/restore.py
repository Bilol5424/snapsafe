"""Reassemble files from a snapshot manifest."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .repo import Repository, CHUNK


@dataclass
class RestoreStats:
    restored: int = 0
    bytes_written: int = 0
    missing_blobs: list[str] = field(default_factory=list)


def restore_snapshot(
    repo: Repository,
    snapshot_id: str | None,
    target: str | os.PathLike,
    *,
    preserve_meta: bool = True,
) -> RestoreStats:
    manifest = repo.load_snapshot(snapshot_id)
    target = Path(target)
    target.mkdir(parents=True, exist_ok=True)

    stats = RestoreStats()
    for entry in manifest["files"]:
        digest = entry["hash"]
        if not repo.has_blob(digest):
            stats.missing_blobs.append(entry["path"])
            continue
        dest = target / entry["path"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        with repo.open_blob(digest) as fin, open(dest, "wb") as fout:
            while chunk := fin.read(CHUNK):
                fout.write(chunk)
                stats.bytes_written += len(chunk)
        if preserve_meta:
            try:
                os.chmod(dest, entry.get("mode", 0o644))
                if "mtime" in entry:
                    os.utime(dest, (entry["mtime"], entry["mtime"]))
            except OSError:
                pass
        stats.restored += 1
    return stats
