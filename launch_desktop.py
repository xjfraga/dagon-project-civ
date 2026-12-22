"""Launch Dagon Project Civ as a compact Windows desktop floating companion window.

Uses local Python server + Edge/Chrome --app mode (zero heavy Electron bundle) and pins
the window neatly to the bottom-right corner of the desktop (optional always-on-top).
"""

import argparse
import ctypes
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent


def find_browser():
    candidates = [
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Microsoft/Edge/Application/msedge.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LocalAppData", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    for p in candidates:
        if p.is_file():
            return str(p)
    return shutil.which("msedge") or shutil.which("chrome")


def free_port(preferred=8788):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]


def position_window_bottom_right(title_hint="达贡族·项目文明", width=720, height=460, topmost=True):
    if os.name != "nt":
        return
    try:
        import win32con
        import win32gui
        user32 = ctypes.windll.user32
        screen_w = user32.GetSystemMetrics(0)
        screen_h = user32.GetSystemMetrics(1)
        x = max(20, screen_w - width - 28)
        y = max(20, screen_h - height - 68)
        for _ in range(30):
            found = []
            def cb(hwnd, _):
                if win32gui.IsWindowVisible(hwnd) and title_hint in win32gui.GetWindowText(hwnd):
                    found.append(hwnd)
            win32gui.EnumWindows(cb, None)
            if found:
                flag = win32con.HWND_TOPMOST if topmost else win32con.HWND_NOTOPMOST
                win32gui.SetWindowPos(found[0], flag, x, y, width, height, win32con.SWP_SHOWWINDOW)
                return
            time.sleep(0.2)
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description="启动达贡族·项目文明桌面小窗")
    parser.add_argument("--project", type=str, help="可选：默认绑定的项目目录")
    parser.add_argument("--db", type=Path, default=HERE / "state" / "civ.sqlite3")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--width", type=int, default=720)
    parser.add_argument("--height", type=int, default=460)
    parser.add_argument("--no-topmost", action="store_true")
    args = parser.parse_args()

    port = free_port(args.port)
    cmd = [sys.executable, str(HERE / "server.py"), "--db", str(args.db), "--port", str(port)]
    if args.project:
        cmd.extend(["--project", args.project])

    srv = subprocess.Popen(cmd, cwd=str(HERE))
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                with urlopen(url + "/api/state", timeout=1):
                    break
            except URLError:
                time.sleep(0.1)

        browser = find_browser()
        if browser:
            profile = HERE / "state" / "app-profile"
            profile.mkdir(parents=True, exist_ok=True)
            win = subprocess.Popen([
                browser,
                f"--app={url}",
                f"--window-size={args.width},{args.height}",
                f"--user-data-dir={profile}",
            ])
            position_window_bottom_right(width=args.width, height=args.height, topmost=not args.no_topmost)
            win.wait()
        else:
            print(f"请用浏览器打开：{url}")
            srv.wait()
    except KeyboardInterrupt:
        pass
    finally:
        if srv.poll() is None:
            srv.terminate()
            try:
                srv.wait(timeout=3)
            except subprocess.TimeoutExpired:
                srv.kill()


if __name__ == "__main__":
    main()
