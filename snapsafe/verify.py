"""Verification — the reason this tool exists.

A backup you have never restored is a guess, not a backup. SnapSafe verifies
two distinct things:

1. **Integrity** — re-hash every stored blob and confirm it still matches its
   address. This catches silent corruption / bit rot on the backup media.

2. **Restorability** — for each snapshot, confirm every file it references is
   present in the store and its bytes hash to the recorded value. Because the
   store is content-addressed, a matching hash is a guarantee that a restore
   would reproduce the original file byte-for-byte. With ``deep=True`` we don't
   take that on faith: we actually restore the snapshot to a temporary
   directory and re-hash what landed on disk.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .repo import Repository, hash_file
from .restore import restore_snapshot


@dataclass
class IntegrityResult:
    checked: int = 0
    corrupt: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.corrupt


@dataclass
class SnapshotResult:
    snapshot_id: str
    files: int = 0
    missing: list[str] = field(default_factory=list)
    mismatched: list[str] = field(default_factory=list)
    deep: bool = False

    @property
    def ok(self) -> bool:
        return not self.missing and not self.mismatched


def verify_integrity(repo: Repository) -> IntegrityResult:
    """Re-hash every blob and confirm it matches its filename."""
    result = IntegrityResult()
    for digest, path in repo.iter_blobs():
        actual, _ = hash_file(path)
        result.checked += 1
        if actual != digest:
            result.corrupt.append(digest)
    return result


def verify_snapshot(repo: Repository, snapshot_id: str | None, *, deep: bool = False) -> SnapshotResult:
    """Confirm a snapshot can be fully and correctly restored."""
    manifest = repo.load_snapshot(snapshot_id)
    res = SnapshotResult(snapshot_id=manifest["id"], files=len(manifest["files"]), deep=deep)

    if deep:
        # Strongest possible proof: actually restore, then re-hash the result.
        with tempfile.TemporaryDirectory(prefix="snapsafe-verify-") as tmp:
            restore_snapshot(repo, manifest["id"], tmp, preserve_meta=False)
            for entry in manifest["files"]:
                dest = Path(tmp) / entry["path"]
                if not dest.is_file():
                    res.missing.append(entry["path"])
                    continue
                actual, size = hash_file(dest)
                if actual != entry["hash"] or size != entry["size"]:
                    res.mismatched.append(entry["path"])
        return res

    # Fast path: verify the referenced blobs in place.
    for entry in manifest["files"]:
        digest = entry["hash"]
        if not repo.has_blob(digest):
            res.missing.append(entry["path"])
            continue
        actual, size = hash_file(repo._blob_path(digest))
        if actual != digest or size != entry["size"]:
            res.mismatched.append(entry["path"])
    return res


def verify_all(repo: Repository, *, deep: bool = False) -> tuple[IntegrityResult, list[SnapshotResult]]:
    integrity = verify_integrity(repo)
    snaps = [verify_snapshot(repo, s["id"], deep=deep) for s in repo.list_snapshots()]
    return integrity, snaps
