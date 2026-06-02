"""SnapSafe command-line interface.

    snapsafe backup    SOURCE --repo REPO   create an incremental snapshot
    snapsafe snapshots        --repo REPO   list snapshots
    snapsafe verify           --repo REPO   prove the backup is restorable
    snapsafe restore          --repo REPO --target DIR   restore a snapshot
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime

from .backup import create_backup, DEFAULT_EXCLUDES
from .repo import Repository
from .restore import restore_snapshot
from .ui import ARROW, CHECK, CROSS, DOT, c, human_size
from .verify import verify_all


def _cmd_backup(args) -> int:
    repo = Repository(args.repo)
    excludes = DEFAULT_EXCLUDES + tuple(args.exclude or ())
    print(f"{ARROW} Backing up {c(args.source, 'bold')} {DOT} repo {c(args.repo, 'dim')}")
    stats = create_backup(repo, args.source, excludes=excludes)
    print(
        f"{CHECK} Snapshot {c(stats.snapshot_id, 'cyan')} "
        f"{DOT} {stats.files} files ({human_size(stats.total_bytes)})"
    )
    print(
        f"  {c('stored', 'green')} {stats.new_blobs} new "
        f"({human_size(stats.stored_bytes)}) {DOT} "
        f"{c('deduped', 'dim')} {stats.deduped} unchanged"
    )
    for err in stats.errors:
        print(f"  {CROSS} {c(err, 'red')}")
    return 0


def _cmd_snapshots(args) -> int:
    repo = Repository(args.repo)
    snaps = repo.list_snapshots()
    if not snaps:
        print(c("No snapshots in this repository.", "dim"))
        return 0
    print(c(f"{'SNAPSHOT':<18} {'WHEN':<20} {'FILES':>7} {'SIZE':>10}  SOURCE", "dim"))
    for s in snaps:
        when = datetime.fromisoformat(s["created"]).strftime("%Y-%m-%d %H:%M")
        st = s["stats"]
        print(
            f"{c(s['id'], 'cyan'):<18} {when:<20} "
            f"{st['files']:>7} {human_size(st['total_bytes']):>10}  {c(s['source'], 'dim')}"
        )
    return 0


def _cmd_verify(args) -> int:
    repo = Repository(args.repo)
    if not repo.exists:
        print(f"{CROSS} No repository at {args.repo}")
        return 2

    label = "deep restore" if args.deep else "checksum"
    print(f"{ARROW} Verifying {c(args.repo, 'bold')} ({label})\n")

    integrity, snaps = verify_all(repo, deep=args.deep)

    if integrity.ok:
        print(f"{CHECK} Store integrity {DOT} {integrity.checked} blobs intact")
    else:
        print(f"{CROSS} {c('Store integrity FAILED', 'red', 'bold')} "
              f"{DOT} {len(integrity.corrupt)}/{integrity.checked} blobs corrupt")
        for d in integrity.corrupt[:10]:
            print(f"    {c(d, 'red')}")

    print()
    all_ok = integrity.ok
    for s in snaps:
        if s.ok:
            mode = "restored & matched" if s.deep else "all blobs present & valid"
            print(f"{CHECK} {c(s.snapshot_id, 'cyan')} {DOT} {s.files} files {DOT} {mode}")
        else:
            all_ok = False
            print(f"{CROSS} {c(s.snapshot_id, 'red', 'bold')} {DOT} "
                  f"{len(s.missing)} missing, {len(s.mismatched)} corrupt")
            for p in (s.missing + s.mismatched)[:10]:
                print(f"    {c(p, 'red')}")

    print()
    if all_ok:
        print(c(f"{CHECK} This backup is restorable.", "green", "bold"))
        return 0
    print(c(f"{CROSS} This backup is NOT fully restorable.", "red", "bold"))
    return 1


def _cmd_restore(args) -> int:
    repo = Repository(args.repo)
    print(f"{ARROW} Restoring {c(args.snapshot or 'latest', 'cyan')} {ARROW} {c(args.target, 'bold')}")
    stats = restore_snapshot(repo, args.snapshot, args.target)
    if stats.missing_blobs:
        print(f"{CROSS} {len(stats.missing_blobs)} files could not be restored (missing blobs)")
        for p in stats.missing_blobs[:10]:
            print(f"    {c(p, 'red')}")
        return 1
    print(f"{CHECK} Restored {stats.restored} files ({human_size(stats.bytes_written)})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="snapsafe", description="Verified, incremental backups.")
    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("backup", help="create an incremental snapshot")
    b.add_argument("source")
    b.add_argument("--repo", required=True)
    b.add_argument("--exclude", action="append", help="glob to skip (repeatable)")
    b.set_defaults(func=_cmd_backup)

    s = sub.add_parser("snapshots", help="list snapshots")
    s.add_argument("--repo", required=True)
    s.set_defaults(func=_cmd_snapshots)

    v = sub.add_parser("verify", help="prove the backup is restorable")
    v.add_argument("--repo", required=True)
    v.add_argument("--deep", action="store_true", help="restore to a temp dir and re-hash")
    v.set_defaults(func=_cmd_verify)

    r = sub.add_parser("restore", help="restore a snapshot to a directory")
    r.add_argument("--repo", required=True)
    r.add_argument("--target", required=True)
    r.add_argument("--snapshot", help="snapshot id (default: latest)")
    r.set_defaults(func=_cmd_restore)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, NotADirectoryError) as exc:
        print(f"{CROSS} {c(str(exc), 'red')}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
