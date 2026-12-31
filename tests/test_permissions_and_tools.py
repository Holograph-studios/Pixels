"""Tests for security allowlist, hard confirmations, emergency stop, and tool validation."""

from __future__ import annotations

from pathlib import Path

from pixels.ai.tool_schema import validate_tool_call
from pixels.automation.dispatcher import ActionDispatcher
from pixels.automation.permissions import PermissionManager, is_protected_system_path
from pixels.core.config import ConfigManager
from pixels.core.events import ActionHistoryLogger


def _make_dispatcher(tmp_path: Path):
    cfg = ConfigManager(tmp_path / "cfg.json")
    hist = ActionHistoryLogger(tmp_path / "log.jsonl")
    perms = PermissionManager(cfg, hist)
    disp = ActionDispatcher(cfg, perms, hist)
    return cfg, perms, disp, hist


def test_allowlist_and_hard_confirm(tmp_path: Path) -> None:
    cfg, perms, disp, _ = _make_dispatcher(tmp_path)

    # Attempting to override hard-confirm action to 'safe' must still require confirm
    cfg.set("permissions", "delete_file", "safe")
    assert perms.get_policy("delete_file") == "confirm"
    assert perms.get_policy("lock_computer") == "confirm"
    assert perms.get_policy("close_app") == "confirm"

    # Unknown tool blocked
    res = disp.execute("run_arbitrary_shell", {"cmd": "echo hi"})
    assert res["ok"] is False
    assert "allowlist" in res["error"].lower()

    # Confirmation denied blocks delete
    target = tmp_path / "important.txt"
    target.write_text("keep me", encoding="utf-8")
    perms.set_confirm_callback(lambda *_args: False)
    res_del = disp.execute("delete_file", {"path": str(target)})
    assert res_del["ok"] is False
    assert res_del.get("denied") is True
    assert target.exists()


def test_emergency_stop_blocks_all_actions(tmp_path: Path) -> None:
    _, perms, disp, _ = _make_dispatcher(tmp_path)
    perms.trigger_emergency_stop()
    res = disp.execute("get_system_status", {})
    assert res["ok"] is False
    assert "emergency stop" in res["error"].lower()

    perms.clear_emergency_stop()
    res2 = disp.execute("get_system_status", {})
    assert res2["ok"] is True


def test_protected_system_paths() -> None:
    import sys

    if sys.platform == "win32":
        assert is_protected_system_path(Path(r"C:\Windows\System32\cmd.exe")) is True
    elif sys.platform == "darwin":
        assert is_protected_system_path(Path("/System/Library/CoreServices")) is True
    else:
        assert is_protected_system_path(Path("/etc/passwd")) is True
    assert is_protected_system_path(Path.home() / "Downloads" / "test.txt") is False


def test_tool_schema_validation() -> None:
    ok, _err, cleaned = validate_tool_call("open_app", {"app_name": "Notepad", "evil_extra": "drop table"})
    assert ok is True
    assert cleaned == {"app_name": "Notepad"}

    ok2, err2, _ = validate_tool_call("delete_file", {})
    assert ok2 is False
    assert "missing" in err2.lower()

    ok3, _err3, _ = validate_tool_call("control_window", {"title_query": "Code", "action": "explode"})
    assert ok3 is False

    ok4, _err4, _ = validate_tool_call("exec_powershell", {"script": "whoami"})
    assert ok4 is False
