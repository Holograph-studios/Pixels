"""Modern dark-theme Pixels Chat Window with live tool status badges and action history."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pixels.core.config import ConfigManager
from pixels.core.constants import ICONS_DIR, THEME_COLORS as C
from pixels.core.events import ActionHistoryLogger, EventBus
from pixels.graphics.character_library import CharacterLibrary
from pixels.graphics.sprite_engine import pil_to_qpixmap


class _MessageBubble(QFrame):
    """Chat message card styled by role (user / assistant / tool / error)."""

    def __init__(self, role: str, sender: str, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)

        bubble = QFrame()
        b_layout = QVBoxLayout(bubble)
        b_layout.setContentsMargins(12, 8, 12, 8)
        b_layout.setSpacing(3)

        if role == "user":
            bubble.setStyleSheet(
                f"background-color: #2E1F5E; border: 1px solid {C['accent_purple']}; border-radius: 12px;"
            )
            sender_color = C["accent_purple_soft"]
            row.addStretch()
            row.addWidget(bubble, 0)
            bubble.setMaximumWidth(520)
        elif role == "tool":
            bubble.setStyleSheet(
                "background-color: #13203A; border: 1px solid #2A4365; border-radius: 8px;"
            )
            sender_color = C["accent_blue"]
            row.addWidget(bubble, 1)
        elif role == "error":
            bubble.setStyleSheet(
                f"background-color: {C['danger_bg']}; border: 1px solid {C['danger']}; border-radius: 10px;"
            )
            sender_color = C["danger"]
            row.addWidget(bubble, 1)
        else:
            bubble.setStyleSheet(
                f"background-color: {C['bg_card']}; border: 1px solid {C['border']}; border-radius: 12px;"
            )
            sender_color = C["accent_blue"]
            row.addWidget(bubble, 0)
            row.addStretch()
            bubble.setMaximumWidth(560)

        meta = QLabel(f"{sender}  •  {datetime.now().strftime('%H:%M')}")
        meta.setStyleSheet(f"color: {sender_color}; font-size: 11px; font-weight: 700; background: transparent; border: none;")
        b_layout.addWidget(meta)

        body = QLabel(text)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setStyleSheet(f"color: {C['text_primary']}; font-size: 13px; background: transparent; border: none;")
        b_layout.addWidget(body)


class ChatWindow(QMainWindow):
    """Main interactive chat, voice control, and action history console for Pixels."""

    send_message_requested = Signal(str)
    push_to_talk_requested = Signal()
    toggle_mute_requested = Signal()
    interrupt_speech_requested = Signal()
    emergency_stop_requested = Signal()
    open_settings_requested = Signal()
    open_creator_requested = Signal()
    clear_chat_requested = Signal()

    def __init__(
        self,
        config: ConfigManager,
        library: CharacterLibrary,
        history: ActionHistoryLogger,
        bus: EventBus,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.library = library
        self.history = history
        self.bus = bus
        self._busy = False
        self._estop = False
        self._muted = bool(config.get("voice", "mic_muted", False))

        icon_path = ICONS_DIR / "pixels_icon.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.resize(780, 620)
        self.setMinimumSize(580, 460)
        self._build_ui()
        self.refresh_header()
        self.refresh_history_table()

        self.bus.config_updated.connect(lambda _s: self.refresh_header())
        self.bus.character_changed.connect(lambda _c: self.refresh_header())
        self.bus.action_logged.connect(lambda _e: self.refresh_history_table())
        self.bus.emergency_stop_changed.connect(self._on_estop_changed)
        self.bus.mic_state_changed.connect(self._on_mic_changed)

        # Ctrl+Shift+Escape shortcut inside window
        sc = QShortcut(QKeySequence("Ctrl+Shift+Escape"), self)
        sc.activated.connect(self.emergency_stop_requested.emit)

    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(10)

        # Header card
        header = QFrame()
        header.setObjectName("card")
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(14, 10, 14, 10)
        h_lay.setSpacing(12)

        self._avatar_lbl = QLabel()
        self._avatar_lbl.setFixedSize(48, 48)
        self._avatar_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h_lay.addWidget(self._avatar_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        self._name_lbl = QLabel("Pixels")
        self._name_lbl.setObjectName("title")
        self._status_lbl = QLabel("")
        self._status_lbl.setObjectName("subtitle")
        title_col.addWidget(self._name_lbl)
        title_col.addWidget(self._status_lbl)
        h_lay.addLayout(title_col, 1)

        btn_creator = QPushButton("🎨 Creator")
        btn_creator.clicked.connect(self.open_creator_requested.emit)
        h_lay.addWidget(btn_creator)

        btn_settings = QPushButton("⚙ Settings")
        btn_settings.clicked.connect(self.open_settings_requested.emit)
        h_lay.addWidget(btn_settings)

        self._estop_btn = QPushButton("🛑 STOP")
        self._estop_btn.setObjectName("danger")
        self._estop_btn.setToolTip("Emergency Stop — immediately halts automation & speech (Ctrl+Shift+Esc)")
        self._estop_btn.clicked.connect(self.emergency_stop_requested.emit)
        h_lay.addWidget(self._estop_btn)

        outer.addWidget(header)

        # Tabs: Conversation | Action History
        self._tabs = QTabWidget()
        outer.addWidget(self._tabs, 1)

        # --- Tab 1: Conversation ---
        chat_page = QWidget()
        c_lay = QVBoxLayout(chat_page)
        c_lay.setContentsMargins(10, 10, 10, 10)
        c_lay.setSpacing(8)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._msg_container = QWidget()
        self._msg_layout = QVBoxLayout(self._msg_container)
        self._msg_layout.setContentsMargins(6, 6, 6, 6)
        self._msg_layout.setSpacing(8)
        self._msg_layout.addStretch()
        self._scroll.setWidget(self._msg_container)
        c_lay.addWidget(self._scroll, 1)

        # Live thinking/mic indicator bar
        self._activity_lbl = QLabel("Ready")
        self._activity_lbl.setObjectName("muted")
        c_lay.addWidget(self._activity_lbl)

        # Input toolbar
        input_row = QHBoxLayout()
        input_row.setSpacing(8)

        self._mic_btn = QPushButton("🎙 Speak")
        self._mic_btn.setObjectName("accentBlue")
        self._mic_btn.setToolTip("Push to talk — speak a command")
        self._mic_btn.clicked.connect(self.push_to_talk_requested.emit)
        input_row.addWidget(self._mic_btn)

        self._mute_btn = QPushButton("Mute")
        self._mute_btn.setCheckable(True)
        self._mute_btn.setChecked(self._muted)
        self._mute_btn.clicked.connect(self.toggle_mute_requested.emit)
        input_row.addWidget(self._mute_btn)

        self._stop_tts_btn = QPushButton("⏹")
        self._stop_tts_btn.setToolTip("Interrupt speech")
        self._stop_tts_btn.setFixedWidth(38)
        self._stop_tts_btn.clicked.connect(self.interrupt_speech_requested.emit)
        input_row.addWidget(self._stop_tts_btn)

        self._input = QLineEdit()
        self._input.setPlaceholderText("Ask Pixels anything or give a desktop command…")
        self._input.returnPressed.connect(self._on_send)
        input_row.addWidget(self._input, 1)

        self._send_btn = QPushButton("Send")
        self._send_btn.setObjectName("primary")
        self._send_btn.clicked.connect(self._on_send)
        input_row.addWidget(self._send_btn)

        self._clear_btn = QPushButton("Clear")
        self._clear_btn.setObjectName("ghost")
        self._clear_btn.clicked.connect(self._on_clear_chat)
        input_row.addWidget(self._clear_btn)

        c_lay.addLayout(input_row)
        self._tabs.addTab(chat_page, "Conversation")

        # --- Tab 2: Action History ---
        hist_page = QWidget()
        hi_lay = QVBoxLayout(hist_page)
        hi_lay.setContentsMargins(10, 10, 10, 10)
        hi_lay.setSpacing(8)

        hist_top = QHBoxLayout()
        hist_note = QLabel("Complete audit log of computer automation requests & outcomes.")
        hist_note.setObjectName("muted")
        hist_top.addWidget(hist_note, 1)
        btn_refresh = QPushButton("Refresh")
        btn_refresh.clicked.connect(self.refresh_history_table)
        btn_clear_log = QPushButton("Clear Log")
        btn_clear_log.setObjectName("danger")
        btn_clear_log.clicked.connect(self._on_clear_log)
        hist_top.addWidget(btn_refresh)
        hist_top.addWidget(btn_clear_log)
        hi_lay.addLayout(hist_top)

        self._hist_table = QTableWidget(0, 5)
        self._hist_table.setHorizontalHeaderLabels(["Time", "Action", "Risk", "Status", "Details"])
        self._hist_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._hist_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._hist_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._hist_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._hist_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self._hist_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._hist_table.setAlternatingRowColors(True)
        hi_lay.addWidget(self._hist_table, 1)

        self._tabs.addTab(hist_page, "Action History")

    def refresh_header(self) -> None:
        name = str(self.config.get("identity", "name", "Pixels"))
        wake = str(self.config.get("identity", "wake_word", "Hey Pixels"))
        provider = str(self.config.get("ai", "provider", "ollama"))
        model_key = {"ollama": "ollama_model", "openai_compatible": "openai_model", "gemini": "gemini_model"}.get(provider, "ollama_model")
        model = str(self.config.get("ai", model_key, ""))

        self.setWindowTitle(f"{name} — Holograph Studios")
        self._name_lbl.setText(name)
        self._status_lbl.setText(f'Wake: "{wake}"  •  AI: {provider} ({model})')
        self._input.setPlaceholderText(f'Message {name} or try "Open Visual Studio Code"…')

        try:
            cid = str(self.config.get("companion", "character_id", "tiny_robot"))
            tint = str(self.config.get("companion", "color_tint", "") or "")
            sheet = self.library.load_sheet(cid, color_tint=tint)
            frame = sheet.get_frames("idle")[0]
            self._avatar_lbl.setPixmap(pil_to_qpixmap(frame.resize((44, 44))))
        except Exception:
            pass

    def add_message(self, role: str, sender: str, text: str) -> None:
        widget = _MessageBubble(role, sender, text)
        idx = max(0, self._msg_layout.count() - 1)
        self._msg_layout.insertWidget(idx, widget)
        # Auto scroll to bottom
        self._scroll.verticalScrollBar().setValue(self._scroll.verticalScrollBar().maximum())

    def add_tool_event(self, event: Dict[str, Any]) -> None:
        icon = "✓" if event.get("ok") else ("🛡" if event.get("denied") else "⚠")
        label = f"{icon} {event.get('action', 'tool')}"
        self.add_message("tool", label, str(event.get("summary", "")))

    def set_busy(self, busy: bool, note: str = "") -> None:
        self._busy = busy
        self._send_btn.setEnabled(not busy)
        self._activity_lbl.setText(note or ("Thinking…" if busy else "Ready"))

    def set_activity(self, text: str) -> None:
        self._activity_lbl.setText(text)

    def _on_send(self) -> None:
        text = self._input.text().strip()
        if not text or self._busy:
            return
        self._input.clear()
        self.send_message_requested.emit(text)

    def _on_clear_chat(self) -> None:
        while self._msg_layout.count() > 1:
            item = self._msg_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.clear_chat_requested.emit()
        self._activity_lbl.setText("Conversation cleared.")

    def _on_estop_changed(self, active: bool) -> None:
        self._estop = active
        if active:
            self._estop_btn.setText("▶ RESUME")
            self._estop_btn.setObjectName("accentBlue")
            self._activity_lbl.setText("🛑 Emergency Stop ACTIVE — automation halted.")
        else:
            self._estop_btn.setText("🛑 STOP")
            self._estop_btn.setObjectName("danger")
            self._activity_lbl.setText("Automation resumed.")
        self._estop_btn.style().unpolish(self._estop_btn)
        self._estop_btn.style().polish(self._estop_btn)

    def _on_mic_changed(self, listening: bool, muted: bool) -> None:
        self._muted = muted
        self._mute_btn.setChecked(muted)
        self._mute_btn.setText("Unmute" if muted else "Mute")
        if muted:
            self._mic_btn.setText("🎙 Muted")
        elif listening:
            self._mic_btn.setText("🔴 Listening…")
        else:
            self._mic_btn.setText("🎙 Speak")

    def refresh_history_table(self) -> None:
        entries = self.history.recent(100)
        self._hist_table.setRowCount(len(entries))
        for row, entry in enumerate(entries):
            ts = str(entry.get("timestamp", ""))[-14:-6] if len(str(entry.get("timestamp", ""))) >= 14 else str(entry.get("timestamp", ""))
            self._hist_table.setItem(row, 0, QTableWidgetItem(ts))
            self._hist_table.setItem(row, 1, QTableWidgetItem(str(entry.get("action", ""))))
            self._hist_table.setItem(row, 2, QTableWidgetItem(str(entry.get("risk_level", ""))))
            self._hist_table.setItem(row, 3, QTableWidgetItem(str(entry.get("status", ""))))
            self._hist_table.setItem(row, 4, QTableWidgetItem(str(entry.get("summary", ""))))

    def _on_clear_log(self) -> None:
        ans = QMessageBox.question(
            self,
            "Clear Action History",
            "Clear the recorded automation history log?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.history.clear()
            self.refresh_history_table()

    def closeEvent(self, event) -> None:  # noqa: N802
        if bool(self.config.get("startup", "minimize_to_tray", True)):
            event.ignore()
            self.hide()
        else:
            super().closeEvent(event)
