"""Dagon Project Civ — Local SQLite + HTTP server for the Windows open-source desktop companion.

Zero cloud APIs, zero external server, 100% local & read-only on user project directories and Desktop icons.
"""

import argparse
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import mimetypes
from pathlib import Path
import sqlite3
import time
from urllib.parse import urlsplit

from desktop_icons import DesktopIconObserver
from watcher import (
    ERA_INFO, MILESTONES, MIN_CHANGES_TO_ASK, next_milestone, scan_project_dir,
)

HERE = Path(__file__).resolve().parent
WEB = HERE / "web"


class CivStore:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self.db = sqlite3.connect(db_path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                path TEXT NOT NULL UNIQUE,
                progress INTEGER NOT NULL DEFAULT 0,
                delivered INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 0,
                baseline_count INTEGER NOT NULL DEFAULT 0,
                last_valid_files INTEGER NOT NULL DEFAULT 0,
                last_ignored_skipped INTEGER NOT NULL DEFAULT 0,
                last_empty_skipped INTEGER NOT NULL DEFAULT 0,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at REAL NOT NULL
            );
        """)
        # Older builds stored a full map of relative paths. Keep only its count.
        if "baseline_count" not in {r["name"] for r in self.db.execute("PRAGMA table_info(projects)")}:
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                self.db.execute("ALTER TABLE projects ADD COLUMN baseline_count INTEGER NOT NULL DEFAULT 0")
                for row in self.db.execute("SELECT id, baseline_files FROM projects").fetchall():
                    count = len(json.loads(row["baseline_files"] or "{}"))
                    # The previous scanner truncated at 4000. Rebaseline these on first full scan.
                    self.db.execute(
                        "UPDATE projects SET baseline_count=?, baseline_files='{}', dismissed_fingerprint='' WHERE id=?",
                        (-1 if count >= 4000 else count, row["id"]),
                    )
        self.last_scan_cache = {}

    def _log(self, project_id: int, kind: str, text: str):
        self.db.execute(
            "INSERT INTO logs(project_id, kind, text, created_at) VALUES (?, ?, ?, ?)",
            (project_id, kind, text, time.time()),
        )

    def list_projects(self):
        rows = self.db.execute(
            "SELECT id, name, path, progress, delivered, active, last_valid_files, updated_at "
            "FROM projects ORDER BY active DESC, updated_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def active_project(self):
        row = self.db.execute("SELECT * FROM projects WHERE active=1 LIMIT 1").fetchone()
        if not row:
            row = self.db.execute("SELECT * FROM projects ORDER BY updated_at DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    def bind_project(self, raw_path: str) -> dict:
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("请先选择项目目录。")
        target = Path(raw_path).expanduser().resolve()
        if not target.exists() or not target.is_dir():
            raise ValueError(f"目录不存在或不是文件夹：{target}")
        norm = str(target)
        now = time.time()
        existing = self.db.execute("SELECT * FROM projects WHERE path=?", (norm,)).fetchone()
        with self.db:
            self.db.execute("UPDATE projects SET active=0")
            if existing:
                pid = existing["id"]
                self.db.execute("UPDATE projects SET active=1, updated_at=? WHERE id=?", (now, pid))
                self._log(pid, "switch", f"切换回项目「{existing['name']}」，恢复至 {existing['progress']}%（{ERA_INFO[existing['progress']]['name']}）。")
            else:
                scan = scan_project_dir(norm)
                if not scan["exists"]:
                    raise ValueError("无法读取该目录。")
                name = target.name or norm
                cur = self.db.execute(
                    """INSERT INTO projects
                    (name, path, progress, delivered, active, baseline_count,
                     last_valid_files, last_ignored_skipped, last_empty_skipped, created_at, updated_at)
                    VALUES (?, ?, 0, 0, 1, ?, ?, ?, ?, ?, ?)""",
                    (
                        name, norm, scan["valid_files"],
                        scan["valid_files"], scan["ignored_skipped"], scan["empty_skipped"], now, now,
                    ),
                )
                pid = cur.lastrowid
                self._log(pid, "bind", f"绑定新项目「{name}」，三人从原始露宿（0%）起步。")
        self.last_scan_cache.clear()
        return self.active_project()

    def switch_project(self, project_id: int) -> dict:
        row = self.db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if not row:
            raise ValueError("找不到该项目记录。")
        now = time.time()
        with self.db:
            self.db.execute("UPDATE projects SET active=0")
            self.db.execute("UPDATE projects SET active=1, updated_at=? WHERE id=?", (now, project_id))
            self._log(project_id, "switch", f"切回「{row['name']}」，当前为 {row['progress']}%（{ERA_INFO[row['progress']]['name']}）。")
        return self.active_project()

    def evaluate_active(self, force_scan=False) -> dict:
        proj = self.active_project()
        if not proj:
            return {"project": None, "scan": None, "diff": None, "prompt": None}
        pid = proj["id"]
        cached = self.last_scan_cache.get(pid)
        now = time.monotonic()
        if not force_scan and cached and now - cached["at"] < 2.0:
            scan = cached["scan"]
        else:
            scan = scan_project_dir(proj["path"])
            self.last_scan_cache[pid] = {"at": now, "scan": scan}
            stats = (scan["valid_files"], scan["ignored_skipped"], scan["empty_skipped"])
            if scan["exists"] and (proj["baseline_count"] < 0 or stats != (
                proj["last_valid_files"], proj["last_ignored_skipped"], proj["last_empty_skipped"]
            )):
                if proj["baseline_count"] < 0:
                    proj["baseline_count"] = scan["valid_files"]
                with self.db:
                    self.db.execute(
                        "UPDATE projects SET last_valid_files=?, last_ignored_skipped=?, last_empty_skipped=?, "
                        "baseline_count=? WHERE id=?", (*stats, proj["baseline_count"], pid),
                    )

        growth = max(0, scan["valid_files"] - proj["baseline_count"])
        diff = {"changed_total": growth, "added": growth, "modified": 0, "sample_names": []}
        nxt = next_milestone(proj["progress"])
        prompt = None
        if (
            nxt is not None
            and not proj["delivered"]
            and scan["exists"]
            and growth >= MIN_CHANGES_TO_ASK
            and not self._cancelled_today(pid)
        ):
            prompt = {
                "milestone": nxt,
                "era_name": ERA_INFO[nxt]["name"],
                **diff,
                "question": (
                    f"今天完成了不少工作（净增 {growth} 个有效文件），"
                    f"项目进度有没有达到 {nxt}%（{ERA_INFO[nxt]['name']}）？"
                ),
            }
        return {"project": proj, "scan": scan, "diff": diff, "prompt": prompt}

    def _cancelled_today(self, pid):
        row = self.db.execute(
            "SELECT created_at FROM logs WHERE project_id=? AND kind='cancel' ORDER BY id DESC LIMIT 1",
            (pid,),
        ).fetchone()
        return bool(row and date.fromtimestamp(row["created_at"]) == date.fromtimestamp(time.time()))

    def respond_prompt(self, action: str, milestone: int):
        ev = self.evaluate_active(force_scan=True)
        proj = ev["project"]
        if not proj:
            raise ValueError("尚未绑定任何项目目录。")
        if not ev["prompt"] or type(milestone) is not int or milestone != ev["prompt"]["milestone"]:
            raise ValueError("进度提示已失效，请刷新后再确认。")
        pid = proj["id"]
        if action == "cancel":
            with self.db:
                self.db.execute(
                    "UPDATE projects SET baseline_count=?, updated_at=? WHERE id=?",
                    (ev["scan"]["valid_files"], time.time(), pid),
                )
                self._log(pid, "cancel", f"保持在 {proj['progress']}%，今天不再询问这个项目。")
            return self.active_project()

        if action == "confirm":
            return self._advance(ev, milestone)

        raise ValueError("未知操作。")

    def apply_milestone(self, milestone: int, confirm_deliver: bool = False):
        ev = self.evaluate_active(force_scan=True)
        proj = ev["project"]
        if not proj:
            raise ValueError("尚未绑定任何项目目录。")
        if type(milestone) is not int or milestone not in MILESTONES:
            raise ValueError("无效的进度档位。")
        if milestone < proj["progress"]:
            raise ValueError("文明只进不退；若要重新从石器开始，请绑定新的项目目录。")
        if milestone == 100 and confirm_deliver is not True:
            raise ValueError("进入 100% 现代社会需要明确确认交工。")
        if milestone == proj["progress"]:
            return proj
        return self._advance(ev, milestone)

    def _advance(self, ev, milestone):
        pid = ev["project"]["id"]
        scan = ev["scan"]
        if not scan["exists"]:
            raise ValueError("项目目录暂不可用，进度已保留。")
        now = time.time()
        delivered = 1 if milestone == 100 else 0
        with self.db:
            self.db.execute(
                "UPDATE projects SET progress=?, delivered=?, baseline_count=?, updated_at=? WHERE id=?",
                (milestone, delivered, scan["valid_files"], now, pid),
            )
            msg = (
                "确认交工（100%），三人在现代社会继续生活。"
                if delivered
                else f"确认进度达到 {milestone}%，营地进化至「{ERA_INFO[milestone]['name']}」。"
            )
            self._log(pid, "evolve", msg)
        return self.active_project()

    def snapshot(self, icon_observer: DesktopIconObserver, force_scan=False) -> dict:
        ev = self.evaluate_active(force_scan=force_scan)
        proj = ev["project"]
        logs = []
        if proj:
            rows = self.db.execute(
                "SELECT id, kind, text, created_at FROM logs WHERE project_id=? ORDER BY id DESC LIMIT 30",
                (proj["id"],),
            ).fetchall()
            logs = [dict(r) for r in rows]

        icons = icon_observer.refresh_icons()
        moves = icon_observer.poll_real_moves()

        return {
            "active_project": {
                "id": proj["id"],
                "name": proj["name"],
                "path": proj["path"],
                "progress": proj["progress"],
                "delivered": bool(proj["delivered"]),
                "era": ERA_INFO[proj["progress"]],
                "valid_files": ev["scan"]["valid_files"] if ev["scan"] else 0,
                "total_bytes": ev["scan"]["total_bytes"] if ev["scan"] else 0,
                "ignored_skipped": ev["scan"]["ignored_skipped"] if ev["scan"] else 0,
                "empty_skipped": ev["scan"]["empty_skipped"] if ev["scan"] else 0,
                "changed_since_baseline": ev["diff"]["changed_total"] if ev["diff"] else 0,
                "exists": ev["scan"]["exists"] if ev["scan"] else False,
            } if proj else None,
            "projects": self.list_projects(),
            "prompt": ev["prompt"],
            "milestones": [ERA_INFO[m] for m in MILESTONES],
            "logs": logs,
            "desktop_icons": icons,
            "real_icon_tracking": moves,
        }


def pick_folder_dialog():
    """Open native OS folder picker dialog (non-blocking thread-safe on Windows)."""
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
    except Exception:
        pass
    chosen = filedialog.askdirectory(title="选择要绑定的项目文件夹（只读监听，绝不改动文件）")
    root.destroy()
    return chosen or None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send(self, status, body: bytes, content_type: str):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status=200):
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _read_json(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("需要 JSON 请求。")
        size = int(self.headers.get("Content-Length", "0"))
        if size <= 0 or size > 16384:
            raise ValueError("请求长度无效。")
        payload = json.loads(self.rfile.read(size).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("请求格式无效。")
        return payload

    def do_GET(self):
        parsed = urlsplit(self.path)
        path = parsed.path
        if path == "/api/state":
            force = "force=1" in (parsed.query or "")
            self._json(self.server.store.snapshot(self.server.icons, force_scan=force))
            return
        if path == "/":
            path = "/index.html"
        rel = path.lstrip("/")
        if ".." in rel or rel.startswith("/"):
            self._json({"error": "Forbidden"}, 403)
            return
        target = (WEB / rel).resolve()
        if not target.is_relative_to(WEB.resolve()) or not target.is_file():
            self._json({"error": "Not found"}, 404)
            return
        mime, _ = mimetypes.guess_type(str(target))
        if not mime:
            mime = "application/octet-stream"
        if mime.startswith("text/") or mime in {"application/javascript", "text/javascript"}:
            mime = mime + "; charset=utf-8"
        self._send(200, target.read_bytes(), mime)

    def do_POST(self):
        path = urlsplit(self.path).path
        try:
            payload = self._read_json()
            if path in ("/api/prompt/respond", "/api/progress/apply") and "project_id" in payload:
                active = self.server.store.active_project()
                if not active or active["id"] != payload["project_id"]:
                    raise ValueError("活动项目已切换，请刷新后重试。")
            if path == "/api/bind":
                self.server.store.bind_project(payload.get("path"))
            elif path == "/api/pick-folder":
                chosen = pick_folder_dialog()
                if chosen:
                    self.server.store.bind_project(chosen)
                self._json({"ok": True, "chosen": chosen, "state": self.server.store.snapshot(self.server.icons, force_scan=True)})
                return
            elif path == "/api/switch":
                if type(payload.get("id")) is not int:
                    raise ValueError("项目编号无效。")
                self.server.store.switch_project(payload["id"])
            elif path == "/api/prompt/respond":
                self.server.store.respond_prompt(payload.get("action"), payload.get("milestone"))
            elif path == "/api/progress/apply":
                self.server.store.apply_milestone(
                    payload.get("milestone"),
                    confirm_deliver=payload.get("confirm_deliver", False),
                )
            elif path == "/api/rescan":
                self._json(self.server.store.snapshot(self.server.icons, force_scan=True))
                return
            else:
                self._json({"error": "Unknown endpoint"}, 404)
                return
        except ValueError as err:
            self._json({"error": str(err)}, 400)
            return
        self._json({"ok": True, "state": self.server.store.snapshot(self.server.icons, force_scan=True)})


def main():
    parser = argparse.ArgumentParser(description="达贡族·项目文明（开源本地桌面版）")
    parser.add_argument("--db", type=Path, default=HERE / "state" / "civ.sqlite3")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--project", type=str, help="启动时自动绑定指定项目目录")
    args = parser.parse_args()

    store = CivStore(args.db)
    if args.project:
        store.bind_project(args.project)
    icons = DesktopIconObserver()

    server = HTTPServer((args.host, args.port), Handler)
    server.store = store
    server.icons = icons
    print(f"Dagon Project Civ running at http://{args.host}:{args.port} | db={args.db}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        store.db.close()


if __name__ == "__main__":
    main()
