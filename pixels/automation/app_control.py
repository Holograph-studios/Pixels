"""Cross-platform application discovery, launch, close, and window management (Windows, macOS, Linux)."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

import psutil

# Common friendly aliases across Windows, macOS, and Linux
APP_ALIASES: Dict[str, List[str]] = {
    "visual studio code": ["code", "vscode", "Code.exe", "Visual Studio Code"],
    "vs code": ["code", "vscode", "Code.exe", "Visual Studio Code"],
    "vscode": ["code", "Code.exe", "Visual Studio Code"],
    "notepad": ["notepad.exe", "TextEdit", "gedit", "kate", "mousepad"],
    "text editor": ["notepad.exe", "TextEdit", "gedit", "kate", "mousepad"],
    "calculator": ["calc.exe", "Calculator", "gnome-calculator", "kcalc"],
    "calc": ["calc.exe", "Calculator", "gnome-calculator", "kcalc"],
    "paint": ["mspaint.exe", "Preview", "gimp", "pinta", "krita"],
    "file explorer": ["explorer.exe", "Finder", "nautilus", "dolphin", "thunar"],
    "explorer": ["explorer.exe", "Finder", "nautilus", "dolphin", "thunar"],
    "finder": ["Finder", "explorer.exe", "nautilus"],
    "files": ["explorer.exe", "Finder", "nautilus", "dolphin", "thunar"],
    "command prompt": ["cmd.exe", "Terminal", "gnome-terminal", "konsole", "xterm"],
    "cmd": ["cmd.exe", "Terminal", "gnome-terminal"],
    "powershell": ["powershell.exe", "pwsh"],
    "terminal": ["wt.exe", "powershell.exe", "Terminal", "iTerm", "gnome-terminal", "kitty", "alacritty", "konsole"],
    "windows terminal": ["wt.exe", "powershell.exe"],
    "task manager": ["taskmgr.exe", "Activity Monitor", "gnome-system-monitor", "htop"],
    "activity monitor": ["Activity Monitor", "taskmgr.exe", "gnome-system-monitor"],
    "snipping tool": ["snippingtool.exe", "Screenshot", "gnome-screenshot", "flameshot"],
    "chrome": ["chrome.exe", "Google Chrome", "google-chrome", "chromium"],
    "google chrome": ["chrome.exe", "Google Chrome", "google-chrome", "chromium"],
    "safari": ["Safari", "msedge.exe", "firefox"],
    "edge": ["msedge.exe", "Microsoft Edge", "microsoft-edge"],
    "microsoft edge": ["msedge.exe", "Microsoft Edge", "microsoft-edge"],
    "firefox": ["firefox.exe", "Firefox", "firefox"],
    "spotify": ["spotify.exe", "Spotify", "spotify"],
    "discord": ["discord.exe", "Discord", "discord"],
    "notes": ["Notes", "notepad.exe", "obsidian"],
}

_START_MENU_DIRS = [
    Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
]

_MAC_APP_DIRS = [
    Path("/Applications"),
    Path("/System/Applications"),
    Path.home() / "Applications",
]

_LINUX_DESKTOP_DIRS = [
    Path("/usr/share/applications"),
    Path("/usr/local/share/applications"),
    Path.home() / ".local" / "share" / "applications",
    Path("/var/lib/flatpak/exports/share/applications"),
    Path.home() / ".local" / "share" / "flatpak" / "exports" / "share" / "applications",
]

# Blocked sensitive system utilities that shouldn't be silently invoked by name
_BLOCKED_EXECUTABLES = {
    "regedit.exe", "reg.exe", "bcdedit.exe", "diskpart.exe",
    "format.com", "cipher.exe", "netsh.exe", "sc.exe", "schtasks.exe",
    "vssadmin.exe", "wbadmin.exe",
    "diskutil", "fdisk", "mkfs", "dd", "sudo", "su", "pkexec", "chmod", "chown",
}


def _scan_start_menu_shortcuts() -> List[Dict[str, str]]:
    found: List[Dict[str, str]] = []
    seen = set()
    for root in _START_MENU_DIRS:
        try:
            if not root.exists():
                continue
            for lnk in root.rglob("*.lnk"):
                try:
                    name = lnk.stem
                    low = name.lower()
                    if "uninstall" in low or low in seen:
                        continue
                    seen.add(low)
                    found.append({"name": name, "path": str(lnk), "source": "Start Menu"})
                except OSError:
                    continue
        except OSError:
            continue
    return found


def _scan_macos_apps() -> List[Dict[str, str]]:
    found: List[Dict[str, str]] = []
    seen = set()
    for root in _MAC_APP_DIRS:
        try:
            if not root.exists():
                continue
            for app in root.glob("*.app"):
                name = app.stem
                low = name.lower()
                if low in seen:
                    continue
                seen.add(low)
                found.append({"name": name, "path": str(app), "source": "Applications"})
            # Also check 1 level nested (e.g. /System/Applications/Utilities/*.app)
            for app in root.glob("*/*.app"):
                name = app.stem
                low = name.lower()
                if low in seen:
                    continue
                seen.add(low)
                found.append({"name": name, "path": str(app), "source": "Applications"})
        except OSError:
            continue
    return found


def _parse_desktop_file(fp: Path) -> Dict[str, str] | None:
    try:
        text = fp.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    name = ""
    exec_cmd = ""
    no_display = False
    in_entry = False
    for line in text.splitlines():
        s = line.strip()
        if s == "[Desktop Entry]":
            in_entry = True
            continue
        if s.startswith("[") and in_entry:
            break
        if not in_entry or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k = k.strip()
        v = v.strip()
        if k == "Name" and not name:
            name = v
        elif k == "Exec" and not exec_cmd:
            exec_cmd = v
        elif k == "NoDisplay" and v.lower() == "true":
            no_display = True
    if not name or not exec_cmd or no_display:
        return None
    return {"name": name, "exec": exec_cmd, "path": str(fp), "source": "Desktop Entry"}


def _scan_linux_apps() -> List[Dict[str, str]]:
    found: List[Dict[str, str]] = []
    seen = set()
    for root in _LINUX_DESKTOP_DIRS:
        try:
            if not root.exists():
                continue
            for fp in root.glob("*.desktop"):
                parsed = _parse_desktop_file(fp)
                if not parsed:
                    continue
                low = parsed["name"].lower()
                if low in seen:
                    continue
                seen.add(low)
                found.append(parsed)
        except OSError:
            continue
    return found


def search_installed_apps(query: str = "", max_results: int = 25) -> Dict[str, Any]:
    """Search installed applications on Windows, macOS, or Linux."""
    q = query.strip().lower()
    matches: List[Dict[str, str]] = []

    if sys.platform == "win32":
        for item in _scan_start_menu_shortcuts():
            if not q or q in item["name"].lower():
                matches.append(item)
        try:
            import winreg

            reg_paths = [
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            ]
            seen_names = {m["name"].lower() for m in matches}
            for hive, subkey in reg_paths:
                try:
                    with winreg.OpenKey(hive, subkey) as key:
                        for i in range(winreg.QueryInfoKey(key)[0]):
                            try:
                                name_k = winreg.EnumKey(key, i)
                                with winreg.OpenKey(key, name_k) as app_k:
                                    display, _ = winreg.QueryValueEx(app_k, "DisplayName")
                                    if isinstance(display, str) and display.strip():
                                        dl = display.strip().lower()
                                        if dl not in seen_names and (not q or q in dl):
                                            seen_names.add(dl)
                                            matches.append({"name": display.strip(), "path": "", "source": "Registry"})
                            except OSError:
                                continue
                except OSError:
                    continue
        except Exception:
            pass
    elif sys.platform == "darwin":
        for item in _scan_macos_apps():
            if not q or q in item["name"].lower():
                matches.append(item)
    else:
        for item in _scan_linux_apps():
            if not q or q in item["name"].lower():
                matches.append({"name": item["name"], "path": item["path"], "source": item["source"]})

    matches.sort(key=lambda m: (0 if m["source"] != "Registry" else 1, m["name"].lower()))
    return {
        "ok": True,
        "query": query,
        "count": len(matches[:max_results]),
        "apps": matches[:max_results],
    }


def _find_best_shortcut(target: str) -> Path | None:
    low = target.lower()
    shortcuts = _scan_start_menu_shortcuts()
    for item in shortcuts:
        if item["name"].lower() == low:
            return Path(item["path"])
    candidates = [item for item in shortcuts if low in item["name"].lower()]
    if candidates:
        candidates.sort(key=lambda x: len(x["name"]))
        return Path(candidates[0]["path"])
    return None


def _check_vscode_paths() -> Path | None:
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Microsoft VS Code" / "Code.exe",
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Microsoft VS Code" / "Code.exe",
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def open_app(app_name: str) -> Dict[str, Any]:
    """Safely launch an installed application on Windows, macOS, or Linux."""
    raw = app_name.strip().strip('"')
    if not raw:
        return {"ok": False, "error": "Application name is empty."}

    low = raw.lower()
    if any(ch in raw for ch in ("&", "|", ";", "`", "\n", "\r")):
        return {"ok": False, "error": "Invalid characters in application name."}
    if Path(low).name in _BLOCKED_EXECUTABLES:
        return {"ok": False, "error": f"Launching '{raw}' is blocked for safety."}

    candidates = APP_ALIASES.get(low, [raw])

    # ---- macOS ----
    if sys.platform == "darwin":
        p = Path(os.path.expanduser(raw))
        if p.exists() and p.suffix.lower() == ".app":
            subprocess.Popen(["open", str(p)], close_fds=True)
            return {"ok": True, "launched": str(p), "message": f"Opened {p.stem}."}
        mac_apps = _scan_macos_apps()
        for term in [raw, *candidates]:
            tl = term.lower()
            exact = [a for a in mac_apps if a["name"].lower() == tl]
            match = exact[0] if exact else next((a for a in mac_apps if tl in a["name"].lower()), None)
            if match:
                subprocess.Popen(["open", match["path"]], close_fds=True)
                return {"ok": True, "launched": match["path"], "message": f"Opened {match['name']}."}
        for cand in [raw, *candidates]:
            found = shutil.which(cand)
            if found and Path(found).name.lower() not in _BLOCKED_EXECUTABLES:
                subprocess.Popen([found], close_fds=True)
                return {"ok": True, "launched": found, "message": f"Opened {raw}."}
        # Last attempt: macOS `open -a`
        res = subprocess.run(["open", "-a", raw], capture_output=True, text=True)
        if res.returncode == 0:
            return {"ok": True, "launched": raw, "message": f"Opened {raw}."}
        return {"ok": False, "error": f"Could not find macOS application matching '{raw}'."}

    # ---- Linux ----
    if sys.platform != "win32":
        for cand in candidates:
            found = shutil.which(cand)
            if found and Path(found).name.lower() not in _BLOCKED_EXECUTABLES:
                subprocess.Popen([found], close_fds=True)
                return {"ok": True, "launched": found, "message": f"Opened {raw}."}
        linux_apps = _scan_linux_apps()
        for term in [raw, *candidates]:
            tl = term.lower()
            match = next((a for a in linux_apps if a["name"].lower() == tl), None)
            if not match:
                match = next((a for a in linux_apps if tl in a["name"].lower()), None)
            if match:
                parts = [tok for tok in shlex.split(match["exec"]) if not tok.startswith("%")]
                if parts and Path(parts[0]).name.lower() not in _BLOCKED_EXECUTABLES:
                    subprocess.Popen(parts, close_fds=True)
                    return {"ok": True, "launched": match["name"], "message": f"Opened {match['name']}."}
        return {"ok": False, "error": f"Could not find Linux application matching '{raw}'."}

    # ---- Windows ----
    p = Path(os.path.expandvars(os.path.expanduser(raw)))
    if p.exists() and p.suffix.lower() in (".exe", ".lnk"):
        if p.name.lower() in _BLOCKED_EXECUTABLES:
            return {"ok": False, "error": f"Launching '{p.name}' is blocked for safety."}
        os.startfile(str(p))  # type: ignore[attr-defined]
        return {"ok": True, "launched": str(p), "message": f"Opened {p.stem}."}

    for cand in candidates:
        if cand.lower() in ("code", "vscode", "code.exe"):
            vs_path = _check_vscode_paths()
            if vs_path:
                subprocess.Popen([str(vs_path)], close_fds=True)
                return {"ok": True, "launched": str(vs_path), "message": "Opened Visual Studio Code."}
        found = shutil.which(cand)
        if found and Path(found).name.lower() not in _BLOCKED_EXECUTABLES:
            subprocess.Popen([found], shell=False, close_fds=True)
            return {"ok": True, "launched": found, "message": f"Opened {raw}."}

    for term in [raw, *candidates]:
        lnk = _find_best_shortcut(term)
        if lnk is not None:
            os.startfile(str(lnk))  # type: ignore[attr-defined]
            return {"ok": True, "launched": str(lnk), "message": f"Opened {lnk.stem}."}

    return {"ok": False, "error": f"Could not find an installed application matching '{raw}'."}


def close_app(process_name: str) -> Dict[str, Any]:
    """Gracefully terminate matching user application processes (after confirmation)."""
    q = process_name.strip().lower()
    if not q:
        return {"ok": False, "error": "Process name is empty."}
    if sys.platform == "win32" and not q.endswith(".exe"):
        aliases = APP_ALIASES.get(q, [])
        exe_hints = [a.lower() for a in aliases if a.lower().endswith(".exe")]
    elif sys.platform == "win32":
        exe_hints = [q]
    else:
        exe_hints = []

    protected = {
        "explorer.exe", "csrss.exe", "wininit.exe", "services.exe", "lsass.exe", "dwm.exe", "system",
        "windowserver", "loginwindow", "finder", "dock", "launchd", "kernel_task",
        "systemd", "xorg", "xwayland", "wayland", "gnome-shell", "kwin_x11", "kwin_wayland", "plasmashell",
    }
    matched: List[psutil.Process] = []
    current_pid = os.getpid()

    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info["name"] or "").lower()
            if proc.info["pid"] == current_pid or pname in protected:
                continue
            if exe_hints:
                if pname in exe_hints:
                    matched.append(proc)
            elif q in pname:
                matched.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    if not matched:
        return {"ok": False, "error": f"No running application matching '{process_name}' was found."}

    closed = 0
    errors: List[str] = []
    for proc in matched:
        try:
            proc.terminate()
            closed += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied) as exc:
            errors.append(str(exc))

    return {
        "ok": closed > 0,
        "closed_count": closed,
        "target": process_name,
        "message": f"Sent close signal to {closed} process(es) matching '{process_name}'.",
        "errors": errors[:5],
    }


def list_windows() -> Dict[str, Any]:
    """List visible top-level desktop windows on Windows, macOS, or Linux."""
    if sys.platform == "win32":
        windows: List[Dict[str, Any]] = []
        try:
            import win32gui

            def _enum_cb(hwnd: int, _ctx: Any) -> bool:
                if win32gui.IsWindowVisible(hwnd):
                    title = win32gui.GetWindowText(hwnd).strip()
                    if title:
                        windows.append({"hwnd": hwnd, "title": title})
                return True

            win32gui.EnumWindows(_enum_cb, None)
            return {"ok": True, "count": len(windows), "windows": windows[:40]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    if sys.platform == "darwin":
        script = 'tell application "System Events" to get name of every process whose visible is true'
        try:
            res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=6)
            if res.returncode != 0:
                return {"ok": False, "error": res.stderr.strip() or "AppleScript permission required (Accessibility)."}
            names = [n.strip() for n in res.stdout.split(",") if n.strip()]
            return {"ok": True, "count": len(names), "windows": [{"title": n} for n in names[:40]]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # Linux (wmctrl or xdotool)
    if shutil.which("wmctrl"):
        try:
            res = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True, timeout=5)
            wins = []
            for line in res.stdout.splitlines():
                parts = line.split(None, 3)
                if len(parts) == 4:
                    wins.append({"id": parts[0], "title": parts[3]})
            return {"ok": True, "count": len(wins), "windows": wins[:40]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    if shutil.which("xdotool"):
        try:
            res = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "."], capture_output=True, text=True, timeout=5)
            wins = []
            for wid in res.stdout.splitlines()[:40]:
                name_r = subprocess.run(["xdotool", "getwindowname", wid], capture_output=True, text=True, timeout=2)
                t = name_r.stdout.strip()
                if t:
                    wins.append({"id": wid, "title": t})
            return {"ok": True, "count": len(wins), "windows": wins}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return {"ok": False, "error": "Install `wmctrl` or `xdotool` on Linux to list desktop windows."}


def control_window(title_query: str, action: str) -> Dict[str, Any]:
    """Switch to (focus), minimize, maximize, or restore a desktop window."""
    act = action.strip().lower()
    if act not in ("focus", "switch", "minimize", "maximize", "restore"):
        return {"ok": False, "error": f"Unsupported window action '{action}'. Use focus, minimize, maximize, or restore."}

    q = title_query.strip()
    if not q:
        return {"ok": False, "error": "Window title query is empty."}

    if sys.platform == "win32":
        import win32con
        import win32gui

        ql = q.lower()
        target_hwnd = None
        target_title = ""

        def _find_cb(hwnd: int, _ctx: Any) -> bool:
            nonlocal target_hwnd, target_title
            if win32gui.IsWindowVisible(hwnd):
                title = win32gui.GetWindowText(hwnd).strip()
                if title and ql in title.lower():
                    if target_hwnd is None or len(title) < len(target_title):
                        target_hwnd = hwnd
                        target_title = title
            return True

        win32gui.EnumWindows(_find_cb, None)
        if target_hwnd is None:
            return {"ok": False, "error": f"No open window found matching '{title_query}'."}

        try:
            if act == "minimize":
                win32gui.ShowWindow(target_hwnd, win32con.SW_MINIMIZE)
            elif act == "maximize":
                win32gui.ShowWindow(target_hwnd, win32con.SW_MAXIMIZE)
            elif act == "restore":
                win32gui.ShowWindow(target_hwnd, win32con.SW_RESTORE)
            else:
                if win32gui.IsIconic(target_hwnd):
                    win32gui.ShowWindow(target_hwnd, win32con.SW_RESTORE)
                win32gui.SetForegroundWindow(target_hwnd)
            return {"ok": True, "window": target_title, "action": act, "message": f"Performed '{act}' on '{target_title}'."}
        except Exception as exc:
            return {"ok": False, "error": f"Could not control window '{target_title}': {exc}"}

    if sys.platform == "darwin":
        safe_q = q.replace('"', '\\"')
        if act in ("focus", "switch", "restore"):
            script = f'tell application "{safe_q}" to activate'
        elif act == "minimize":
            script = f'tell application "System Events" to set value of attribute "AXMinimized" of window 1 of process "{safe_q}" to true'
        else:
            script = f'tell application "System Events" to set frontmost of process "{safe_q}" to true'
        try:
            res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=6)
            if res.returncode == 0:
                return {"ok": True, "window": q, "action": act, "message": f"Performed '{act}' on '{q}'."}
            return {"ok": False, "error": res.stderr.strip() or f"Failed to control '{q}'."}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    # Linux (wmctrl / xdotool)
    if shutil.which("wmctrl"):
        if act in ("focus", "switch", "restore"):
            cmd = ["wmctrl", "-a", q]
        elif act == "maximize":
            cmd = ["wmctrl", "-r", q, "-b", "add,maximized_vert,maximized_horz"]
        else:
            cmd = ["wmctrl", "-r", q, "-b", "add,hidden"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        if res.returncode == 0:
            return {"ok": True, "window": q, "action": act, "message": f"Performed '{act}' on '{q}'."}
        return {"ok": False, "error": res.stderr.strip() or f"wmctrl could not find '{q}'."}

    if shutil.which("xdotool"):
        if act in ("focus", "switch", "restore"):
            cmd = ["xdotool", "search", "--name", q, "windowactivate"]
        elif act == "minimize":
            cmd = ["xdotool", "search", "--name", q, "windowminimize"]
        else:
            cmd = ["xdotool", "search", "--name", q, "windowactivate"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        if res.returncode == 0:
            return {"ok": True, "window": q, "action": act, "message": f"Performed '{act}' on '{q}'."}
        return {"ok": False, "error": res.stderr.strip() or f"xdotool could not find '{q}'."}

    return {"ok": False, "error": "Install `wmctrl` or `xdotool` on Linux to control windows."}
