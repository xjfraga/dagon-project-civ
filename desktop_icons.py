"""Read-only Windows Desktop icon thumbnail extractor & optional icon-position observer.

STRICT SAFETY GUARANTEE:
- 100% read-only. Never moves, modifies, renames, or deletes any file or shortcut on Desktop.
- Extracts small in-memory PNG replica thumbnails for the clay hunters to chase inside the camp window.
- Optional read-only SysListView32 icon position poll detects if the user dragged a real desktop icon;
  if unavailable (hidden icons, wallpaper engines, non-Windows), silently falls back with zero errors.
"""

import base64
import ctypes
from ctypes import wintypes
import io
import os
from pathlib import Path
import time

try:
    from PIL import Image
except Exception:
    Image = None

try:
    import win32gui
    import win32ui
    import win32con
except Exception:
    win32gui = win32ui = win32con = None


FALLBACK_ICONS = [
    {"id": "fb-code", "name": "Code", "kind": "code", "color": "#4f9be8", "glyph": "</>"},
    {"id": "fb-folder", "name": "项目资料", "kind": "folder", "color": "#e5a94e", "glyph": "DIR"},
    {"id": "fb-browser", "name": "浏览器", "kind": "web", "color": "#64b87c", "glyph": "WEB"},
    {"id": "fb-notes", "name": "待办笔记", "kind": "doc", "color": "#d97a63", "glyph": "TXT"},
    {"id": "fb-music", "name": "音乐", "kind": "media", "color": "#a77ed9", "glyph": "♪"},
]


def _extract_icon_png_data_uri(file_path: Path):
    """Extract a 32x32 RGBA PNG data URI from a Windows file/shortcut using SHGetFileInfoW."""
    if not (Image and win32gui and win32ui and win32con and os.name == "nt"):
        return None
    try:
        class SHFILEINFO(ctypes.Structure):
            _fields_ = [
                ("hIcon", wintypes.HANDLE),
                ("iIcon", ctypes.c_int),
                ("dwAttributes", wintypes.DWORD),
                ("szDisplayName", wintypes.WCHAR * 260),
                ("szTypeName", wintypes.WCHAR * 80),
            ]

        SHGFI_ICON = 0x000000100
        SHGFI_LARGEICON = 0x000000000
        shfi = SHFILEINFO()
        res = ctypes.windll.shell32.SHGetFileInfoW(
            str(file_path), 0, ctypes.byref(shfi), ctypes.sizeof(shfi),
            SHGFI_ICON | SHGFI_LARGEICON,
        )
        if not res or not shfi.hIcon:
            return None

        hicon = shfi.hIcon
        try:
            ico_x = 32
            ico_y = 32
            hdc = win32ui.CreateDCFromHandle(win32gui.GetDC(0))
            hbmp = win32ui.CreateBitmap()
            hbmp.CreateCompatibleBitmap(hdc, ico_x, ico_y)
            mem_dc = hdc.CreateCompatibleDC()
            mem_dc.SelectObject(hbmp)
            win32gui.DrawIconEx(
                mem_dc.GetHandleOutput(), 0, 0, hicon, ico_x, ico_y, 0, None, win32con.DI_NORMAL
            )
            bmpinfo = hbmp.GetInfo()
            bmpstr = hbmp.GetBitmapBits(True)
            img = Image.frombuffer(
                "RGBA", (bmpinfo["bmWidth"], bmpinfo["bmHeight"]), bmpstr, "raw", "BGRA", 0, 1
            )
            win32gui.DeleteObject(hbmp.GetHandle())
            mem_dc.DeleteDC()
            hdc.DeleteDC()

            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        finally:
            win32gui.DestroyIcon(hicon)
    except Exception:
        return None


