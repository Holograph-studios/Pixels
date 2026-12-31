"""Explicit security confirmation dialog for sensitive or destructive actions."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from pixels.core.constants import ICONS_DIR


class ConfirmActionDialog(QDialog):
    """Modal dialog showing exact action details and risk badge before execution."""

    def __init__(
        self,
        action: str,
        description: str,
        params: Dict[str, Any],
        risk_level: str = "confirm",
        assistant_name: str = "Pixels",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{assistant_name} — Permission Required")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.setModal(True)
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        # Header badge
        badge_text = "SENSITIVE ACTION" if action in ("delete_file", "close_app", "lock_computer") else "CONFIRM ACTION"
        badge_color = "#F87171" if "SENSITIVE" in badge_text else "#FBBF24"
        badge_bg = "#3A1722" if "SENSITIVE" in badge_text else "#3B2F13"

        badge = QLabel(f"  🛡  {badge_text}  ")
        badge.setStyleSheet(
            f"background-color: {badge_bg}; color: {badge_color}; "
            f"border: 1px solid {badge_color}; border-radius: 6px; "
            f"padding: 4px 8px; font-weight: 700; font-size: 11px;"
        )
        badge.setFixedHeight(26)
        header_row = QHBoxLayout()
        header_row.addWidget(badge)
        header_row.addStretch()
        layout.addLayout(header_row)

        title = QLabel(f"{assistant_name} wants to perform an action:")
        title.setObjectName("title")
        layout.addWidget(title)

        desc = QLabel(description)
        desc.setWordWrap(True)
        desc.setStyleSheet(
            "background-color: #181D36; border: 1px solid #2A325C; "
            "border-radius: 8px; padding: 12px; color: #EEF2FF; font-size: 13px; font-weight: 600;"
        )
        layout.addWidget(desc)

        details_lbl = QLabel(f"Tool ID: {action}   •   Policy: {risk_level}")
        details_lbl.setObjectName("muted")
        layout.addWidget(details_lbl)

        if params:
            param_box = QPlainTextEdit()
            param_box.setReadOnly(True)
            param_box.setMaximumHeight(110)
            param_box.setPlainText(json.dumps(params, indent=2, ensure_ascii=False))
            layout.addWidget(param_box)

        note = QLabel("Only approve if you requested this action. Nothing executes if you click Deny.")
        note.setWordWrap(True)
        note.setObjectName("muted")
        layout.addWidget(note)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        deny_btn = QPushButton("Deny")
        deny_btn.setObjectName("danger")
        deny_btn.clicked.connect(self.reject)
        deny_btn.setDefault(True)

        allow_btn = QPushButton("Allow Once")
        allow_btn.setObjectName("primary")
        allow_btn.clicked.connect(self.accept)

        btn_row.addWidget(deny_btn)
        btn_row.addWidget(allow_btn)
        layout.addLayout(btn_row)
