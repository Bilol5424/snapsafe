# SnapSafe

**Incremental, deduplicated backups that prove they can be restored.**
Zero dependencies — just Python.

![SnapSafe verifying a backup](docs/hero.svg)

> A backup you've never restored is a guess, not a backup.

Most backup scripts copy your files and call it done. They never check whether
the copy is actually intact, or whether you could really get your data back.
SnapSafe's headline command is `verify`: it re-hashes every stored block to
catch silent corruption, and — with `--deep` — actually restores each snapshot
to a temporary directory and re-hashes the result, so "restorable" is a fact,
not a hope.

## What you get

- **Real incremental backups.** Files are stored by the SHA-256 of their
  contents (a content-addressed store). A second backup only writes blocks that
  are genuinely new, so re-running it on an unchanged tree writes **nothing**.
- **Automatic deduplication.** Identical files — copies, or the same file across
  many snapshots — are stored exactly once.
- **Verifiable restores.** `verify` proves integrity and restorability and exits
  non-zero if anything is wrong, so it drops straight into a cron job or CI.
- **Honest restores.** Point `restore` at any snapshot (or the latest) and get
  your files back with their permissions and timestamps.
- **No dependencies, no daemon, no cloud.** One Python package. Your backup
  repository is just `blobs/` and `snapshots/` on disk — inspectable and boring,
  which is exactly what you want from a backup format.

## Quick start

Requires **Python 3.10+**.

```bash
git clone https://github.com/<you>/snapsafe.git
cd snapsafe

# Back up a folder into a repository
python -m snapsafe backup ~/Documents --repo /backups/docs

# See what's stored
python -m snapsafe snapshots --repo /backups/docs

# Prove the backup is restorable (use in cron / CI — exits 1 on any problem)
python -m snapsafe verify --repo /backups/docs --deep

# Restore the latest snapshot somewhere safe
python -m snapsafe restore --repo /backups/docs --target ~/restored
```

Exclude noise with repeatable `--exclude` globs (a few defaults like
`__pycache__`, `*.pyc`, `.git` and `.DS_Store` are skipped automatically):

```bash
python -m snapsafe backup ~/project --repo /backups/proj \
  --exclude "node_modules" --exclude "*.log"
```

## Why content-addressing

Because a file lives under the hash of its bytes, three useful properties come
for free:

| Property        | How it happens                                                        |
|-----------------|-----------------------------------------------------------------------|
| Incremental     | New backup skips any block whose hash already exists.                 |
| Deduplicated    | Same bytes ⇒ same hash ⇒ one copy, no matter how many times it appears. |
| Self-verifying  | If a block's bytes still hash to its name, it is provably uncorrupted. |

## The two things `verify` checks

1. **Store integrity** — re-hash every block and confirm it still matches its
   address. Catches bit rot and media failure.
2. **Restorability** — for each snapshot, confirm every referenced block is
   present and valid. With `--deep`, SnapSafe restores the whole snapshot to a
   temp directory and re-hashes what landed on disk — the strongest proof short
   of restoring for real.

If a block is corrupted or missing, `verify` names the affected files and exits
non-zero.

## Project layout

```
snapsafe/
├── repo.py      # content-addressed store: blobs + snapshot manifests
├── backup.py    # walk a tree, store new blocks, write a manifest
├── restore.py   # reassemble files from a snapshot
├── verify.py    # integrity + restorability proofs  ← the point of the tool
├── ui.py        # tiny ANSI helpers (respects NO_COLOR / pipes)
└── __main__.py  # CLI
tests/           # dedup, incremental, restore round-trip, corruption detection
```

## Tests

```bash
python -m unittest discover -s tests -v
```

The suite covers deduplication, true incrementality, a byte-for-byte restore
round-trip, and — importantly — that corruption and missing blocks are detected.

## Automating it

`verify` is built to be scripted. A nightly cron entry that backs up and then
fails loudly if the backup isn't restorable:

```bash
0 2 * * *  snapsafe backup ~/Documents --repo /backups/docs && \
           snapsafe verify --repo /backups/docs || \
           echo "SnapSafe: backup verification FAILED" | mail -s alert you@example.com
```

## Roadmap

- `prune` with retention policies (keep daily/weekly/monthly)
- Optional `restore --verify` to re-check each file as it's written
- Compression and at-rest encryption of blocks
- Restore a single file or subtree by path

## License

MIT — see [LICENSE](LICENSE).
