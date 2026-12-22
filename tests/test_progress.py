"""Local progress tests. No desktop access, external services or real projects."""

from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import CivStore


class ProgressTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = self.root / "homepage"
        self.project.mkdir()
        self.open_store()
        self.pid = self.store.bind_project(str(self.project))["id"]

    def open_store(self):
        self.store = CivStore(self.root / "save.sqlite3")
        self.addCleanup(self.store.db.close)

    def add_pair(self, prefix, folder=None):
        for ext in ("html", "css"):
            ((folder or self.project) / f"{prefix}.{ext}").write_bytes(b"content")

    def prompt(self):
        return self.store.evaluate_active(force_scan=True)["prompt"]

    def test_cancel_survives_restart_and_new_files_until_tomorrow(self):
        self.add_pair("a")
        yesterday = time.time() - 86400
        with patch("server.time.time", return_value=yesterday):
            self.store.respond_prompt("cancel", 20)
            self.add_pair("b")
            self.store.db.close()
            self.open_store()
            self.assertIsNone(self.prompt())
            self.assertEqual(self.store.active_project()["progress"], 0)
        self.assertEqual(self.prompt()["milestone"], 20)

    def test_cancellation_is_per_project_and_manual_still_works(self):
        self.add_pair("a")
        self.store.respond_prompt("cancel", 20)
        self.store.apply_milestone(60)
        self.add_pair("b")
        other = self.root / "other"
        other.mkdir()
        self.store.bind_project(str(other))
        self.add_pair("c", other)
        self.assertEqual(self.prompt()["milestone"], 20)
        self.store.switch_project(self.pid)
        self.assertEqual(self.store.active_project()["progress"], 60)
        self.assertIsNone(self.prompt())

    def test_only_growth_counts(self):
        self.add_pair("a")
        self.store.respond_prompt("confirm", 20)
        self.add_pair("a")
        for f in self.project.iterdir():
            f.rename(f.with_stem("b"))
        self.assertIsNone(self.prompt())
        self.add_pair(".hidden")
        self.assertIsNone(self.prompt())
        self.add_pair("c")
        self.assertEqual(self.prompt()["milestone"], 40)

    def test_stale_and_skipped_answers_do_not_advance(self):
        with self.assertRaises(ValueError):
            self.store.respond_prompt("confirm", 20)
        self.add_pair("a")
        with self.assertRaises(ValueError):
            self.store.respond_prompt("confirm", 100)
        self.store.respond_prompt("confirm", 20)
        with self.assertRaises(ValueError):
            self.store.respond_prompt("cancel", 20)
        for value in (False, "false", 1):
            with self.assertRaises(ValueError):
                self.store.apply_milestone(100, value)
        self.assertEqual(self.store.active_project()["progress"], 20)

    def test_all_steps_require_confirmation_once(self):
        for step in range(20, 101, 20):
            self.add_pair(str(step))
            self.assertEqual(self.prompt()["milestone"], step)
            self.assertEqual(self.store.active_project()["progress"], step - 20)
            self.store.respond_prompt("confirm", step)
            self.assertIsNone(self.prompt())
        self.add_pair("extra")
        self.assertIsNone(self.prompt())
        self.assertTrue(self.store.active_project()["delivered"])
        with self.assertRaises(ValueError):
            self.store.apply_milestone(80)

    def test_legacy_snapshot_migrates_without_reasking_or_losing_progress(self):
        self.add_pair("original")
        self.store.apply_milestone(40)
        db = self.store.db
        with db:
            db.execute("ALTER TABLE projects RENAME COLUMN baseline_count TO baseline_files")
            db.execute("ALTER TABLE projects ADD COLUMN dismissed_fingerprint TEXT NOT NULL DEFAULT ''")
            db.execute("UPDATE projects SET baseline_files=?", (
                '{"original.html":[7,1],"original.css":[7,1]}',
            ))
        db.close()
        self.open_store()
        self.assertEqual(self.store.active_project()["progress"], 40)
        self.assertEqual(self.store.active_project()["baseline_files"], "{}")
        self.assertIsNone(self.prompt())
        self.add_pair("new")
        self.assertEqual(self.prompt()["milestone"], 60)
        self.store.respond_prompt("confirm", 60)
        self.assertEqual(self.store.active_project()["progress"], 60)

    def test_missing_directory_does_not_reset_or_advance_progress(self):
        self.store.apply_milestone(20)
        moved = self.project.rename(self.root / "moved")
        self.assertIsNone(self.prompt())
        with self.assertRaises(ValueError):
            self.store.apply_milestone(100, True)
        moved.rename(self.project)
        self.assertEqual(self.store.active_project()["progress"], 20)
        self.assertIsNone(self.prompt())


if __name__ == "__main__":
    unittest.main(verbosity=2)
