"""Main Pixels desktop application controller wiring all subsystems safely."""

from __future__ import annotations

import threading
from typing import Any, Dict, Optional

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from pixels import __app_name__, __developer__, __tagline__
from pixels.ai.orchestrator import AssistantOrchestrator
from pixels.ai.providers import AIProviderClient
from pixels.automation.dispatcher import ActionDispatcher
from pixels.automation.permissions import PermissionManager
from pixels.companion.desktop_widget import DesktopCompanion
from pixels.companion.tray_manager import TrayManager
from pixels.core.config import ConfigManager
from pixels.core.events import ActionHistoryLogger, EventBus
from pixels.core.secrets_store import SecretsStore
from pixels.graphics.character_library import CharacterLibrary
from pixels.ui.character_creator import CharacterCreatorWindow
from pixels.ui.chat_window import ChatWindow
from pixels.ui.confirm_dialog import ConfirmActionDialog
from pixels.ui.settings_window import SettingsWindow
from pixels.ui.theme import build_stylesheet
from pixels.voice.voice_manager import VoiceManager


class PixelsApp(QObject):
    """Coordinates desktop companion, chat UI, AI orchestrator, voice, tray, and safety."""

    # Cross-thread bridges (worker -> GUI thread)
    _confirm_signal = Signal(str, str, dict, str, object, object)
    _ai_tool_signal = Signal(dict)
    _ai_done_signal = Signal(str, bool, str)  # reply, ok, error
    _ai_status_signal = Signal(str)

    def __init__(self, qt_app: QApplication, start_minimized: bool = False) -> None:
        super().__init__()
        self.qt_app = qt_app
        self.qt_app.setApplicationName(__app_name__)
        self.qt_app.setOrganizationName(__developer__)
        self.qt_app.setQuitOnLastWindowClosed(False)
        self.qt_app.setStyleSheet(build_stylesheet())

        self.config = ConfigManager()
        self.secrets = SecretsStore()
        self.bus = EventBus()
        self.history = ActionHistoryLogger()
        self.library = CharacterLibrary()

        self.permissions = PermissionManager(self.config, self.history)
        self.permissions.set_confirm_callback(self._thread_safe_confirm)

        self.dispatcher = ActionDispatcher(self.config, self.permissions, self.history, self.bus)
        self.ai_client = AIProviderClient(self.config, self.secrets)
        self.orchestrator = AssistantOrchestrator(self.config, self.ai_client, self.dispatcher)
        self.voice = VoiceManager(self.config, self.bus, self)

        # GUI Windows
        self.companion = DesktopCompanion(self.config, self.library, self.bus)
        self.tray = TrayManager(self.config, self)
        self.chat_win = ChatWindow(self.config, self.library, self.history, self.bus)
        self._settings_win: Optional[SettingsWindow] = None
        self._creator_win: Optional[CharacterCreatorWindow] = None
        self._ai_busy = False

        self._connect_signals()

        # Show companion & tray
        self.companion.show()
        self.tray.show()

        # Start continuous wake-word listening if enabled
        self.voice.start_wake_loop()

        if not start_minimized and bool(self.config.get("startup", "show_welcome_bubble", True)):
            name = str(self.config.get("identity", "name", "Pixels"))
            wake = str(self.config.get("identity", "wake_word", "Hey Pixels"))
            user = str(self.config.get("identity", "user_name", "")).strip()
            hi = f"Hey {user}!" if user else "Hey there!"
            self.companion.say(f'{hi} I\'m {name}. Say "{wake}" or double-click me to chat!', 6000)

    def _connect_signals(self) -> None:
        # Cross-thread bridges
        self._confirm_signal.connect(self._show_confirm_dialog_on_gui)
        self._ai_tool_signal.connect(self._on_ai_tool_event)
        self._ai_done_signal.connect(self._on_ai_done)
        self._ai_status_signal.connect(self._on_ai_status)

        # Companion menu signals
        self.companion.open_chat_requested.connect(self.open_chat)
        self.companion.open_settings_requested.connect(self.open_settings)
        self.companion.open_creator_requested.connect(self.open_creator)
        self.companion.toggle_listen_requested.connect(self.voice.trigger_push_to_talk)
        self.companion.toggle_mute_requested.connect(self._toggle_mute)
        self.companion.interrupt_speech_requested.connect(self.voice.interrupt_speech)
        self.companion.emergency_stop_requested.connect(self.toggle_emergency_stop)
        self.companion.quit_requested.connect(self.shutdown)

        # Tray signals
        self.tray.show_companion_requested.connect(self._show_companion)
        self.tray.open_chat_requested.connect(self.open_chat)
        self.tray.open_settings_requested.connect(self.open_settings)
        self.tray.open_creator_requested.connect(self.open_creator)
        self.tray.toggle_mute_requested.connect(self._toggle_mute)
        self.tray.emergency_stop_requested.connect(self.toggle_emergency_stop)
        self.tray.quit_requested.connect(self.shutdown)

        # Chat window signals
        self.chat_win.send_message_requested.connect(lambda txt: self.submit_user_message(txt, source="chat"))
        self.chat_win.push_to_talk_requested.connect(self.voice.trigger_push_to_talk)
        self.chat_win.toggle_mute_requested.connect(self._toggle_mute)
        self.chat_win.interrupt_speech_requested.connect(self.voice.interrupt_speech)
        self.chat_win.emergency_stop_requested.connect(self.toggle_emergency_stop)
        self.chat_win.open_settings_requested.connect(self.open_settings)
        self.chat_win.open_creator_requested.connect(self.open_creator)
        self.chat_win.clear_chat_requested.connect(self.orchestrator.clear_history)

        # Voice manager signals
        self.voice.command_captured.connect(self._on_voice_command)
        self.voice.status_changed.connect(self.chat_win.set_activity)
        self.voice.error_occurred.connect(self._on_voice_error)

        # Config updates rebuild tray tooltip & menu
        self.bus.config_updated.connect(lambda _s: self.tray.rebuild_menu())

    # ------------------------------------------------------------------
    # Windows & dialogs
    # ------------------------------------------------------------------
    def _show_companion(self) -> None:
        self.companion.show()
        self.companion.raise_()
        self.companion.wake_up()

    def open_chat(self) -> None:
        self.chat_win.refresh_header()
        self.chat_win.show()
        self.chat_win.raise_()
        self.chat_win.activateWindow()

    def open_settings(self) -> None:
        self._settings_win = SettingsWindow(self.config, self.secrets, self.ai_client, self.bus, self.chat_win)
        self._settings_win.test_voice_requested.connect(self.voice.speak)
        self._settings_win.exec()
        self._settings_win = None
        self.tray.update_status(muted=self.voice.muted)
        self.voice.start_wake_loop()

    def open_creator(self) -> None:
        self._creator_win = CharacterCreatorWindow(self.config, self.library, self.bus, self.chat_win)
        self._creator_win.exec()
        self._creator_win = None

    # ------------------------------------------------------------------
    # Thread-safe permission confirmation
    # ------------------------------------------------------------------
    def _thread_safe_confirm(self, action: str, description: str, params: Dict[str, Any], risk: str) -> bool:
        if threading.current_thread() is threading.main_thread():
            dlg = ConfirmActionDialog(
                action,
                description,
                params,
                risk_level=risk,
                assistant_name=str(self.config.get("identity", "name", "Pixels")),
            )
            return dlg.exec() == ConfirmActionDialog.DialogCode.Accepted

        done_evt = threading.Event()
        holder: Dict[str, bool] = {"approved": False}
        self._confirm_signal.emit(action, description, params, risk, done_evt, holder)
        done_evt.wait(timeout=120)
        return bool(holder.get("approved", False))

    def _show_confirm_dialog_on_gui(
        self,
        action: str,
        description: str,
        params: dict,
        risk: str,
        done_evt: threading.Event,
        holder: dict,
    ) -> None:
        try:
            dlg = ConfirmActionDialog(
                action,
                description,
                params,
                risk_level=risk,
                assistant_name=str(self.config.get("identity", "name", "Pixels")),
            )
            holder["approved"] = dlg.exec() == ConfirmActionDialog.DialogCode.Accepted
        finally:
            done_evt.set()

    # ------------------------------------------------------------------
    # AI & voice message handling
    # ------------------------------------------------------------------
    def _on_voice_command(self, source: str, text: str) -> None:
        self.companion.wake_up()
        self.submit_user_message(text, source=source)

    def _on_voice_error(self, err: str) -> None:
        self.chat_win.set_activity(err)
        self.companion.say(err, 4500)

    def submit_user_message(self, text: str, source: str = "chat") -> None:
        clean = text.strip()
        if not clean or self._ai_busy:
            return
        self.companion.wake_up()
        self.voice.interrupt_speech()
        user_label = str(self.config.get("identity", "user_name", "")).strip() or "You"
        if source in ("wake", "ptt"):
            user_label = f"{user_label} (voice)"
        self.chat_win.add_message("user", user_label, clean)
        self.chat_win.set_busy(True, "Thinking…")
        self.bus.state_changed.emit("thinking")
        self._ai_busy = True

        def _worker() -> None:
            res = self.orchestrator.handle_message(
                clean,
                on_status=lambda st: self._ai_status_signal.emit(st),
                on_tool_event=lambda ev: self._ai_tool_signal.emit(ev),
            )
            self._ai_done_signal.emit(res.reply, res.ok, res.error)

        threading.Thread(target=_worker, daemon=True, name="PixelsAIWorker").start()

    def _on_ai_status(self, state: str) -> None:
        self.bus.state_changed.emit(state)

    def _on_ai_tool_event(self, event: dict) -> None:
        self.chat_win.add_tool_event(event)

    def _on_ai_done(self, reply: str, ok: bool, error: str) -> None:
        self._ai_busy = False
        name = str(self.config.get("identity", "name", "Pixels"))
        self.chat_win.set_busy(False, "Ready" if ok else "Error")
        if ok:
            self.chat_win.add_message("assistant", name, reply)
            self.companion.say(reply)
            if bool(self.config.get("voice", "enabled", True)):
                self.voice.speak(reply)
            else:
                self.bus.state_changed.emit("idle")
        else:
            self.chat_win.add_message("error", f"{name} (Notice)", reply)
            self.companion.say(reply[:200], 6000)
            self.bus.state_changed.emit("idle")

    # ------------------------------------------------------------------
    # Safety & lifecycle
    # ------------------------------------------------------------------
    def _toggle_mute(self) -> None:
        muted = self.voice.toggle_mute()
        self.tray.update_status(muted=muted)
        self.companion.say("Microphone muted." if muted else "Microphone active!", 2200)

    def toggle_emergency_stop(self) -> None:
        if self.permissions.emergency_stopped:
            self.permissions.clear_emergency_stop()
            self.bus.emergency_stop_changed.emit(False)
            self.tray.update_status(emergency_stop=False)
            self.companion.say("Automation resumed. I'm ready!", 2800)
        else:
            self.permissions.trigger_emergency_stop()
            self.voice.interrupt_speech()
            self.bus.emergency_stop_changed.emit(True)
            self.tray.update_status(emergency_stop=True)

    def shutdown(self) -> None:
        self.voice.stop_wake_loop()
        self.companion.hide_companion()
        self.tray.hide()
        self.qt_app.quit()
