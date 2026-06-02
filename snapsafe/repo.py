"""The on-disk repository.

SnapSafe stores file *contents* addressed by their SHA-256 hash (a
"content-addressed store"). Two consequences fall out of this for free:

* **Deduplication** — identical files, whether in the same backup or across
  many snapshots, are stored exactly once.
* **Incrementality** — a new backup only writes blobs whose hash isn't already
  present, so unchanged files cost nothing.

A *snapshot* is just a JSON manifest mapping paths to the hashes of their
contents, plus metadata. Restoring is reassembling files from those blobs.

Layout::

    repo/
      blobs/<aa>/<full-sha256>     file contents, sharded by first 2 hex chars
      snapshots/<id>.json          one manifest per backup
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

CHUNK = 1 << 16  # 64 KiB streaming chunks


def hash_file(path: str | os.PathLike) -> tuple[str, int]:
    """Return (sha256_hex, size_bytes) for a file, streamed so big files are fine."""
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Repository:
    def __init__(self, path: str | os.PathLike) -> None:
        self.path = Path(path)
        self.blobs = self.path / "blobs"
        self.snaps = self.path / "snapshots"

    def init(self) -> None:
        self.blobs.mkdir(parents=True, exist_ok=True)
        self.snaps.mkdir(parents=True, exist_ok=True)

    @property
    def exists(self) -> bool:
        return self.blobs.is_dir() and self.snaps.is_dir()

    # ---- blobs ------------------------------------------------------
    def _blob_path(self, digest: str) -> Path:
        return self.blobs / digest[:2] / digest

    def has_blob(self, digest: str) -> bool:
        return self._blob_path(digest).is_file()

    def add_blob_from_file(self, src: str | os.PathLike, digest: str) -> bool:
        """Copy a file's bytes into the store under its hash. Returns True if newly written."""
        dest = self._blob_path(digest)
        if dest.exists():
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp")
        with open(src, "rb") as fin, open(tmp, "wb") as fout:
            while chunk := fin.read(CHUNK):
                fout.write(chunk)
        os.replace(tmp, dest)  # atomic
        return True

    def read_blob(self, digest: str) -> bytes:
        return self._blob_path(digest).read_bytes()

    def open_blob(self, digest: str):
        return open(self._blob_path(digest), "rb")

    def iter_blobs(self):
        """Yield (digest, path) for every stored blob."""
        if not self.blobs.is_dir():
            return
        for shard in sorted(self.blobs.iterdir()):
            if shard.is_dir():
                for blob in sorted(shard.iterdir()):
                    if blob.is_file() and not blob.name.endswith(".tmp"):
                        yield blob.name, blob

    # ---- snapshots --------------------------------------------------
    def write_snapshot(self, manifest: dict) -> str:
        self.snaps.mkdir(parents=True, exist_ok=True)
        sid = manifest["id"]
        (self.snaps / f"{sid}.json").write_text(json.dumps(manifest, indent=2))
        return sid

    def list_snapshots(self) -> list[dict]:
        if not self.snaps.is_dir():
            return []
        out = []
        for f in self.snaps.glob("*.json"):
            out.append(json.loads(f.read_text()))
        # chronological order; "created" has microsecond precision so it is
        # reliable even when several snapshots share an id second.
        out.sort(key=lambda s: s.get("created", s["id"]))
        return out

    def load_snapshot(self, sid: str | None) -> dict:
        """Load a snapshot by id, or the most recent one if id is None."""
        snaps = self.list_snapshots()
        if not snaps:
            raise FileNotFoundError("repository has no snapshots")
        if sid is None:
            return snaps[-1]
        for s in snaps:
            if s["id"] == sid:
                return s
        raise FileNotFoundError(f"no snapshot with id {sid!r}")