class DesktopIconObserver:
    """Caches read-only desktop icon replicas and optionally tracks real Windows desktop icon moves."""

    def __init__(self):
        self.icons = []
        self.last_scan = 0.0
        self.last_positions = {}
        self.real_tracking_available = False
        self.refresh_icons(force=True)

    def refresh_icons(self, force=False):
        now = time.monotonic()
        if not force and now - self.last_scan < 30.0 and self.icons:
            return self.icons
        self.last_scan = now

        found = []
        seen = set()
        desktop_dirs = []
        if os.name == "nt":
            user_prof = os.environ.get("USERPROFILE")
            pub_prof = os.environ.get("PUBLIC")
            if user_prof:
                desktop_dirs.append(Path(user_prof) / "Desktop")
            if pub_prof:
                desktop_dirs.append(Path(pub_prof) / "Desktop")

        for d in desktop_dirs:
            if not d.exists() or not d.is_dir():
                continue
            try:
                entries = sorted(d.iterdir(), key=lambda p: p.name.lower())
            except OSError:
                continue
            for entry in entries:
                name = entry.stem if entry.suffix.lower() in {".lnk", ".url"} else entry.name
                if name.lower() in {"desktop.ini", "thumbs.db"} or name.startswith(".") or name in seen:
                    continue
                seen.add(name)
                uri = _extract_icon_png_data_uri(entry)
                found.append({
                    "id": f"desk-{len(found)}",
                    "name": name[:14],
                    "source": "desktop_readonly_replica",
                    "icon_uri": uri,
                    "color": "#6f9fd8" if entry.is_file() else "#e5a94e",
                    "glyph": "DIR" if entry.is_dir() else (entry.suffix.lstrip(".").upper()[:3] or "APP"),
                })
                if len(found) >= 10:
                    break
            if len(found) >= 10:
                break

        # Pad with charming fallback replicas if desktop has fewer than 4 icons so hunters never starve
        if len(found) < 4:
            for fb in FALLBACK_ICONS:
                if len(found) >= 6:
                    break
                found.append({
                    "id": fb["id"],
                    "name": fb["name"],
                    "source": "camp_fallback_replica",
                    "icon_uri": None,
                    "color": fb["color"],
                    "glyph": fb["glyph"],
                })

        self.icons = found
        return self.icons

    def _find_desktop_listview(self):
        if not (win32gui and os.name == "nt"):
            return None
        try:
            progman = win32gui.FindWindow("Progman", None)
            defview = win32gui.FindWindowEx(progman, 0, "SHELLDLL_DefView", None)
            if not defview:
                found = []
                def enum_cb(hwnd, _):
                    dv = win32gui.FindWindowEx(hwnd, 0, "SHELLDLL_DefView", None)
                    if dv:
                        found.append(dv)
                win32gui.EnumWindows(enum_cb, None)
                defview = found[0] if found else 0
            if not defview:
                return None
            return win32gui.FindWindowEx(defview, 0, "SysListView32", None) or None
        except Exception:
            return None

    def poll_real_moves(self) -> dict:
        """Best-effort read-only check of real Windows desktop icon coordinates. Never throws."""
        moved = []
        hwnd = self._find_desktop_listview()
        if not hwnd:
            self.real_tracking_available = False
            return {"available": False, "moved": []}
        try:
            LVM_GETITEMCOUNT = 0x1004
            LVM_GETITEMPOSITION = 0x1010
            count = win32gui.SendMessage(hwnd, LVM_GETITEMCOUNT, 0, 0)
            if count <= 0 or count > 200:
                return {"available": False, "moved": []}

            pid = wintypes.DWORD()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            PROCESS_VM_OPERATION = 0x0008
            PROCESS_VM_READ = 0x0010
            hproc = ctypes.windll.kernel32.OpenProcess(
                PROCESS_VM_OPERATION | PROCESS_VM_READ, False, pid.value
            )
            if not hproc:
                return {"available": False, "moved": []}
            try:
                MEM_COMMIT = 0x1000
                MEM_RESERVE = 0x2000
                MEM_RELEASE = 0x8000
                PAGE_READWRITE = 0x04
                remote_pt = ctypes.windll.kernel32.VirtualAllocEx(
                    hproc, None, 8, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE
                )
                if not remote_pt:
                    return {"available": False, "moved": []}
                try:
                    pt = wintypes.POINT()
                    read_bytes = ctypes.c_size_t()
                    curr = {}
                    for idx in range(min(count, 40)):
                        if win32gui.SendMessage(hwnd, LVM_GETITEMPOSITION, idx, remote_pt):
                            ok = ctypes.windll.kernel32.ReadProcessMemory(
                                hproc, remote_pt, ctypes.byref(pt), 8, ctypes.byref(read_bytes)
                            )
                            if ok:
                                curr[idx] = (pt.x, pt.y)
                    if self.last_positions:
                        for idx, (x, y) in curr.items():
                            prev = self.last_positions.get(idx)
                            if prev and (abs(x - prev[0]) > 24 or abs(y - prev[1]) > 24):
                                moved.append({"index": idx, "dx": x - prev[0], "dy": y - prev[1]})
                    self.last_positions = curr
                    self.real_tracking_available = True
                finally:
                    ctypes.windll.kernel32.VirtualFreeEx(hproc, remote_pt, 0, MEM_RELEASE)
            finally:
                ctypes.windll.kernel32.CloseHandle(hproc)
        except Exception:
            self.real_tracking_available = False
            return {"available": False, "moved": []}
        return {"available": self.real_tracking_available, "moved": moved}
