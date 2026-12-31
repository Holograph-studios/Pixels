"""System tray integration providing quick access to Pixels from the Windows taskbar."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from pixels.core.config import ConfigManager
from pixels.core.constants import ICONS_DIR


class TrayManager(QObject):
    """Manages the Windows system tray icon and context menu."""

    show_companion_requested = Signal()
    open_chat_requested = Signal()
    open_settings_requested = Signal()
    open_creator_requested = Signal()
    toggle_mute_requested = Signal()
    emergency_stop_requested = Signal()
    quit_requested = Signal()

    def __init__(self, config: ConfigManager, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.config = config
        self._muted = bool(config.get("voice", "mic_muted", False))
        self._estop = False

        icon_path = ICONS_DIR / "pixels_icon.ico"
        if not icon_path.exists():
            icon_path = ICONS_DIR / "pixels_icon.png"
        self.icon = QIcon(str(icon_path)) if icon_path.exists() else QIcon()

        self.tray = QSystemTrayIcon(self.icon, parent)
        self._menu = QMenu()
        self.tray.setContextMenu(self._menu)
        self.tray.activated.connect(self._on_activated)
        self.rebuild_menu()

    def available(self) -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def show(self) -> None:
        if self.available():
            self.tray.show()

    def hide(self) -> None:
        self.tray.hide()

    def notify(self, title: str, message: str, duration_ms: int = 3500) -> None:
        if self.available() and self.tray.isVisible():
            self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, duration_ms)

    def update_status(self, muted: Optional[bool] = None, emergency_stop: Optional[bool] = None) -> None:
        if muted is not None:
            self._muted = muted
        if emergency_stop is not None:
            self._estop = emergency_stop
        self.rebuild_menu()

    def rebuild_menu(self) -> None:
        name = str(self.config.get("identity", "name", "Pixels"))
        wake = str(self.config.get("identity", "wake_word", "Hey Pixels"))
        status_note = "STOPPED" if self._estop else ("Muted" if self._muted else "Ready")
        self.tray.setToolTip(f"{name} ({status_note}) — Say \"{wake}\"")

        self._menu.clear()

        act_show = QAction(f"Show {name} Companion", self._menu)
        act_show.triggered.connect(self.show_companion_requested.emit)
        self._menu.addAction(act_show)

        act_chat = QAction("💬  Open Chat Window", self._menu)
        act_chat.triggered.connect(self.open_chat_requested.emit)
        self._menu.addAction(act_chat)

        act_creator = QAction("🎨  Character Creator", self._menu)
        act_creator.triggered.connect(self.open_creator_requested.emit)
        self._menu.addAction(act_creator)

        act_settings = QAction("⚙️  Settings", self._menu)
        act_settings.triggered.connect(self.open_settings_requested.emit)
        self._menu.addAction(act_settings)

        self._menu.addSeparator()

        act_mute = QAction("🎙️  Unmute Microphone" if self._muted else "🔇  Mute Microphone", self._menu)
        act_mute.triggered.connect(self.toggle_mute_requested.emit)
        self._menu.addAction(act_mute)

        act_stop = QAction("🛑  Resume Automation" if self._estop else "🛑  EMERGENCY STOP", self._menu)
        act_stop.triggered.connect(self.emergency_stop_requested.emit)
        self._menu.addAction(act_stop)

        self._menu.addSeparator()

        act_quit = QAction(f"Quit {name}", self._menu)
        act_quit.triggered.connect(self.quit_requested.emit)
        self._menu.addAction(act_quit)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.open_chat_requested.emit()
