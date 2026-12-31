"""Cross-platform system metrics, volume control, OS Settings launcher, and screen lock."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional

import psutil

SETTINGS_URIS: Dict[str, str] = {
    "main": "ms-settings:",
    "home": "ms-settings:",
    "display": "ms-settings:display",
    "sound": "ms-settings:sound",
    "notifications": "ms-settings:notifications",
    "power": "ms-settings:powersleep",
    "battery": "ms-settings:batterysaver",
    "storage": "ms-settings:storagesense",
    "wifi": "ms-settings:network-wifi",
    "network": "ms-settings:network-status",
    "bluetooth": "ms-settings:bluetooth",
    "personalization": "ms-settings:personalization",
    "apps": "ms-settings:appsfeatures",
    "privacy": "ms-settings:privacy",
    "update": "ms-settings:windowsupdate",
    "time": "ms-settings:dateandtime",
    "startup": "ms-settings:startupapps",
}

MACOS_SETTINGS_URIS: Dict[str, str] = {
    "main": "x-apple.systempreferences:",
    "home": "x-apple.systempreferences:",
    "display": "x-apple.systempreferences:com.apple.Displays-Settings.extension",
    "sound": "x-apple.systempreferences:com.apple.Sound-Settings.extension",
    "notifications": "x-apple.systempreferences:com.apple.Notifications-Settings.extension",
    "battery": "x-apple.systempreferences:com.apple.Battery-Settings.extension",
    "wifi": "x-apple.systempreferences:com.apple.wifi-settings-extension",
    "network": "x-apple.systempreferences:com.apple.Network-Settings.extension",
    "bluetooth": "x-apple.systempreferences:com.apple.BluetoothSettings",
    "privacy": "x-apple.systempreferences:com.apple.preference.security",
    "update": "x-apple.systempreferences:com.apple.Software-Update-Settings.extension",
    "time": "x-apple.systempreferences:com.apple.Date-Time-Settings.extension",
}


def get_system_status() -> Dict[str, Any]:
    """Query real CPU, RAM, disk storage, and battery information via psutil."""
    cpu_pct = psutil.cpu_percent(interval=0.25)
    vm = psutil.virtual_memory()
    disks: List[Dict[str, Any]] = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
            disks.append({
                "drive": part.mountpoint,
                "total_gb": round(usage.total / (1024 ** 3), 1),
                "used_gb": round(usage.used / (1024 ** 3), 1),
                "free_gb": round(usage.free / (1024 ** 3), 1),
                "percent": usage.percent,
            })
        except (PermissionError, OSError):
            continue

    battery_info: Optional[Dict[str, Any]] = None
    batt = psutil.sensors_battery()
    if batt is not None:
        secs_left = None if batt.secsleft in (psutil.POWER_TIME_UNLIMITED, psutil.POWER_TIME_UNKNOWN, -1, -2) else int(batt.secsleft)
        battery_info = {
            "percent": round(batt.percent, 1),
            "power_plugged": bool(batt.power_plugged),
            "seconds_left": secs_left,
        }

    return {
        "ok": True,
        "cpu_percent": cpu_pct,
        "cpu_cores": psutil.cpu_count(logical=True),
        "ram": {
            "total_gb": round(vm.total / (1024 ** 3), 1),
            "used_gb": round(vm.used / (1024 ** 3), 1),
            "available_gb": round(vm.available / (1024 ** 3), 1),
            "percent": vm.percent,
        },
        "disks": disks,
        "battery": battery_info,
    }


def _get_volume_interface():
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    devices = AudioUtilities.GetSpeakers()
    if hasattr(devices, "EndpointVolume") and devices.EndpointVolume is not None:
        return devices.EndpointVolume
    interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))


def set_system_volume(level: Optional[int] = None, mute: Optional[bool] = None) -> Dict[str, Any]:
    """Adjust master speaker volume (0-100) and/or mute state on Windows, macOS, or Linux."""
    if sys.platform == "win32":
        try:
            import comtypes

            comtypes.CoInitialize()
            try:
                endpoint = _get_volume_interface()
                if level is not None:
                    clamped = max(0, min(100, int(level)))
                    endpoint.SetMasterVolumeLevelScalar(clamped / 100.0, None)
                if mute is not None:
                    endpoint.SetMute(1 if mute else 0, None)
                cur_level = round(endpoint.GetMasterVolumeLevelScalar() * 100)
                cur_mute = bool(endpoint.GetMute())
                return {
                    "ok": True,
                    "volume_percent": cur_level,
                    "muted": cur_mute,
                    "message": f"Volume set to {cur_level}%{' (muted)' if cur_mute else ''}.",
                }
            finally:
                comtypes.CoUninitialize()
        except Exception as exc:
            return {"ok": False, "error": f"Unable to adjust system volume: {exc}"}

    if sys.platform == "darwin":
        cmds: List[str] = []
        if level is not None:
            clamped = max(0, min(100, int(level)))
            cmds.append(f"output volume {clamped}")
        if mute is not None:
            cmds.append(f"output muted {'true' if mute else 'false'}")
        if cmds:
            script = "set volume " + " ".join(cmds)
            res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
            if res.returncode != 0:
                return {"ok": False, "error": res.stderr.strip() or "osascript volume failed."}
        info = subprocess.run(["osascript", "-e", "get volume settings"], capture_output=True, text=True)
        return {"ok": True, "message": info.stdout.strip() or "Volume updated."}

    # Linux: PipeWire (wpctl) -> PulseAudio (pactl) -> ALSA (amixer)
    if shutil.which("wpctl"):
        if level is not None:
            clamped = max(0, min(100, int(level)))
            subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{clamped}%"], check=False)
        if mute is not None:
            subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if mute else "0"], check=False)
        return {"ok": True, "message": f"Adjusted volume via PipeWire (level={level}, mute={mute})."}
    if shutil.which("pactl"):
        if level is not None:
            clamped = max(0, min(100, int(level)))
            subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{clamped}%"], check=False)
        if mute is not None:
            subprocess.run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if mute else "0"], check=False)
        return {"ok": True, "message": f"Adjusted volume via PulseAudio (level={level}, mute={mute})."}
    if shutil.which("amixer"):
        if level is not None:
            clamped = max(0, min(100, int(level)))
            subprocess.run(["amixer", "-D", "pulse", "sset", "Master", f"{clamped}%"], check=False)
        if mute is not None:
            subprocess.run(["amixer", "-D", "pulse", "sset", "Master", "mute" if mute else "unmute"], check=False)
        return {"ok": True, "message": f"Adjusted volume via ALSA (level={level}, mute={mute})."}
    return {"ok": False, "error": "No Linux volume utility found (install pipewire/wpctl, pactl, or alsa-utils/amixer)."}


def open_windows_settings(page: str = "main") -> Dict[str, Any]:
    """Open OS Settings on Windows, macOS, or Linux (kept tool name for compatibility)."""
    key = page.strip().lower() or "main"

    if sys.platform == "win32":
        uri = SETTINGS_URIS.get(key)
        if not uri:
            return {
                "ok": False,
                "error": f"Unknown settings page '{page}'. Supported: {', '.join(sorted(SETTINGS_URIS))}",
            }
        os.startfile(uri)  # type: ignore[attr-defined]
        return {"ok": True, "page": key, "uri": uri, "message": f"Opened Windows Settings ({key})."}

    if sys.platform == "darwin":
        uri = MACOS_SETTINGS_URIS.get(key, MACOS_SETTINGS_URIS["main"])
        subprocess.Popen(["open", uri], close_fds=True)
        return {"ok": True, "page": key, "uri": uri, "message": f"Opened macOS System Settings ({key})."}

    # Linux desktop settings
    for tool in ("gnome-control-center", "systemsettings", "xfce4-settings-manager"):
        found = shutil.which(tool)
        if found:
            args = [found, key] if tool == "gnome-control-center" and key not in ("main", "home") else [found]
            subprocess.Popen(args, close_fds=True)
            return {"ok": True, "page": key, "message": f"Opened system settings ({tool})."}
    return {"ok": False, "error": "No supported Linux settings app found (gnome-control-center, systemsettings, xfce4-settings-manager)."}


open_os_settings = open_windows_settings


def lock_computer() -> Dict[str, Any]:
    """Lock the screen on Windows, macOS, or Linux (always requires user confirmation)."""
    if sys.platform == "win32":
        ok = ctypes.windll.user32.LockWorkStation()
        if ok:
            return {"ok": True, "message": "Workstation locked."}
        return {"ok": False, "error": "Windows declined LockWorkStation request."}

    if sys.platform == "darwin":
        res = subprocess.run(["pmset", "displaysleepnow"], capture_output=True, text=True)
        if res.returncode == 0:
            return {"ok": True, "message": "Screen locked / display slept."}
        return {"ok": False, "error": res.stderr.strip() or "Could not lock macOS display."}

    # Linux
    if shutil.which("loginctl"):
        res = subprocess.run(["loginctl", "lock-session"], capture_output=True, text=True)
        if res.returncode == 0:
            return {"ok": True, "message": "Session locked."}
    if shutil.which("xdg-screensaver"):
        res = subprocess.run(["xdg-screensaver", "lock"], capture_output=True, text=True)
        if res.returncode == 0:
            return {"ok": True, "message": "Screen locked."}
    return {"ok": False, "error": "No supported Linux lock utility found (loginctl or xdg-screensaver)."}
