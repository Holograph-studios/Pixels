"""Integration tests exercising real safe file, app-discovery, and system automation."""

from __future__ import annotations

from pathlib import Path

from pixels.automation import app_control, file_control, system_control
from pixels.automation.dispatcher import ActionDispatcher
from pixels.automation.permissions import PermissionManager
from pixels.core.config import ConfigManager
from pixels.core.events import ActionHistoryLogger


def test_real_system_status() -> None:
    info = system_control.get_system_status()
    assert info["ok"] is True
    assert 0.0 <= info["cpu_percent"] <= 100.0
    assert info["ram"]["total_gb"] > 0
    assert len(info["disks"]) >= 1


def test_real_file_operations_lifecycle(tmp_path: Path) -> None:
    folder = tmp_path / "pixels_demo"
    r1 = file_control.create_folder(str(folder))
    assert r1["ok"] is True and folder.is_dir()

    f1 = folder / "hello.txt"
    f1.write_text("Hello Holograph Studios!", encoding="utf-8")

    r_read = file_control.read_text_file(str(f1))
    assert r_read["ok"] is True
    assert r_read["untrusted_content"] is True
    assert "Holograph" in r_read["content"]

    r_copy = file_control.copy_file(str(f1), str(folder / "hello_copy.txt"))
    assert r_copy["ok"] is True and (folder / "hello_copy.txt").exists()

    r_ren = file_control.rename_file(str(folder / "hello_copy.txt"), "renamed.txt")
    assert r_ren["ok"] is True and (folder / "renamed.txt").exists()

    r_search = file_control.search_files(str(folder), "*.txt")
    assert r_search["ok"] is True and r_search["count"] == 2

    sub = folder / "sub"
    file_control.create_folder(str(sub))
    r_move = file_control.move_file(str(folder / "renamed.txt"), str(sub / "renamed.txt"))
    assert r_move["ok"] is True and (sub / "renamed.txt").exists()

    # Delete permanently inside temp dir test
    r_del = file_control.delete_file(str(sub / "renamed.txt"), use_recycle_bin=False)
    assert r_del["ok"] is True and not (sub / "renamed.txt").exists()


def test_app_launch_blocks_injection_and_system_tools() -> None:
    assert app_control.open_app("notepad.exe & calc.exe")["ok"] is False
    assert app_control.open_app("regedit.exe")["ok"] is False
    assert app_control.open_app("diskpart.exe")["ok"] is False

    search = app_control.search_installed_apps("", max_results=10)
    assert search["ok"] is True


def test_dispatcher_confirmed_delete_logs(tmp_path: Path) -> None:
    cfg = ConfigManager(tmp_path / "cfg.json")
    cfg.set("permissions", "send_to_recycle_bin", False)
    hist = ActionHistoryLogger(tmp_path / "hist.jsonl")
    perms = PermissionManager(cfg, hist)
    perms.set_confirm_callback(lambda *_a: True)
    disp = ActionDispatcher(cfg, perms, hist)

    victim = tmp_path / "temp_item.txt"
    victim.write_text("bye", encoding="utf-8")
    res = disp.execute("delete_file", {"path": str(victim)})
    assert res["ok"] is True
    assert not victim.exists()
    entries = hist.recent(5)
    assert entries[0]["confirmed"] is True
    assert entries[0]["action"] == "delete_file"
