"""Floating rounded speech bubble attached to the desktop companion."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel, QVBoxLayout, QWidget


class SpeechBubble(QWidget):
    """Frameless transparent speech bubble that tracks the companion window."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._tail_offset_x: int = 40
        self._accent: QColor = QColor("#8B5CF6")
        self._border_cyan: QColor = QColor("#38BDF8")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 20)

        self._title_lbl = QLabel("")
        title_font = QFont("Segoe UI", 9, QFont.Weight.Bold)
        self._title_lbl.setFont(title_font)
        self._title_lbl.setStyleSheet("color: #A78BFA; background: transparent;")
        layout.addWidget(self._title_lbl)

        self._text_lbl = QLabel("")
        text_font = QFont("Segoe UI", 10)
        self._text_lbl.setFont(text_font)
        self._text_lbl.setWordWrap(True)
        self._text_lbl.setMaximumWidth(280)
        self._text_lbl.setStyleSheet("color: #EEF2FF; background: transparent;")
        layout.addWidget(self._text_lbl)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def show_message(
        self,
        text: str,
        anchor_rect: QRect,
        title: str = "Pixels",
        duration_ms: int = 5000,
        always_on_top: bool = True,
    ) -> None:
        """Display a message bubble anchored above the companion window."""
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint
        )
        if always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        if self.windowFlags() != flags:
            self.setWindowFlags(flags)

        self._title_lbl.setText(title)
        self._text_lbl.setText(text.strip()[:360])
        self.adjustSize()
        self.reposition(anchor_rect)
        self.show()
        self.raise_()

        self._hide_timer.stop()
        if duration_ms > 0:
            self._hide_timer.start(duration_ms)

    def reposition(self, anchor_rect: QRect) -> None:
        """Position the bubble above the companion and clamp inside screen bounds."""
        screen = QGuiApplication.screenAt(anchor_rect.center()) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)

        bw, bh = self.width(), self.height()
        desired_x = anchor_rect.center().x() - bw // 2
        desired_y = anchor_rect.top() - bh + 2

        clamped_x = max(avail.left() + 8, min(desired_x, avail.right() - bw - 8))
        clamped_y = max(avail.top() + 8, desired_y)

        # If near top edge, show right below companion
        if desired_y < avail.top() + 8:
            clamped_y = min(avail.bottom() - bh - 8, anchor_rect.bottom() + 4)

        self._tail_offset_x = max(24, min(bw - 24, anchor_rect.center().x() - clamped_x))
        self.move(QPoint(clamped_x, clamped_y))
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._hide_timer.stop()
        self.hide()
        event.accept()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w, h = self.width(), self.height()
        bubble_h = h - 10

        path = QPainterPath()
        path.addRoundedRect(2, 2, w - 4, bubble_h - 2, 13, 13)

        # Pointer triangle at bottom
        tx = self._tail_offset_x
        tail = QPainterPath()
        tail.moveTo(tx - 8, bubble_h - 1)
        tail.lineTo(tx, h - 2)
        tail.lineTo(tx + 8, bubble_h - 1)
        tail.closeSubpath()

        combined = path.united(tail)

        # Deep navy glass fill with soft purple/cyan border
        p.setBrush(QColor(18, 22, 41, 240))
        pen = QPen(self._accent, 1.8)
        p.setPen(pen)
        p.drawPath(combined)

        # Subtle top cyan highlight line
        p.setPen(QPen(QColor(56, 189, 248, 120), 1.0))
        p.drawLine(16, 4, max(20, w - 16), 4)
        p.end()
