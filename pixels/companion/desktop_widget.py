"""Transparent, borderless, draggable, animated pixel-art desktop companion window."""

from __future__ import annotations

import random
import time
from typing import Callable, Optional

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QGuiApplication, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QWidget

from pixels.companion.speech_bubble import SpeechBubble
from pixels.core.config import ConfigManager
from pixels.core.constants import ANIMATION_STATES, STATE_LABELS
from pixels.core.events import EventBus
from pixels.graphics.character_library import CharacterLibrary
from pixels.graphics.sprite_engine import SpriteAnimator


class DesktopCompanion(QWidget):
    """Floating pixel-art AI companion living directly on the Windows desktop."""

    open_chat_requested = Signal()
    open_settings_requested = Signal()
    open_creator_requested = Signal()
    toggle_listen_requested = Signal()
    toggle_mute_requested = Signal()
    interrupt_speech_requested = Signal()
    emergency_stop_requested = Signal()
    quit_requested = Signal()

    def __init__(
        self,
        config: ConfigManager,
        library: CharacterLibrary,
        bus: EventBus,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.config = config
        self.library = library
        self.bus = bus

        self._current_pixmap: Optional[QPixmap] = None
        self._dragging = False
        self._drag_offset = QPoint()
        self._last_interaction = time.monotonic()
        self._is_locked_state = False  # True when talking/listening/thinking
        self._emergency_stopped = False
        self._mic_muted = bool(self.config.get("voice", "mic_muted", False))
        self._mic_listening = False

        # Roaming motion state
        self._roam_dir = 1  # +1 right, -1 left
        self._roam_steps_left = 0
        self._roam_cooldown = 0

        self._animator = SpriteAnimator(self)
        self._animator.frame_changed.connect(self._on_frame)

        self._bubble = SpeechBubble()

        # Roaming & sleep timers
        self._roam_timer = QTimer(self)
        self._roam_timer.setInterval(45)
        self._roam_timer.timeout.connect(self._tick_behavior)

        self._behavior_timer = QTimer(self)
        self._behavior_timer.setInterval(1200)
        self._behavior_timer.timeout.connect(self._tick_idle_logic)

        self._apply_window_flags()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self.reload_appearance()
        self._restore_or_default_position()

        # Connect bus signals
        self.bus.state_changed.connect(self.set_state)
        self.bus.bubble_requested.connect(self.say)
        self.bus.character_changed.connect(lambda _cid: self.reload_appearance())
        self.bus.config_updated.connect(self._on_config_updated)
        self.bus.emergency_stop_changed.connect(self._on_emergency_stop)
        self.bus.mic_state_changed.connect(self._on_mic_state)

        self._roam_timer.start()
        self._behavior_timer.start()

    # ------------------------------------------------------------------
    # Window flags & appearance
    # ------------------------------------------------------------------
    def _apply_window_flags(self) -> None:
        always_on_top = bool(self.config.get("companion", "always_on_top", True))
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        was_visible = self.isVisible()
        self.setWindowFlags(flags)
        if was_visible:
            self.show()

    def reload_appearance(self) -> None:
        """Reload character sprite sheet, size, speed, tint, and opacity live."""
        cid = str(self.config.get("companion", "character_id", "tiny_robot"))
        size = int(self.config.get("companion", "character_size", 128))
        speed = float(self.config.get("companion", "animation_speed", 1.0))
        tint = str(self.config.get("companion", "color_tint", "") or "")
        opacity = float(self.config.get("companion", "opacity", 1.0))

        sheet = self.library.load_sheet(cid, color_tint=tint)
        self._animator.set_size(size)
        self._animator.set_speed(speed)
        self._animator.load_sheet(sheet)

        self.setFixedSize(size + 12, size + 12)
        self.setWindowOpacity(max(0.35, min(1.0, opacity)))
        name = str(self.config.get("identity", "name", "Pixels"))
        self.setToolTip(f"{name} — Double-click to chat • Right-click for menu • Scroll to resize")
        self.update()

    def _restore_or_default_position(self) -> None:
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else self.geometry()
        px = int(self.config.get("companion", "pos_x", -1))
        py = int(self.config.get("companion", "pos_y", -1))
        if px >= 0 and py >= 0:
            # Verify saved position is still visible on a connected screen
            pt = QPoint(px + self.width() // 2, py + self.height() // 2)
            if QGuiApplication.screenAt(pt) is not None:
                self.move(px, py)
                return
        # Default: bottom-right sitting gently on the taskbar edge
        self.move(avail.right() - self.width() - 42, avail.bottom() - self.height() - 6)

    def _on_config_updated(self, section: str) -> None:
        if section in ("companion", "identity", "all"):
            old_top = bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
            new_top = bool(self.config.get("companion", "always_on_top", True))
            if old_top != new_top:
                self._apply_window_flags()
            self.reload_appearance()

    def _on_emergency_stop(self, active: bool) -> None:
        self._emergency_stopped = active
        if active:
            self._roam_steps_left = 0
            self.set_state("idle")
            self.say("Emergency Stop activated. All automation halted.", 6000)

    def _on_mic_state(self, listening: bool, muted: bool) -> None:
        self._mic_listening = listening
        self._mic_muted = muted

    # ------------------------------------------------------------------
    # State & speech bubbles
    # ------------------------------------------------------------------
    def set_state(self, state: str) -> None:
        norm = state.lower().strip()
        if norm not in ANIMATION_STATES:
            norm = "idle"
        self._animator.set_state(norm)
        self._is_locked_state = norm in ("talking", "listening", "thinking")
        if norm != "sleeping":
            self._last_interaction = time.monotonic()
        if norm != "walking":
            self._roam_steps_left = 0

    @property
    def current_state(self) -> str:
        return self._animator.state

    def say(self, text: str, duration_ms: int = 0) -> None:
        if not text.strip():
            return
        if not bool(self.config.get("companion", "show_speech_bubbles", True)):
            return
        if not self.isVisible():
            return
        dur = duration_ms if duration_ms > 0 else int(self.config.get("companion", "bubble_duration_ms", 5200))
        name = str(self.config.get("identity", "name", "Pixels"))
        always_on_top = bool(self.config.get("companion", "always_on_top", True))
        self._bubble.show_message(text, self.geometry(), title=name, duration_ms=dur, always_on_top=always_on_top)

    def wake_up(self) -> None:
        self._last_interaction = time.monotonic()
        if self._animator.state == "sleeping":
            self.set_state("idle")

    # ------------------------------------------------------------------
    # Roaming & sleep behavior
    # ------------------------------------------------------------------
    def _tick_behavior(self) -> None:
        if (
            self._dragging
            or self._is_locked_state
            or self._emergency_stopped
            or self._animator.state != "walking"
            or self._roam_steps_left <= 0
        ):
            return
        if not bool(self.config.get("companion", "roaming_enabled", True)):
            self._roam_steps_left = 0
            self.set_state("idle")
            return

        screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
        if not screen:
            return
        avail = screen.availableGeometry()
        nx = self.x() + self._roam_dir * 2
        if nx < avail.left() + 10:
            nx = avail.left() + 10
            self._roam_dir = 1
        elif nx + self.width() > avail.right() - 10:
            nx = avail.right() - self.width() - 10
            self._roam_dir = -1

        self._animator.set_flipped(self._roam_dir < 0)
        self.move(nx, self.y())
        if self._bubble.isVisible():
            self._bubble.reposition(self.geometry())

        self._roam_steps_left -= 1
        if self._roam_steps_left <= 0:
            self._animator.set_state("idle")

    def _tick_idle_logic(self) -> None:
        if self._dragging or self._is_locked_state or self._emergency_stopped:
            return
        sleep_after = int(self.config.get("companion", "sleep_timeout_seconds", 180))
        elapsed = time.monotonic() - self._last_interaction
        if sleep_after > 0 and elapsed >= sleep_after and self._animator.state != "sleeping":
            self._animator.set_state("sleeping")
            return

        if (
            self._animator.state == "idle"
            and bool(self.config.get("companion", "roaming_enabled", True))
        ):
            self._roam_cooldown -= 1
            if self._roam_cooldown <= 0 and random.random() < 0.25:
                self._roam_dir = random.choice((-1, 1))
                self._roam_steps_left = random.randint(25, 70)
                self._roam_cooldown = random.randint(6, 14)
                self._animator.set_flipped(self._roam_dir < 0)
                self._animator.set_state("walking")

    # ------------------------------------------------------------------
    # Painting & mouse interaction
    # ------------------------------------------------------------------
    def _on_frame(self, pixmap: QPixmap) -> None:
        self._current_pixmap = pixmap
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if self._current_pixmap is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        x = (self.width() - self._current_pixmap.width()) // 2
        y = (self.height() - self._current_pixmap.height()) // 2
        p.drawPixmap(x, y, self._current_pixmap)
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.wake_up()
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self._roam_steps_left = 0
            if self._animator.state == "walking":
                self._animator.set_state("idle")
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            new_pos = event.globalPosition().toPoint() - self._drag_offset
            self.move(new_pos)
            if self._bubble.isVisible():
                self._bubble.reposition(self.geometry())
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.config.set("companion", "pos_x", self.x(), autosave=False)
            self.config.set("companion", "pos_y", self.y(), autosave=True)
            event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.wake_up()
            self.open_chat_requested.emit()
            event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta == 0:
            return
        cur = int(self.config.get("companion", "character_size", 128))
        step = 16 if delta > 0 else -16
        new_size = max(64, min(256, cur + step))
        if new_size != cur:
            self.config.set("companion", "character_size", new_size)
            self.reload_appearance()
            if self._bubble.isVisible():
                self._bubble.reposition(self.geometry())
        event.accept()

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        name = str(self.config.get("identity", "name", "Pixels"))

        act_chat = QAction(f"💬  Open {name} Chat", menu)
        act_chat.triggered.connect(self.open_chat_requested.emit)
        menu.addAction(act_chat)

        act_listen = QAction("🎙️  Push to Talk / Listen", menu)
        act_listen.triggered.connect(self.toggle_listen_requested.emit)
        menu.addAction(act_listen)

        act_mute = QAction("🔇  Unmute Mic" if self._mic_muted else "🔇  Mute Microphone", menu)
        act_mute.triggered.connect(self.toggle_mute_requested.emit)
        menu.addAction(act_mute)

        act_stop_tts = QAction("⏹  Interrupt Speech", menu)
        act_stop_tts.triggered.connect(self.interrupt_speech_requested.emit)
        menu.addAction(act_stop_tts)

        menu.addSeparator()

        # Quick character switcher
        char_menu = menu.addMenu("👾  Switch Character")
        current_cid = str(self.config.get("companion", "character_id", "tiny_robot"))
        for info in self.library.list_all():
            act = QAction(info.name, char_menu)
            act.setCheckable(True)
            act.setChecked(info.id == current_cid)
            act.triggered.connect(lambda _checked=False, cid=info.id: self._switch_character(cid))
            char_menu.addAction(act)

        # Animation preview submenu
        anim_menu = menu.addMenu("✨  Play Animation")
        for st in ANIMATION_STATES:
            act = QAction(STATE_LABELS[st], anim_menu)
            act.triggered.connect(lambda _checked=False, s=st: self._preview_state(s))
            anim_menu.addAction(act)

        # Size submenu
        size_menu = menu.addMenu("📐  Size")
        cur_size = int(self.config.get("companion", "character_size", 128))
        for label, sz in (("Tiny (64px)", 64), ("Small (96px)", 96), ("Medium (128px)", 128), ("Large (176px)", 176), ("XL (224px)", 224)):
            act = QAction(label, size_menu)
            act.setCheckable(True)
            act.setChecked(abs(cur_size - sz) <= 8)
            act.triggered.connect(lambda _checked=False, s=sz: self._set_size(s))
            size_menu.addAction(act)

        act_top = QAction("📌  Always on Top", menu)
        act_top.setCheckable(True)
        act_top.setChecked(bool(self.config.get("companion", "always_on_top", True)))
        act_top.triggered.connect(self._toggle_always_on_top)
        menu.addAction(act_top)

        act_roam = QAction("🚶  Idle Walking", menu)
        act_roam.setCheckable(True)
        act_roam.setChecked(bool(self.config.get("companion", "roaming_enabled", True)))
        act_roam.triggered.connect(self._toggle_roaming)
        menu.addAction(act_roam)

        menu.addSeparator()

        act_creator = QAction("🎨  Character Creator", menu)
        act_creator.triggered.connect(self.open_creator_requested.emit)
        menu.addAction(act_creator)

        act_settings = QAction("⚙️  Settings", menu)
        act_settings.triggered.connect(self.open_settings_requested.emit)
        menu.addAction(act_settings)

        menu.addSeparator()

        act_estop = QAction("🛑  Resume Automation" if self._emergency_stopped else "🛑  EMERGENCY STOP", menu)
        act_estop.triggered.connect(self.emergency_stop_requested.emit)
        menu.addAction(act_estop)

        act_hide = QAction("Hide to System Tray", menu)
        act_hide.triggered.connect(self.hide_companion)
        menu.addAction(act_hide)

        act_quit = QAction(f"Quit {name}", menu)
        act_quit.triggered.connect(self.quit_requested.emit)
        menu.addAction(act_quit)

        menu.exec(global_pos)

    def _switch_character(self, character_id: str) -> None:
        self.config.set("companion", "character_id", character_id)
        self.bus.character_changed.emit(character_id)
        info = self.library.get(character_id)
        self.say(f"Switched to {info.name}!", 2800)

    def _preview_state(self, state: str) -> None:
        self.set_state(state)
        self._is_locked_state = False

    def _set_size(self, size: int) -> None:
        self.config.set("companion", "character_size", size)
        self.reload_appearance()

    def _toggle_always_on_top(self, checked: bool) -> None:
        self.config.set("companion", "always_on_top", checked)
        self._apply_window_flags()

    def _toggle_roaming(self, checked: bool) -> None:
        self.config.set("companion", "roaming_enabled", checked)
        if not checked and self._animator.state == "walking":
            self.set_state("idle")

    def hide_companion(self) -> None:
        self._bubble.hide()
        self.hide()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._bubble.hide()
        super().closeEvent(event)
