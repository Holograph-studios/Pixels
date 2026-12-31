"""Tests covering cross-platform macOS and Linux helpers."""

from __future__ import annotations

from pathlib import Path

from pixels.automation.app_control import _parse_desktop_file
from pixels.core.config import _launch_command, _linux_autostart_path, _macos_plist_path
from pixels.core.secrets_store import SecretsStore


def test_parse_linux_desktop_entry(tmp_path: Path) -> None:
    entry = tmp_path / "code.desktop"
    entry.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Visual Studio Code\n"
        "Exec=/usr/bin/code %F\n"
        "Terminal=false\n",
        encoding="utf-8",
    )
    parsed = _parse_desktop_file(entry)
    assert parsed is not None
    assert parsed["name"] == "Visual Studio Code"
    assert parsed["exec"] == "/usr/bin/code %F"

    hidden = tmp_path / "hidden.desktop"
    hidden.write_text(
        "[Desktop Entry]\n"
        "Name=Internal Helper\n"
        "Exec=/usr/bin/helper\n"
        "NoDisplay=true\n",
        encoding="utf-8",
    )
    assert _parse_desktop_file(hidden) is None


def test_cross_platform_paths_and_launch_command() -> None:
    cmd = _launch_command(Path("main.py"))
    assert len(cmd) == 3
    assert cmd[-1] == "--minimized"
    assert _macos_plist_path().name.endswith(".plist")
    assert _linux_autostart_path().name == "pixels.desktop"


def test_secrets_store_backend_label(tmp_path: Path) -> None:
    store = SecretsStore(tmp_path / "secrets.dpapi")
    assert isinstance(store.backend_name, str)
    assert len(store.backend_name) > 0
