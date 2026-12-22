"""Automated acceptance test suite covering Dagon Project Civ core rules & persistence."""

from pathlib import Path
import sys
import tempfile
import unittest
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from desktop_icons import DesktopIconObserver
from server import CivStore


class ProjectCivAcceptance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.db_path = self.base / "civ.sqlite3"
        self.icons = DesktopIconObserver()
        self.icons.poll_real_moves = lambda: {"available": False, "moved": []}

    def open_store(self):
        store = CivStore(self.db_path)
        self.addCleanup(store.db.close)
        return store

    def test_full_evolution_cancel_noise_deliver_restart_and_switch(self):
        proj_a = self.base / "homepage"
        proj_b = self.base / "next-app"
        proj_a.mkdir()
        proj_b.mkdir()

        store = self.open_store()
        store.bind_project(str(proj_a))
        snap = store.snapshot(self.icons, force_scan=True)
        self.assertEqual(snap["active_project"]["progress"], 0)
        self.assertIsNone(snap["prompt"])

        # Noise only (node_modules, .git, empty files, .tmp) MUST NOT trigger prompt!
        (proj_a / "node_modules" / "pkg").mkdir(parents=True)
        (proj_a / "node_modules" / "pkg" / "index.js").write_text("console.log(1);", encoding="utf-8")
        (proj_a / ".git").mkdir()
        (proj_a / ".git" / "HEAD").write_text("ref: refs/heads/main", encoding="utf-8")
        (proj_a / "empty1.py").write_text("", encoding="utf-8")
        (proj_a / "empty2.md").write_text("", encoding="utf-8")
        (proj_a / "debug.log").write_text("ignored log", encoding="utf-8")
        snap = store.snapshot(self.icons, force_scan=True)
        self.assertEqual(snap["active_project"]["valid_files"], 0)
        self.assertIsNone(snap["prompt"])

        # Add a real batch of valid non-empty source files -> triggers 20% prompt!
        (proj_a / "README.md").write_text("# Homepage\nInitial plan", encoding="utf-8")
        (proj_a / "index.html").write_text("<h1>Hello</h1>", encoding="utf-8")
        snap = store.snapshot(self.icons, force_scan=True)
        self.assertIsNotNone(snap["prompt"])
        self.assertEqual(snap["prompt"]["milestone"], 20)

        # Click Cancel -> stays at 0% and repeated rescans DO NOT re-ask on same files!
        with patch("server.time.time", return_value=time.time() - 86400):
            store.respond_prompt("cancel", 20)
        snap = store.snapshot(self.icons, force_scan=True)
        self.assertEqual(snap["active_project"]["progress"], 0)
        self.assertIsNone(snap["prompt"])

        # The next day a new batch can prompt again. Same-day suppression is in test_progress.
        (proj_a / "app.js").write_text("console.log('app');", encoding="utf-8")
        (proj_a / "style.css").write_text("body { margin: 0; }", encoding="utf-8")
        snap = store.snapshot(self.icons, force_scan=True)
        self.assertEqual(snap["prompt"]["milestone"], 20)
        store.respond_prompt("confirm", 20)
        snap = store.snapshot(self.icons, force_scan=True)
        self.assertEqual(snap["active_project"]["progress"], 20)
        self.assertIsNone(snap["prompt"])

        # Deleting files / refactoring MUST NEVER regress progress!
        (proj_a / "style.css").unlink()
        snap = store.snapshot(self.icons, force_scan=True)
        self.assertEqual(snap["active_project"]["progress"], 20)

        # Manual apply to 100% requires confirm_deliver=True!
        with self.assertRaises(ValueError):
            store.apply_milestone(100, confirm_deliver=False)
        store.apply_milestone(100, confirm_deliver=True)
        snap = store.snapshot(self.icons, force_scan=True)
        self.assertEqual(snap["active_project"]["progress"], 100)
        self.assertTrue(snap["active_project"]["delivered"])
        proj_a_id = snap["active_project"]["id"]

        # Simulate restart -> still 100% modern society!
        store.db.close()
        reopened = self.open_store()
        snap2 = reopened.snapshot(self.icons, force_scan=True)
        self.assertEqual(snap2["active_project"]["progress"], 100)
        self.assertTrue(snap2["active_project"]["delivered"])

        # Bind brand-new empty directory -> starts fresh at 0% Stone Age!
        reopened.bind_project(str(proj_b))
        snap3 = reopened.snapshot(self.icons, force_scan=True)
        self.assertEqual(snap3["active_project"]["name"], "next-app")
        self.assertEqual(snap3["active_project"]["progress"], 0)
        self.assertFalse(snap3["active_project"]["delivered"])

        # Switch back to Project A -> restores 100% Modern Society!
        reopened.switch_project(proj_a_id)
        snap4 = reopened.snapshot(self.icons, force_scan=True)
        self.assertEqual(snap4["active_project"]["name"], "homepage")
        self.assertEqual(snap4["active_project"]["progress"], 100)
        self.assertTrue(snap4["active_project"]["delivered"])

    def test_desktop_icons_read_only_replicas_available(self):
        icons = self.icons.refresh_icons(force=True)
        self.assertGreaterEqual(len(icons), 4)
        for ic in icons:
            self.assertIn(ic["source"], {"desktop_readonly_replica", "camp_fallback_replica"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
