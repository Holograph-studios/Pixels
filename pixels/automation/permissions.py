"""Permission manager, path safety checks, and emergency stop controller."""

from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from pixels.core.config import ConfigManager
from pixels.core.events import ActionHistoryLogger

# Sensitive OS directories that must never be modified or deleted by Pixels
if sys.platform == "win32":
    _PROTECTED_PREFIXES: Tuple[str, ...] = (
        os.environ.get("WINDIR", r"C:\Windows").lower(),
        os.environ.get("PROGRAMFILES", r"C:\Program Files").lower(),
        os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)").lower(),
        r"c:\programdata\microsoft",
    )
elif sys.platform == "darwin":
    _PROTECTED_PREFIXES = (
        "/system",
        "/library",
        "/usr",
        "/bin",
        "/sbin",
        "/etc",
        "/private/etc",
    )
else:
    _PROTECTED_PREFIXES = (
        "/etc",
        "/usr",
        "/bin",
        "/sbin",
        "/boot",
        "/lib",
        "/lib64",
        "/sys",
        "/proc",
        "/dev",
    )

# Maps each allowlisted action name to its permission config key
ACTION_PERMISSION_KEY: Dict[str, str] = {
    "search_apps": "search_apps",
    "open_app": "open_app",
    "close_app": "close_app",
    "list_windows": "window_control",
    "control_window": "window_control",
    "open_file_or_folder": "open_file_folder",
    "create_folder": "create_folder",
    "rename_file": "rename_file",
    "move_file": "move_file",
    "copy_file": "copy_file",
    "search_files": "search_files",
    "read_text_file": "read_text_file",
    "delete_file": "delete_file",
    "mouse_move": "mouse_control",
    "mouse_click": "mouse_control",
    "mouse_scroll": "mouse_control",
    "keyboard_type": "keyboard_control",
    "keyboard_hotkey": "keyboard_control",
    "capture_screenshot": "capture_screenshot",
    "get_system_status": "system_info",
    "set_system_volume": "set_volume",
    "open_windows_settings": "open_settings",
    "lock_computer": "lock_computer",
}

# Actions that ALWAYS require explicit user confirmation unless explicitly denied
HARD_CONFIRM_ACTIONS = {"delete_file", "close_app", "lock_computer"}

# Confirm callback signature: (action, description, params, risk_level) -> bool
ConfirmCallback = Callable[[str, str, Dict[str, Any], str], bool]


def is_protected_system_path(path: Path) -> bool:
    """Return True if path points inside a protected OS system directory."""
    raw = str(path).replace("\\", "/").lower()
    try:
        resolved = str(path.expanduser().resolve()).lower()
    except Exception:
        resolved = str(path).lower()

    # Check both host-native protected prefixes and explicit OS-style strings for safety/tests
    all_prefixes = list(_PROTECTED_PREFIXES)
    candidates = [resolved]
    if sys.platform == "win32":
        norm_prefixes = [p.rstrip("\\") for p in all_prefixes if p]
        for prefix in norm_prefixes:
            if resolved == prefix or resolved.startswith(prefix + "\\"):
                return True
        return False

    for prefix in all_prefixes:
        p = prefix.rstrip("/")
        if resolved == p or resolved.startswith(p + "/") or raw == p or raw.startswith(p + "/"):
            return True
    return False


def expand_safe_path(raw_path: str) -> Path:
    """Expand environment variables & user tilde into a normalized Path."""
    expanded = os.path.expandvars(os.path.expanduser(raw_path.strip().strip('"')))
    # Friendly shortcuts for common folders
    shortcuts = {
        "desktop": Path.home() / "Desktop",
        "documents": Path.home() / "Documents",
        "downloads": Path.home() / "Downloads",
        "pictures": Path.home() / "Pictures",
        "music": Path.home() / "Music",
        "videos": Path.home() / "Videos",
        "home": Path.home(),
    }
    low = expanded.lower()
    if low in shortcuts:
        return shortcuts[low].resolve()
    return Path(expanded).resolve()


class PermissionManager:
    """Enforces action policies, emergency stop state, and audit logging."""

    def __init__(
        self,
        config: ConfigManager,
        history: Optional[ActionHistoryLogger] = None,
    ) -> None:
        self.config = config
        self.history = history or ActionHistoryLogger()
        self._estop_event = threading.Event()
        self._confirm_cb: Optional[ConfirmCallback] = None

    def set_confirm_callback(self, cb: Optional[ConfirmCallback]) -> None:
        self._confirm_cb = cb

    @property
    def emergency_stopped(self) -> bool:
        return self._estop_event.is_set()

    def trigger_emergency_stop(self) -> None:
        self._estop_event.set()

    def clear_emergency_stop(self) -> None:
        self._estop_event.clear()

    def get_policy(self, action: str) -> str:
        """Return 'safe', 'confirm', or 'deny' for a given action."""
        perm_key = ACTION_PERMISSION_KEY.get(action)
        if not perm_key:
            return "deny"
        policy = str(self.config.get("permissions", perm_key, "confirm")).lower().strip()
        if policy not in ("safe", "confirm", "deny"):
            policy = "confirm"
        # Destructive/sensitive operations cannot silently bypass confirmation
        if action in HARD_CONFIRM_ACTIONS and policy == "safe":
            policy = "confirm"
        return policy

    def authorize(
        self,
        action: str,
        description: str,
        params: Dict[str, Any],
    ) -> Tuple[bool, str, bool]:
        """Check emergency stop, allowlist, and user confirmation.

        Returns (allowed, reason, was_confirmed).
        """
        if self.emergency_stopped:
            return False, "Emergency Stop is active. Resume automation before executing actions.", False

        if action not in ACTION_PERMISSION_KEY:
            return False, f"Action '{action}' is not in the security allowlist.", False

        policy = self.get_policy(action)
        if policy == "deny":
            return False, f"Action '{action}' is disabled in your Permissions settings.", False

        if policy == "safe":
            return True, "Allowed by policy.", False

        # Policy is 'confirm' -> require explicit callback approval
        if self._confirm_cb is None:
            return False, f"Action '{action}' requires explicit user confirmation, which is unavailable.", False

        approved = bool(self._confirm_cb(action, description, params, policy))
        if approved:
            return True, "Approved by user.", True
        return False, "Denied by user.", False
