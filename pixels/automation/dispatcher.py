"""Allowlisted action dispatcher routing validated tool calls to real automation handlers."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from pixels.automation import app_control, desktop_control, file_control, system_control
from pixels.automation.permissions import PermissionManager
from pixels.core.config import ConfigManager
from pixels.core.events import ActionHistoryLogger, EventBus


class ActionDispatcher:
    """Single safe gateway between the AI/UI and real Windows computer actions."""

    def __init__(
        self,
        config: ConfigManager,
        permissions: PermissionManager,
        history: ActionHistoryLogger,
        bus: Optional[EventBus] = None,
    ) -> None:
        self.config = config
        self.permissions = permissions
        self.history = history
        self.bus = bus

        self._handlers: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {
            "search_apps": lambda p: app_control.search_installed_apps(
                str(p.get("query", "")), int(p.get("max_results", 25))
            ),
            "open_app": lambda p: app_control.open_app(str(p.get("app_name", ""))),
            "close_app": lambda p: app_control.close_app(str(p.get("process_name", ""))),
            "list_windows": lambda _p: app_control.list_windows(),
            "control_window": lambda p: app_control.control_window(
                str(p.get("title_query", "")), str(p.get("action", "focus"))
            ),
            "open_file_or_folder": lambda p: file_control.open_file_or_folder(str(p.get("path", ""))),
            "create_folder": lambda p: file_control.create_folder(str(p.get("path", ""))),
            "rename_file": lambda p: file_control.rename_file(
                str(p.get("path", "")), str(p.get("new_name", ""))
            ),
            "move_file": lambda p: file_control.move_file(
                str(p.get("source", "")), str(p.get("destination", ""))
            ),
            "copy_file": lambda p: file_control.copy_file(
                str(p.get("source", "")), str(p.get("destination", ""))
            ),
            "search_files": lambda p: file_control.search_files(
                str(p.get("directory", "home")), str(p.get("pattern", "*")), int(p.get("max_results", 30))
            ),
            "read_text_file": lambda p: file_control.read_text_file(
                str(p.get("path", "")), int(p.get("max_chars", 4000))
            ),
            "delete_file": lambda p: file_control.delete_file(
                str(p.get("path", "")),
                use_recycle_bin=bool(self.config.get("permissions", "send_to_recycle_bin", True)),
            ),
            "mouse_move": lambda p: desktop_control.mouse_move(
                int(p.get("x", 0)), int(p.get("y", 0)), float(p.get("duration", 0.25))
            ),
            "mouse_click": lambda p: desktop_control.mouse_click(
                p.get("x"), p.get("y"), str(p.get("button", "left")), int(p.get("clicks", 1))
            ),
            "mouse_scroll": lambda p: desktop_control.mouse_scroll(
                int(p.get("clicks", -3)), p.get("x"), p.get("y")
            ),
            "keyboard_type": lambda p: desktop_control.keyboard_type(
                str(p.get("text", "")), float(p.get("interval", 0.015))
            ),
            "keyboard_hotkey": lambda p: desktop_control.keyboard_hotkey(
                list(p.get("keys", []))
            ),
            "capture_screenshot": lambda p: desktop_control.capture_screenshot(
                str(p.get("filename", ""))
            ),
            "get_system_status": lambda _p: system_control.get_system_status(),
            "set_system_volume": lambda p: system_control.set_system_volume(
                p.get("level"), p.get("mute")
            ),
            "open_windows_settings": lambda p: system_control.open_windows_settings(
                str(p.get("page", "main"))
            ),
            "lock_computer": lambda _p: system_control.lock_computer(),
        }

    def describe_action(self, action: str, params: Dict[str, Any]) -> str:
        """Human-readable summary shown in confirmation dialogs & audit logs."""
        descriptions = {
            "search_apps": f"Search installed apps for '{params.get('query', '')}'",
            "open_app": f"Open application '{params.get('app_name', '')}'",
            "close_app": f"Close running application '{params.get('process_name', '')}'",
            "list_windows": "List open desktop windows",
            "control_window": f"{str(params.get('action', 'focus')).title()} window matching '{params.get('title_query', '')}'",
            "open_file_or_folder": f"Open '{params.get('path', '')}'",
            "create_folder": f"Create folder '{params.get('path', '')}'",
            "rename_file": f"Rename '{params.get('path', '')}' to '{params.get('new_name', '')}'",
            "move_file": f"Move '{params.get('source', '')}' to '{params.get('destination', '')}'",
            "copy_file": f"Copy '{params.get('source', '')}' to '{params.get('destination', '')}'",
            "search_files": f"Search '{params.get('directory', '')}' for '{params.get('pattern', '*')}'",
            "read_text_file": f"Read text file '{params.get('path', '')}'",
            "delete_file": (
                f"Delete '{params.get('path', '')}' "
                f"({'Recycle Bin' if self.config.get('permissions', 'send_to_recycle_bin', True) else 'PERMANENT'})"
            ),
            "mouse_move": f"Move mouse cursor to ({params.get('x')}, {params.get('y')})",
            "mouse_click": f"Click {params.get('button', 'left')} button ({params.get('clicks', 1)}x) at ({params.get('x', 'current')}, {params.get('y', 'current')})",
            "mouse_scroll": f"Scroll mouse by {params.get('clicks', -3)} step(s)",
            "keyboard_type": f"Type text: {str(params.get('text', ''))[:80]!r}",
            "keyboard_hotkey": f"Press keyboard shortcut: {' + '.join(str(k).upper() for k in params.get('keys', []))}",
            "capture_screenshot": "Capture a screenshot of your primary monitor",
            "get_system_status": "Read CPU, RAM, disk, and battery status",
            "set_system_volume": f"Set volume level={params.get('level')} mute={params.get('mute')}",
            "open_windows_settings": f"Open Windows Settings ({params.get('page', 'main')})",
            "lock_computer": "Lock your Windows computer immediately",
        }
        return descriptions.get(action, f"Execute {action} with {params}")

    def execute(self, action: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Validate, authorize, execute, and log an allowlisted computer action."""
        clean_params = dict(params or {})
        description = self.describe_action(action, clean_params)
        risk = self.permissions.get_policy(action)

        if action not in self._handlers:
            msg = f"Blocked: '{action}' is not a supported allowlisted action."
            entry = self.history.log(action, clean_params, "blocked", msg, risk_level="deny", confirmed=False)
            if self.bus:
                self.bus.action_logged.emit(entry)
            return {"ok": False, "error": msg}

        allowed, reason, confirmed = self.permissions.authorize(action, description, clean_params)
        if not allowed:
            entry = self.history.log(action, clean_params, "denied", reason, risk_level=risk, confirmed=False)
            if self.bus:
                self.bus.action_logged.emit(entry)
            return {"ok": False, "denied": True, "error": reason}

        try:
            result = self._handlers[action](clean_params)
            status = "ok" if result.get("ok") else "error"
            summary = str(result.get("message") or result.get("error") or description)
        except Exception as exc:
            result = {"ok": False, "error": str(exc)}
            status = "error"
            summary = f"Exception: {exc}"

        entry = self.history.log(action, clean_params, status, summary, risk_level=risk, confirmed=confirmed)
        if self.bus:
            self.bus.action_logged.emit(entry)
        return result
