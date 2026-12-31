"""JSON configuration manager with atomic saves, defaults, and preset support."""

from __future__ import annotations

import copy
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from pixels.core.constants import (
    CONFIG_FILE,
    DEFAULT_AI,
    DEFAULT_COMPANION,
    DEFAULT_IDENTITY,
    DEFAULT_PERMISSIONS,
    DEFAULT_STARTUP,
    DEFAULT_VOICE,
    USER_PRESETS_DIR,
)

STARTUP_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_REG_NAME = "HolographStudios.Pixels"


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    result = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = copy.deepcopy(v)
    return result


def default_config() -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "identity": copy.deepcopy(DEFAULT_IDENTITY),
        "companion": copy.deepcopy(DEFAULT_COMPANION),
        "voice": copy.deepcopy(DEFAULT_VOICE),
        "ai": copy.deepcopy(DEFAULT_AI),
        "permissions": copy.deepcopy(DEFAULT_PERMISSIONS),
        "startup": copy.deepcopy(DEFAULT_STARTUP),
    }


def suggest_wake_word(name: str) -> str:
    """Return the default wake word corresponding to an assistant name."""
    clean = name.strip() or "Pixels"
    return f"Hey {clean}"


class ConfigManager:
    """Manages loading, querying, updating, and atomically persisting config.json."""

    def __init__(self, config_path: Optional[Path] = None) -> None:
        self.path = config_path or CONFIG_FILE
        self._lock = threading.RLock()
        self._data: Dict[str, Any] = default_config()
        self.load()

    def load(self) -> Dict[str, Any]:
        with self._lock:
            defaults = default_config()
            if self.path.exists():
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        self._data = _deep_merge(defaults, raw)
                    else:
                        self._data = defaults
                except Exception:
                    self._data = defaults
            else:
                self._data = defaults
            return copy.deepcopy(self._data)

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)

    @property
    def data(self) -> Dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def get(self, section: str, key: str, default: Any = None) -> Any:
        with self._lock:
            sec = self._data.get(section, {})
            if isinstance(sec, dict):
                return copy.deepcopy(sec.get(key, default))
            return default

    def section(self, section: str) -> Dict[str, Any]:
        with self._lock:
            sec = self._data.get(section, {})
            return copy.deepcopy(sec) if isinstance(sec, dict) else {}

    def set(self, section: str, key: str, value: Any, autosave: bool = True) -> None:
        with self._lock:
            if section not in self._data or not isinstance(self._data[section], dict):
                self._data[section] = {}
            self._data[section][key] = copy.deepcopy(value)
            if autosave:
                self.save()

    def update_section(self, section: str, values: Dict[str, Any], autosave: bool = True) -> None:
        with self._lock:
            if section not in self._data or not isinstance(self._data[section], dict):
                self._data[section] = {}
            self._data[section] = _deep_merge(self._data[section], values)
            if autosave:
                self.save()

    def reset_defaults(self) -> None:
        with self._lock:
            self._data = default_config()
            self.save()

    # Character preset persistence
    @staticmethod
    def list_presets(presets_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
        target = presets_dir or USER_PRESETS_DIR
        target.mkdir(parents=True, exist_ok=True)
        presets: List[Dict[str, Any]] = []
        for fp in sorted(target.glob("*.json")):
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("preset_name"):
                    data["_file"] = str(fp)
                    presets.append(data)
            except Exception:
                continue
        return presets

    @staticmethod
    def save_preset(preset_name: str, preset_data: Dict[str, Any], presets_dir: Optional[Path] = None) -> Path:
        target = presets_dir or USER_PRESETS_DIR
        target.mkdir(parents=True, exist_ok=True)
        slug = "".join(c.lower() if c.isalnum() else "_" for c in preset_name.strip()).strip("_") or "preset"
        payload = copy.deepcopy(preset_data)
        payload["preset_name"] = preset_name.strip()
        fp = target / f"{slug}.json"
        fp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return fp

    @staticmethod
    def delete_preset(preset_path: str | Path) -> bool:
        fp = Path(preset_path)
        if fp.exists() and fp.suffix == ".json":
            fp.unlink()
            return True
        return False


def _launch_command(script_path: Optional[Path] = None) -> List[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--minimized"]
    entry = script_path or (Path(__file__).resolve().parent.parent.parent / "main.py")
    py_exe = Path(sys.executable)
    if sys.platform == "win32":
        pyw = py_exe.with_name("pythonw.exe")
        runner = pyw if pyw.exists() else py_exe
    else:
        runner = py_exe
    return [str(runner), str(entry), "--minimized"]


def _macos_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / "com.holographstudios.pixels.plist"


def _linux_autostart_path() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(xdg) / "autostart" / "pixels.desktop"


def get_startup_enabled() -> bool:
    """Check whether Pixels is registered to launch at login on Windows, macOS, or Linux."""
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH, 0, winreg.KEY_READ) as key:
                winreg.QueryValueEx(key, STARTUP_REG_NAME)
                return True
        except FileNotFoundError:
            return False
        except Exception:
            return False
    if sys.platform == "darwin":
        return _macos_plist_path().exists()
    return _linux_autostart_path().exists()


def set_startup_enabled(enabled: bool, script_path: Optional[Path] = None) -> bool:
    """Register or unregister Pixels at user login (no admin privileges required)."""
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
                if enabled:
                    parts = _launch_command(script_path)
                    cmd = " ".join(f'"{p}"' if " " in p or "\\" in p else p for p in parts)
                    winreg.SetValueEx(key, STARTUP_REG_NAME, 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(key, STARTUP_REG_NAME)
                    except FileNotFoundError:
                        pass
            return True
        except Exception:
            return False

    if sys.platform == "darwin":
        plist = _macos_plist_path()
        try:
            if enabled:
                import plistlib

                plist.parent.mkdir(parents=True, exist_ok=True)
                data = {
                    "Label": "com.holographstudios.pixels",
                    "ProgramArguments": _launch_command(script_path),
                    "RunAtLoad": True,
                }
                plist.write_bytes(plistlib.dumps(data))
            elif plist.exists():
                plist.unlink()
            return True
        except Exception:
            return False

    # Linux XDG Autostart
    desktop = _linux_autostart_path()
    try:
        if enabled:
            desktop.parent.mkdir(parents=True, exist_ok=True)
            parts = _launch_command(script_path)
            exec_line = " ".join(f'"{p}"' if " " in p else p for p in parts)
            desktop.write_text(
                "[Desktop Entry]\n"
                "Type=Application\n"
                "Name=Pixels\n"
                "Comment=Pixel-art AI desktop companion by Holograph Studios\n"
                f"Exec={exec_line}\n"
                "Terminal=false\n"
                "X-GNOME-Autostart-enabled=true\n",
                encoding="utf-8",
            )
        elif desktop.exists():
            desktop.unlink()
        return True
    except Exception:
        return False


# Backwards-compatible aliases
get_windows_startup_enabled = get_startup_enabled
set_windows_startup_enabled = set_startup_enabled
