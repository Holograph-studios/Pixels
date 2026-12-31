"""Headless Qt smoke tests verifying all Pixels windows construct and interact cleanly."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from pixels.ai.providers import AIProviderClient
from pixels.companion.desktop_widget import DesktopCompanion
from pixels.core.config import ConfigManager
from pixels.core.events import ActionHistoryLogger, EventBus
from pixels.core.secrets_store import SecretsStore
from pixels.graphics.character_library import CharacterLibrary
from pixels.ui.character_creator import CharacterCreatorWindow
from pixels.ui.chat_window import ChatWindow
from pixels.ui.confirm_dialog import ConfirmActionDialog
from pixels.ui.settings_window import SettingsWindow
from pixels.ui.theme import build_stylesheet


@pytest.fixture(scope="module")
def qt_app():
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(build_stylesheet())
    return app


def test_all_ui_windows_smoke(qt_app, tmp_path: Path) -> None:
    cfg = ConfigManager(tmp_path / "cfg.json")
    secrets = SecretsStore(tmp_path / "secrets.dpapi")
    bus = EventBus()
    hist = ActionHistoryLogger(tmp_path / "hist.jsonl")
    lib = CharacterLibrary(user_dir=tmp_path / "user_chars")
    ai = AIProviderClient(cfg, secrets)

    companion = DesktopCompanion(cfg, lib, bus)
    companion.show()
    companion.set_state("thinking")
    assert companion.current_state == "thinking"
    companion.say("Testing speech bubble!", 2000)

    # Live character switch without restart
    cfg.set("companion", "character_id", "pixel_cat")
    bus.character_changed.emit("pixel_cat")
    assert companion._animator.current_pixmap() is not None

    chat = ChatWindow(cfg, lib, hist, bus)
    chat.add_message("user", "You", "Hey Pixels!")
    chat.add_message("assistant", "Pixels", "Hey! What can I do for you?")
    chat.add_tool_event({"action": "get_system_status", "ok": True, "summary": "CPU 12%, RAM 48%"})
    chat.refresh_history_table()

    settings = SettingsWindow(cfg, secrets, ai, bus)
    assert settings._name_edit.text() == "Pixels"

    creator = CharacterCreatorWindow(cfg, lib, bus)
    assert creator._char_list.count() >= 5

    confirm = ConfirmActionDialog("delete_file", "Delete test.txt", {"path": "test.txt"}, "confirm")
    assert "Permission Required" in confirm.windowTitle()

    companion.hide_companion()
    chat.close()
    settings.close()
    creator.close()
    confirm.close()
