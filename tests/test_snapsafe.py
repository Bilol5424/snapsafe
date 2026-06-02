"""Run with:  python -m unittest discover -s tests -v"""

import os
import tempfile
import unittest
from pathlib import Path

from snapsafe.backup import create_backup
from snapsafe.repo import Repository, hash_file
from snapsafe.restore import restore_snapshot
from snapsafe.verify import verify_integrity, verify_snapshot


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.src = self.root / "src"
        self.repo_dir = self.root / "repo"
        self.src.mkdir()
        (self.src / "a.txt").write_text("hello world")
        (self.src / "b.txt").write_text("hello world")  # identical -> should dedup
        (self.src / "sub").mkdir()
        (self.src / "sub" / "c.txt").write_text("unique content here")
        self.repo = Repository(self.repo_dir)

    def tearDown(self):
        self.tmp.cleanup()


class TestBackup(Base):
    def test_backup_counts_and_dedup(self):
        stats = create_backup(self.repo, self.src)
        self.assertEqual(stats.files, 3)
        # a.txt and b.txt are identical -> only 2 distinct blobs stored
        self.assertEqual(stats.new_blobs, 2)
        self.assertEqual(stats.deduped, 1)

    def test_second_backup_is_incremental(self):
        create_backup(self.repo, self.src)
        stats2 = create_backup(self.repo, self.src)
        # nothing changed -> no new blobs written
        self.assertEqual(stats2.new_blobs, 0)
        self.assertEqual(stats2.deduped, 3)
        self.assertEqual(len(self.repo.list_snapshots()), 2)

    def test_changed_file_writes_one_blob(self):
        create_backup(self.repo, self.src)
        (self.src / "sub" / "c.txt").write_text("changed!")
        stats2 = create_backup(self.repo, self.src)
        self.assertEqual(stats2.new_blobs, 1)

    def test_excludes(self):
        (self.src / "junk.pyc").write_text("x")
        (self.src / "__pycache__").mkdir()
        (self.src / "__pycache__" / "z.txt").write_text("y")
        stats = create_backup(self.repo, self.src)
        self.assertEqual(stats.files, 3)  # junk excluded
        self.assertGreaterEqual(stats.excluded, 1)


class TestRestore(Base):
    def test_restore_reproduces_content(self):
        create_backup(self.repo, self.src)
        target = self.root / "out"
        stats = restore_snapshot(self.repo, None, target)
        self.assertEqual(stats.restored, 3)
        self.assertEqual((target / "a.txt").read_text(), "hello world")
        self.assertEqual((target / "sub" / "c.txt").read_text(), "unique content here")
        # byte-for-byte identical hashes
        for name in ("a.txt", "b.txt", "sub/c.txt"):
            orig, _ = hash_file(self.src / name)
            new, _ = hash_file(target / name)
            self.assertEqual(orig, new)


class TestVerify(Base):
    def test_integrity_and_restorability_pass(self):
        create_backup(self.repo, self.src)
        integ = verify_integrity(self.repo)
        self.assertTrue(integ.ok)
        self.assertEqual(integ.checked, 2)

        res = verify_snapshot(self.repo, None, deep=False)
        self.assertTrue(res.ok)

        deep = verify_snapshot(self.repo, None, deep=True)
        self.assertTrue(deep.ok)

    def test_detects_corruption(self):
        create_backup(self.repo, self.src)
        # Corrupt one blob on disk (simulate bit rot).
        digest, blob_path = next(self.repo.iter_blobs())
        blob_path.write_bytes(b"corrupted bytes")
        integ = verify_integrity(self.repo)
        self.assertFalse(integ.ok)
        self.assertIn(digest, integ.corrupt)
        # snapshot verification should also flag it
        res = verify_snapshot(self.repo, None)
        self.assertFalse(res.ok)

    def test_detects_missing_blob(self):
        create_backup(self.repo, self.src)
        digest, blob_path = next(self.repo.iter_blobs())
        os.remove(blob_path)
        res = verify_snapshot(self.repo, None)
        self.assertFalse(res.ok)
        self.assertTrue(res.missing)


if __name__ == "__main__":
    unittest.main()
