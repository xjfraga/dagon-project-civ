"""Read-only project directory watcher & milestone progress engine for Dagon Project Civ.

Strictly metadata-only: never modifies, deletes, or reads the contents of user project files.
Skips empty files, dependency trees, caches, and build artifacts so noise never triggers fake progress.
"""

import os
import stat
from pathlib import Path

MILESTONES = (0, 20, 40, 60, 80, 100)

ERA_INFO = {
    0: {"id": "era_00", "percent": 0, "name": "原始露宿", "tagline": "空空如也的荒野，三人围着篝火等你的第一行创作"},
    20: {"id": "era_20", "percent": 20, "name": "石器部落", "tagline": "兽皮窝棚与打石台立起来了，项目迈出第一步"},
    40: {"id": "era_40", "percent": 40, "name": "农耕村落", "tagline": "木屋炊烟与田垄成片，核心骨架已经成型"},
    60: {"id": "era_60", "percent": 60, "name": "城镇工坊", "tagline": "石板街巷与工坊水车转起来，功能越打越实"},
    80: {"id": "era_80", "percent": 80, "name": "蒸汽电力", "tagline": "红砖厂房与路灯亮起，项目离交付只差临门一脚"},
    100: {"id": "era_100", "percent": 100, "name": "现代社会", "tagline": "项目已交工！三人住进滨河现代城，从此自在生活"},
}

IGNORED_DIRS = {
    ".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv", "env",
    "dist", "build", "out", "target", ".next", ".nuxt", ".cache", ".parcel-cache",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".idea", ".vscode", "coverage",
    "tmp", "temp", "logs", "bin", "obj", ".gradle", ".dart_tool",
}

IGNORED_EXTS = {
    ".pyc", ".pyo", ".pyd", ".tmp", ".temp", ".log", ".bak", ".swp", ".swo",
    ".lock", ".DS_Store", ".map", ".o", ".obj", ".exe", ".dll", ".pdb",
}

IGNORED_NAMES = {
    "thumbs.db", "desktop.ini", ".ds_store", "package-lock.json", "yarn.lock",
    "pnpm-lock.yaml", "poetry.lock", "cargo.lock",
}

# Minimum net increase of non-empty valid files required to ask the user about advancing to the next milestone
MIN_CHANGES_TO_ASK = 2


def next_milestone(progress: int):
    for m in MILESTONES:
        if m > progress:
            return m
    return None


def scan_project_dir(root_path: str) -> dict:
    """Count regular files without opening them or following links out of the project."""
    result = dict(exists=False, valid_files=0, total_bytes=0, ignored_skipped=0, empty_skipped=0)
    root = Path(root_path)
    pending = [root]
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as entries:
                if folder == root:
                    result["exists"] = True
                for entry in entries:
                    name = entry.name.lower()
                    if name.startswith((".", "~$")) or name in IGNORED_NAMES:
                        result["ignored_skipped"] += 1
                        continue
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        result["ignored_skipped"] += 1
                        continue
                    # Skip junctions as well as symlinks on Windows.
                    if getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        result["ignored_skipped"] += 1
                    elif stat.S_ISDIR(st.st_mode):
                        if name in IGNORED_DIRS:
                            result["ignored_skipped"] += 1
                        else:
                            pending.append(Path(entry.path))
                    elif not stat.S_ISREG(st.st_mode) or os.path.splitext(name)[1] in IGNORED_EXTS:
                        result["ignored_skipped"] += 1
                    elif st.st_size == 0:
                        result["empty_skipped"] += 1
                    else:
                        result["valid_files"] += 1
                        result["total_bytes"] += st.st_size
        except OSError:
            result["ignored_skipped"] += 1
    return result
