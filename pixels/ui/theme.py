"""Styled dark-theme Qt stylesheet with soft purple and blue accents."""

from __future__ import annotations

from pixels.core.constants import THEME_COLORS as C


def build_stylesheet() -> str:
    return f"""
    QWidget {{
        background-color: {C['bg_dark']};
        color: {C['text_primary']};
        font-family: "Segoe UI", "Inter", system-ui, sans-serif;
        font-size: 13px;
    }}
    QMainWindow, QDialog {{
        background-color: {C['bg_dark']};
    }}
    QFrame#card, QGroupBox {{
        background-color: {C['bg_card']};
        border: 1px solid {C['border']};
        border-radius: 12px;
    }}
    QGroupBox {{
        margin-top: 14px;
        padding: 14px 12px 12px 12px;
        font-weight: 600;
        color: {C['accent_purple_soft']};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 12px;
        padding: 0 6px;
        color: {C['accent_purple_soft']};
    }}
    QLabel {{
        background: transparent;
        color: {C['text_primary']};
    }}
    QLabel#muted {{
        color: {C['text_secondary']};
        font-size: 12px;
    }}
    QLabel#title {{
        font-size: 18px;
        font-weight: 700;
        color: {C['text_primary']};
    }}
    QLabel#subtitle {{
        font-size: 12px;
        color: {C['accent_blue']};
    }}
    QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background-color: {C['bg_input']};
        border: 1px solid {C['border']};
        border-radius: 8px;
        padding: 7px 10px;
        color: {C['text_primary']};
        selection-background-color: {C['accent_purple']};
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border: 1px solid {C['border_focus']};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {C['bg_card']};
        border: 1px solid {C['border']};
        selection-background-color: {C['accent_purple']};
        color: {C['text_primary']};
        outline: none;
    }}
    QPushButton {{
        background-color: {C['bg_hover']};
        border: 1px solid {C['border']};
        border-radius: 8px;
        padding: 7px 14px;
        color: {C['text_primary']};
        font-weight: 600;
    }}
    QPushButton:hover {{
        background-color: #2C3561;
        border-color: {C['accent_purple_soft']};
    }}
    QPushButton:pressed {{
        background-color: #1D2342;
    }}
    QPushButton:disabled {{
        color: {C['text_muted']};
        background-color: {C['bg_surface']};
        border-color: #1F2544;
    }}
    QPushButton#primary {{
        background-color: {C['accent_purple']};
        border: 1px solid {C['accent_purple_soft']};
        color: #FFFFFF;
    }}
    QPushButton#primary:hover {{
        background-color: #7C3AED;
    }}
    QPushButton#accentBlue {{
        background-color: #1D4ED8;
        border: 1px solid {C['accent_blue']};
        color: #FFFFFF;
    }}
    QPushButton#accentBlue:hover {{
        background-color: #2563EB;
    }}
    QPushButton#danger {{
        background-color: {C['danger_bg']};
        border: 1px solid {C['danger']};
        color: #FECACA;
    }}
    QPushButton#danger:hover {{
        background-color: #5C1F30;
    }}
    QPushButton#ghost {{
        background-color: transparent;
        border: 1px solid transparent;
        color: {C['text_secondary']};
        padding: 5px 10px;
    }}
    QPushButton#ghost:hover {{
        background-color: {C['bg_hover']};
        color: {C['text_primary']};
    }}
    QTabWidget::pane {{
        border: 1px solid {C['border']};
        border-radius: 10px;
        background-color: {C['bg_surface']};
        top: -1px;
    }}
    QTabBar::tab {{
        background-color: {C['bg_dark']};
        color: {C['text_secondary']};
        border: 1px solid transparent;
        border-top-left-radius: 8px;
        border-top-right-radius: 8px;
        padding: 8px 16px;
        margin-right: 4px;
        font-weight: 600;
    }}
    QTabBar::tab:selected {{
        background-color: {C['bg_surface']};
        color: {C['accent_blue']};
        border: 1px solid {C['border']};
        border-bottom-color: {C['bg_surface']};
    }}
    QTabBar::tab:hover:!selected {{
        color: {C['text_primary']};
        background-color: {C['bg_card']};
    }}
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: {C['bg_surface']};
        width: 8px;
        border-radius: 4px;
        margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: {C['border']};
        border-radius: 4px;
        min-height: 24px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {C['accent_purple']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}
    QSlider::groove:horizontal {{
        height: 6px;
        background: {C['bg_input']};
        border-radius: 3px;
        border: 1px solid {C['border']};
    }}
    QSlider::sub-page:horizontal {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
            stop:0 {C['accent_purple']}, stop:1 {C['accent_blue']});
        border-radius: 3px;
    }}
    QSlider::handle:horizontal {{
        background: #FFFFFF;
        border: 2px solid {C['accent_purple']};
        width: 14px;
        height: 14px;
        margin: -5px 0;
        border-radius: 8px;
    }}
    QCheckBox {{
        spacing: 8px;
        background: transparent;
    }}
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        border-radius: 5px;
        border: 1px solid {C['border']};
        background-color: {C['bg_input']};
    }}
    QCheckBox::indicator:checked {{
        background-color: {C['accent_purple']};
        border-color: {C['accent_purple_soft']};
    }}
    QTableWidget, QListWidget {{
        background-color: {C['bg_input']};
        border: 1px solid {C['border']};
        border-radius: 8px;
        gridline-color: {C['border']};
        alternate-background-color: {C['bg_surface']};
    }}
    QHeaderView::section {{
        background-color: {C['bg_card']};
        color: {C['text_secondary']};
        border: none;
        border-bottom: 1px solid {C['border']};
        padding: 6px 8px;
        font-weight: 600;
    }}
    QMenu {{
        background-color: {C['bg_card']};
        border: 1px solid {C['border']};
        border-radius: 10px;
        padding: 6px;
        color: {C['text_primary']};
    }}
    QMenu::item {{
        padding: 7px 20px 7px 14px;
        border-radius: 6px;
    }}
    QMenu::item:selected {{
        background-color: {C['accent_purple']};
        color: #FFFFFF;
    }}
    QMenu::separator {{
        height: 1px;
        background-color: {C['border']};
        margin: 5px 8px;
    }}
    """
