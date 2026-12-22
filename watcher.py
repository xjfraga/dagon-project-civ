"""Read-only project directory watcher & milestone progress engine for Dagon Project Civ.

Strictly metadata-only: never modifies, deletes, or reads the contents of user project files.
Skips empty files, dependency trees, caches, and build artifacts so noise never triggers fake progress.
"""

import hashlib
import json
import os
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

# Minimum new/changed non-empty valid files required to ask the user about advancing to the next milestone
MIN_CHANGES_TO_ASK = 2


def next_milestone(progress: int):
    for m in MILESTONES:
        if m > progress:
            return m
    return None


def scan_project_dir(root_path: str) -> dict:
    """Scan a project directory read-only, collecting only relative paths, byte sizes, and mtime_ns."""
    root = Path(root_path)
    if not root.exists() or not root.is_dir():
        return {
            "exists": False,
            "valid_files": 0,
            "total_bytes": 0,
            "ignored_skipped": 0,
            "empty_skipped": 0,
            "files": {},
            "fingerprint": "missing",
        }

    files = {}
    total_bytes = 0
    ignored_skipped = 0
    empty_skipped = 0
    max_files = 4000

    for dirpath, dirnames, filenames in os.walk(root):
        # Prune ignored directories in-place so we never descend into node_modules/.git
        kept = []
        for d in dirnames:
            if d.lower() in IGNORED_DIRS or d.startswith("."):
                ignored_skipped += 1
            else:
                kept.append(d)
        dirnames[:] = kept

        for fname in filenames:
            lower = fname.lower()
            ext = Path(fname).suffix.lower()
            if lower in IGNORED_NAMES or ext in IGNORED_EXTS or fname.startswith("~$"):
                ignored_skipped += 1
                continue
            full = Path(dirpath) / fname
            try:
                st = full.stat()
            except OSError:
                continue
            if st.st_size <= 0:
                empty_skipped += 1
                continue
            rel = str(full.relative_to(root)).replace("\\", "/")
            files[rel] = [st.st_size, st.st_mtime_ns]
            total_bytes += st.st_size
            if len(files) >= max_files:
                break
        if len(files) >= max_files:
            break

    digest = hashlib.sha256(
        json.dumps(sorted(files.items()), separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:16]

    return {
        "exists": True,
        "valid_files": len(files),
        "total_bytes": total_bytes,
        "ignored_skipped": ignored_skipped,
        "empty_skipped": empty_skipped,
        "files": files,
        "fingerprint": digest,
    }


def diff_snapshots(prev_files: dict, curr_files: dict) -> dict:
    """Compare previous and current valid-file snapshots without ever penalizing deletions."""
    added = []
    modified = []
    for rel, meta in curr_files.items():
        if rel not in prev_files:
            added.append(rel)
        elif prev_files[rel] != meta:
            modified.append(rel)
    return {
        "added": len(added),
        "modified": len(modified),
        "changed_total": len(added) + len(modified),
        "sample_names": (added + modified)[:4],
    }
