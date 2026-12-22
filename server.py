"""Dagon Project Civ — Local SQLite + HTTP server for the Windows open-source desktop companion.

Zero cloud APIs, zero external server, 100% local & read-only on user project directories and Desktop icons.
"""

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import mimetypes
from pathlib import Path
import sqlite3
import time
from urllib.parse import urlsplit

from desktop_icons import DesktopIconObserver
from watcher import (
    ERA_INFO, MILESTONES, MIN_CHANGES_TO_ASK, diff_snapshots, next_milestone, scan_project_dir,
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
                baseline_files TEXT NOT NULL DEFAULT '{}',
                dismissed_fingerprint TEXT NOT NULL DEFAULT '',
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
        self.db.commit()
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
                name = target.name or norm
                cur = self.db.execute(
                    """INSERT INTO projects
                    (name, path, progress, delivered, active, baseline_files, dismissed_fingerprint,
                     last_valid_files, last_ignored_skipped, last_empty_skipped, created_at, updated_at)
                    VALUES (?, ?, 0, 0, 1, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        name, norm, json.dumps(scan["files"], ensure_ascii=False), "",
                        scan["valid_files"], scan["ignored_skipped"], scan["empty_skipped"], now, now,
                    ),
                )
                pid = cur.lastrowid
                self._log(pid, "bind", f"绑定新项目「{name}」，三人从原始露宿（0%）起步。")
        self.last_scan_cache.pop(pid, None)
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
            with self.db:
                self.db.execute(
                    "UPDATE projects SET last_valid_files=?, last_ignored_skipped=?, last_empty_skipped=? WHERE id=?",
                    (scan["valid_files"], scan["ignored_skipped"], scan["empty_skipped"], pid),
                )

        baseline = json.loads(proj["baseline_files"] or "{}")
        diff = diff_snapshots(baseline, scan["files"])
        nxt = next_milestone(proj["progress"])
        prompt = None
        if (
            nxt is not None
            and not proj["delivered"]
            and scan["exists"]
            and diff["changed_total"] >= MIN_CHANGES_TO_ASK
            and scan["fingerprint"] != proj["dismissed_fingerprint"]
        ):
            prompt = {
                "milestone": nxt,
                "era_name": ERA_INFO[nxt]["name"],
                "changed_total": diff["changed_total"],
                "added": diff["added"],
                "modified": diff["modified"],
                "sample_names": diff["sample_names"],
                "question": (
                    f"今天完成了不少工作（新增/更新 {diff['changed_total']} 个有效文件），"
                    f"项目进度有没有达到 {nxt}%（{ERA_INFO[nxt]['name']}）？"
                ),
            }
        return {"project": proj, "scan": scan, "diff": diff, "prompt": prompt}

    def respond_prompt(self, action: str, milestone: int):
        ev = self.evaluate_active(force_scan=True)
        proj = ev["project"]
        if not proj:
            raise ValueError("尚未绑定任何项目目录。")
        pid = proj["id"]
        scan = ev["scan"]
        now = time.time()

        if action == "cancel":
            # Cancel keeps current era, updates baseline & dismissed fingerprint so it won't nag on same files!
            with self.db:
                self.db.execute(
                    "UPDATE projects SET baseline_files=?, dismissed_fingerprint=?, updated_at=? WHERE id=?",
                    (json.dumps(scan["files"], ensure_ascii=False), scan["fingerprint"], now, pid),
                )
                self._log(pid, "cancel", f"暂不升级，保持在 {proj['progress']}%（{ERA_INFO[proj['progress']]['name']}），等下一批进展再问。")
            return self.active_project()

        if action == "confirm":
            if milestone not in MILESTONES or milestone <= proj["progress"]:
                raise ValueError("目标进度档位无效或已达成。")
            delivered = 1 if milestone == 100 else 0
            with self.db:
                self.db.execute(
                    """UPDATE projects SET progress=?, delivered=?, baseline_files=?,
                       dismissed_fingerprint='', updated_at=? WHERE id=?""",
                    (milestone, delivered, json.dumps(scan["files"], ensure_ascii=False), now, pid),
                )
                msg = (
                    f"确认交工！项目达成 100%，三人步入现代社会并永久定格。"
                    if delivered
                    else f"确认项目进度达到 {milestone}%，营地进化至「{ERA_INFO[milestone]['name']}」！"
                )
                self._log(pid, "evolve", msg)
            return self.active_project()

        raise ValueError("未知操作。")

    def apply_milestone(self, milestone: int, confirm_deliver: bool = False):
        ev = self.evaluate_active(force_scan=True)
        proj = ev["project"]
        if not proj:
            raise ValueError("尚未绑定任何项目目录。")
        if milestone not in MILESTONES:
            raise ValueError("无效的进度档位。")
        if milestone < proj["progress"]:
            raise ValueError("文明只进不退；若要重新从石器开始，请绑定新的项目目录。")
        if milestone == 100 and not confirm_deliver:
            raise ValueError("进入 100% 现代社会需要明确确认交工。")
        if milestone == proj["progress"]:
            return proj
        pid = proj["id"]
        scan = ev["scan"]
        now = time.time()
        delivered = 1 if milestone == 100 else 0
        with self.db:
            self.db.execute(
                """UPDATE projects SET progress=?, delivered=?, baseline_files=?,
                   dismissed_fingerprint='', updated_at=? WHERE id=?""",
                (milestone, delivered, json.dumps(scan["files"], ensure_ascii=False), now, pid),
            )
            msg = (
                "手动确认交工（100%），三人定格在现代社会继续生活。"
                if delivered
                else f"手动应用进度至 {milestone}%，营地进化至「{ERA_INFO[milestone]['name']}」。"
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
        size = int(self.headers.get("Content-Length", "0"))
        if size <= 0 or size > 16384:
            return {}
        return json.loads(self.rfile.read(size).decode("utf-8"))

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
        if not str(target).startswith(str(WEB.resolve())) or not target.is_file():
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
            if path == "/api/bind":
                raw = payload.get("path", "").strip()
                if not raw:
                    raise ValueError("请输入或选择一个项目目录路径。")
                self.server.store.bind_project(raw)
            elif path == "/api/pick-folder":
                chosen = pick_folder_dialog()
                if chosen:
                    self.server.store.bind_project(chosen)
                self._json({"ok": True, "chosen": chosen, "state": self.server.store.snapshot(self.server.icons, force_scan=True)})
                return
            elif path == "/api/switch":
                self.server.store.switch_project(int(payload.get("id")))
            elif path == "/api/prompt/respond":
                self.server.store.respond_prompt(payload.get("action"), int(payload.get("milestone", 0)))
            elif path == "/api/progress/apply":
                self.server.store.apply_milestone(
                    int(payload.get("milestone", 0)),
                    confirm_deliver=bool(payload.get("confirm_deliver", False)),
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
