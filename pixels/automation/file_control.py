"""Safe file and folder operations with system-path protection and Recycle Bin delete."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

from pixels.automation.permissions import expand_safe_path, is_protected_system_path


def open_file_or_folder(path: str) -> Dict[str, Any]:
    target = expand_safe_path(path)
    if not target.exists():
        return {"ok": False, "error": f"Path does not exist: {target}"}
    if sys.platform == "win32":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)], close_fds=True)
    else:
        subprocess.Popen(["xdg-open", str(target)], close_fds=True)
    return {"ok": True, "path": str(target), "message": f"Opened {target.name or target}."}


def create_folder(path: str) -> Dict[str, Any]:
    target = expand_safe_path(path)
    if is_protected_system_path(target):
        return {"ok": False, "error": f"Refused to create folder inside protected system path: {target}"}
    target.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "path": str(target), "message": f"Created folder: {target}"}


def rename_file(path: str, new_name: str) -> Dict[str, Any]:
    src = expand_safe_path(path)
    if not src.exists():
        return {"ok": False, "error": f"Source does not exist: {src}"}
    if is_protected_system_path(src):
        return {"ok": False, "error": f"Refused to rename protected system path: {src}"}
    clean_name = Path(new_name.strip()).name
    if not clean_name or clean_name in (".", ".."):
        return {"ok": False, "error": "Invalid new name."}
    dest = src.parent / clean_name
    if dest.exists():
        return {"ok": False, "error": f"A file or folder already exists at: {dest}"}
    src.rename(dest)
    return {"ok": True, "old_path": str(src), "new_path": str(dest), "message": f"Renamed to {clean_name}."}


def move_file(source: str, destination: str) -> Dict[str, Any]:
    src = expand_safe_path(source)
    dst = expand_safe_path(destination)
    if not src.exists():
        return {"ok": False, "error": f"Source does not exist: {src}"}
    if is_protected_system_path(src) or is_protected_system_path(dst):
        return {"ok": False, "error": "Refused to move into or out of a protected system directory."}
    dst.parent.mkdir(parents=True, exist_ok=True)
    moved = shutil.move(str(src), str(dst))
    return {"ok": True, "source": str(src), "destination": str(moved), "message": f"Moved to {moved}."}


def copy_file(source: str, destination: str) -> Dict[str, Any]:
    src = expand_safe_path(source)
    dst = expand_safe_path(destination)
    if not src.exists():
        return {"ok": False, "error": f"Source does not exist: {src}"}
    if is_protected_system_path(dst):
        return {"ok": False, "error": "Refused to copy into a protected system directory."}
    if src.is_dir():
        target = dst / src.name if dst.exists() and dst.is_dir() else dst
        shutil.copytree(src, target)
        return {"ok": True, "source": str(src), "destination": str(target), "message": f"Copied folder to {target}."}
    if dst.exists() and dst.is_dir():
        target = dst / src.name
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        target = dst
    shutil.copy2(src, target)
    return {"ok": True, "source": str(src), "destination": str(target), "message": f"Copied file to {target}."}


def search_files(directory: str, pattern: str, max_results: int = 30) -> Dict[str, Any]:
    base = expand_safe_path(directory)
    if not base.exists() or not base.is_dir():
        return {"ok": False, "error": f"Search directory not found: {base}"}
    pat = pattern.strip() or "*"
    if "*" not in pat and "?" not in pat:
        pat = f"*{pat}*"
    matches: List[str] = []
    cap = max(1, min(100, int(max_results)))
    for fp in base.rglob(pat):
        matches.append(str(fp))
        if len(matches) >= cap:
            break
    return {"ok": True, "directory": str(base), "pattern": pat, "count": len(matches), "matches": matches}


def read_text_file(path: str, max_chars: int = 4000) -> Dict[str, Any]:
    """Read a UTF-8 text file safely, explicitly flagged as untrusted content."""
    target = expand_safe_path(path)
    if not target.exists() or not target.is_file():
        return {"ok": False, "error": f"File not found: {target}"}
    if target.stat().st_size > 2 * 1024 * 1024:
        return {"ok": False, "error": "File is too large (>2 MB) for quick preview."}
    limit = max(200, min(12000, int(max_chars)))
    text = target.read_text(encoding="utf-8", errors="replace")[:limit]
    return {
        "ok": True,
        "path": str(target),
        "untrusted_content": True,
        "content": text,
    }


def delete_file(path: str, use_recycle_bin: bool = True) -> Dict[str, Any]:
    """Delete a file or folder (moves to Windows Recycle Bin by default)."""
    target = expand_safe_path(path)
    if not target.exists():
        return {"ok": False, "error": f"Path does not exist: {target}"}
    if is_protected_system_path(target):
        return {"ok": False, "error": f"Refused to delete protected system path: {target}"}
    if use_recycle_bin:
        try:
            from send2trash import send2trash

            send2trash(str(target))
            return {"ok": True, "path": str(target), "method": "recycle_bin", "message": f"Moved to Recycle Bin: {target.name}"}
        except Exception:
            pass
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return {"ok": True, "path": str(target), "method": "permanent", "message": f"Deleted: {target.name}"}
