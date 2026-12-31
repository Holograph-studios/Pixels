"""Interactive Character Creator with live animation preview, tinting, import & presets."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QColorDialog,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pixels.core.config import ConfigManager
from pixels.core.constants import ANIMATION_STATES, ICONS_DIR, STATE_LABELS
from pixels.core.events import EventBus
from pixels.graphics.character_library import CharacterLibrary
from pixels.graphics.sprite_engine import SpriteAnimator, pil_to_qpixmap

COLOR_SWATCHES = [
    ("Original", ""),
    ("Violet", "#8B5CF6"),
    ("Sky Blue", "#38BDF8"),
    ("Rose", "#F472B6"),
    ("Mint", "#34D399"),
    ("Amber", "#FBBF24"),
    ("Coral", "#FB7185"),
    ("Indigo", "#6366F1"),
]


class CharacterCreatorWindow(QDialog):
    """Customize Pixels' appearance, import sprite sheets, preview animations & save presets."""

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

        self._selected_id = str(config.get("companion", "character_id", "tiny_robot"))
        self._selected_tint = str(config.get("companion", "color_tint", "") or "")
        self._selected_speed = float(config.get("companion", "animation_speed", 1.0))
        self._selected_size = int(config.get("companion", "character_size", 128))

        self._preview_animator = SpriteAnimator(self)
        self._preview_animator.frame_changed.connect(self._on_preview_frame)

        icon_path = ICONS_DIR / "pixels_icon.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.setWindowTitle("Pixels — Character Creator")
        self.resize(860, 620)
        self._build_ui()
        self._populate_characters()
        self._populate_presets()
        self._reload_preview()

    def _build_ui(self) -> None:
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(14)

        # Left column: Character list + import + delete
        left = QVBoxLayout()
        left.setSpacing(8)
        lbl_chars = QLabel("Characters")
        lbl_chars.setObjectName("title")
        left.addWidget(lbl_chars)

        self._char_list = QListWidget()
        self._char_list.setMinimumWidth(220)
        self._char_list.currentItemChanged.connect(self._on_char_selected)
        left.addWidget(self._char_list, 1)

        import_btn = QPushButton("＋ Import Sprite Sheet (PNG)")
        import_btn.setObjectName("accentBlue")
        import_btn.clicked.connect(self._on_import_sheet)
        left.addWidget(import_btn)

        self._del_char_btn = QPushButton("Delete Custom Character")
        self._del_char_btn.setObjectName("danger")
        self._del_char_btn.clicked.connect(self._on_delete_custom)
        left.addWidget(self._del_char_btn)

        outer.addLayout(left, 0)

        # Middle column: Live Preview + Animation state selector
        mid = QVBoxLayout()
        mid.setSpacing(10)

        preview_card = QFrame()
        preview_card.setObjectName("card")
        pv_lay = QVBoxLayout(preview_card)
        pv_lay.setContentsMargins(16, 16, 16, 16)
        pv_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._preview_lbl = QLabel()
        self._preview_lbl.setFixedSize(220, 220)
        self._preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_lbl.setStyleSheet("background-color: #0E1224; border: 1px solid #2A325C; border-radius: 14px;")
        pv_lay.addWidget(self._preview_lbl)

        self._char_name_lbl = QLabel("")
        self._char_name_lbl.setObjectName("title")
        self._char_name_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._char_desc_lbl = QLabel("")
        self._char_desc_lbl.setObjectName("muted")
        self._char_desc_lbl.setWordWrap(True)
        self._char_desc_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pv_lay.addWidget(self._char_name_lbl)
        pv_lay.addWidget(self._char_desc_lbl)
        mid.addWidget(preview_card)

        state_grp = QGroupBox("Preview Animations")
        sg = QGridLayout(state_grp)
        for i, st in enumerate(ANIMATION_STATES):
            b = QPushButton(STATE_LABELS[st])
            b.clicked.connect(lambda _c=False, s=st: self._preview_animator.set_state(s))
            sg.addWidget(b, i // 3, i % 3)
        mid.addWidget(state_grp)

        outer.addLayout(mid, 1)

        # Right column: Color Tint, Size/Speed, Presets, Apply
        right = QVBoxLayout()
        right.setSpacing(10)

        color_grp = QGroupBox("Color Tint")
        cg = QGridLayout(color_grp)
        for i, (label, hx) in enumerate(COLOR_SWATCHES):
            btn = QPushButton(label)
            if hx:
                btn.setStyleSheet(f"border-left: 6px solid {hx}; text-align: left; padding-left: 8px;")
            btn.clicked.connect(lambda _c=False, h=hx: self._set_tint(h))
            cg.addWidget(btn, i // 2, i % 2)
        custom_color_btn = QPushButton("Custom Color…")
        custom_color_btn.clicked.connect(self._on_pick_color)
        cg.addWidget(custom_color_btn, 4, 0, 1, 2)
        right.addWidget(color_grp)

        tune_grp = QGroupBox("Size & Speed")
        tf = QFormLayout(tune_grp)
        self._size_slider = QSlider(Qt.Orientation.Horizontal)
        self._size_slider.setRange(64, 256)
        self._size_slider.setSingleStep(16)
        self._size_slider.setValue(self._selected_size)
        self._size_val = QLabel(f"{self._selected_size} px")
        self._size_slider.valueChanged.connect(self._on_size_changed)
        tf.addRow("Desktop Size:", self._size_slider)
        tf.addRow("", self._size_val)

        self._speed_slider = QSlider(Qt.Orientation.Horizontal)
        self._speed_slider.setRange(25, 250)
        self._speed_slider.setValue(int(self._selected_speed * 100))
        self._speed_val = QLabel(f"{self._selected_speed:.2f}x")
        self._speed_slider.valueChanged.connect(self._on_speed_changed)
        tf.addRow("Anim Speed:", self._speed_slider)
        tf.addRow("", self._speed_val)
        right.addWidget(tune_grp)

        preset_grp = QGroupBox("Saved Presets")
        pl = QVBoxLayout(preset_grp)
        self._preset_list = QListWidget()
        self._preset_list.setMaximumHeight(110)
        self._preset_list.itemDoubleClicked.connect(lambda _it: self._on_load_preset())
        pl.addWidget(self._preset_list)
        prow = QHBoxLayout()
        save_p = QPushButton("Save")
        save_p.clicked.connect(self._on_save_preset)
        load_p = QPushButton("Load")
        load_p.clicked.connect(self._on_load_preset)
        del_p = QPushButton("Del")
        del_p.setObjectName("danger")
        del_p.clicked.connect(self._on_delete_preset)
        prow.addWidget(save_p)
        prow.addWidget(load_p)
        prow.addWidget(del_p)
        pl.addLayout(prow)
        right.addWidget(preset_grp)

        apply_btn = QPushButton("✨ Apply to Desktop Companion")
        apply_btn.setObjectName("primary")
        apply_btn.setMinimumHeight(38)
        apply_btn.clicked.connect(self._on_apply_live)
        right.addWidget(apply_btn)

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        right.addWidget(close_btn)

        outer.addLayout(right, 0)

    def _populate_characters(self) -> None:
        self._char_list.blockSignals(True)
        self._char_list.clear()
        select_row = 0
        for i, info in enumerate(self.library.list_all()):
            tag = "" if info.builtin else " [Custom]"
            item = QListWidgetItem(f"{info.name}{tag}")
            item.setData(Qt.ItemDataRole.UserRole, info.id)
            self._char_list.addItem(item)
            if info.id == self._selected_id:
                select_row = i
        self._char_list.setCurrentRow(select_row)
        self._char_list.blockSignals(False)
        self._update_delete_button()

    def _populate_presets(self) -> None:
        self._preset_list.clear()
        for p in self.config.list_presets():
            item = QListWidgetItem(str(p.get("preset_name")))
            item.setData(Qt.ItemDataRole.UserRole, p)
            self._preset_list.addItem(item)

    def _update_delete_button(self) -> None:
        try:
            info = self.library.get(self._selected_id)
            self._del_char_btn.setEnabled(not info.builtin)
        except Exception:
            self._del_char_btn.setEnabled(False)

    def _on_char_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if current is None:
            return
        self._selected_id = str(current.data(Qt.ItemDataRole.UserRole))
        self._update_delete_button()
        self._reload_preview()

    def _reload_preview(self) -> None:
        try:
            info = self.library.get(self._selected_id)
            self._char_name_lbl.setText(info.name)
            self._char_desc_lbl.setText(info.description)
            sheet = self.library.load_sheet(self._selected_id, color_tint=self._selected_tint)
            self._preview_animator.set_size(180)
            self._preview_animator.set_speed(self._selected_speed)
            self._preview_animator.load_sheet(sheet)
        except Exception as exc:
            self._char_desc_lbl.setText(f"Error loading character: {exc}")

    def _on_preview_frame(self, pm: QPixmap) -> None:
        self._preview_lbl.setPixmap(pm)

    def _set_tint(self, hex_color: str) -> None:
        self._selected_tint = hex_color
        self._reload_preview()

    def _on_pick_color(self) -> None:
        initial = QColor(self._selected_tint) if self._selected_tint else QColor("#8B5CF6")
        chosen = QColorDialog.getColor(initial, self, "Choose Character Tint Color")
        if chosen.isValid():
            self._set_tint(chosen.name())

    def _on_size_changed(self, value: int) -> None:
        self._selected_size = int(value)
        self._size_val.setText(f"{self._selected_size} px")

    def _on_speed_changed(self, value: int) -> None:
        self._selected_speed = value / 100.0
        self._speed_val.setText(f"{self._selected_speed:.2f}x")
        self._preview_animator.set_speed(self._selected_speed)

    def _on_apply_live(self) -> None:
        self.config.update_section("companion", {
            "character_id": self._selected_id,
            "color_tint": self._selected_tint,
            "character_size": self._selected_size,
            "animation_speed": round(self._selected_speed, 2),
        })
        self.bus.character_changed.emit(self._selected_id)
        self.bus.config_updated.emit("companion")
        info = self.library.get(self._selected_id)
        self.bus.bubble_requested.emit(f"Now appearing as {info.name}!", 3000)

    def _on_import_sheet(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Import Custom Sprite Sheet (PNG)",
            str(Path.home()),
            "PNG Images (*.png)",
        )
        if not path_str:
            return
        name, ok = QInputDialog.getText(self, "Character Name", "Name for your custom character:", text=Path(path_str).stem.title())
        if not ok or not name.strip():
            return
        fw, ok = QInputDialog.getInt(self, "Frame Width", "Pixel width of each frame:", 32, 8, 512, 8)
        if not ok:
            return
        fh, ok = QInputDialog.getInt(self, "Frame Height", "Pixel height of each frame:", fw, 8, 512, 8)
        if not ok:
            return
        cols, ok = QInputDialog.getInt(self, "Frames per Row", "Columns per animation row:", 6, 1, 24, 1)
        if not ok:
            return
        try:
            info = self.library.import_sprite_sheet(
                source_png=path_str,
                name=name.strip(),
                frame_width=fw,
                frame_height=fh,
                frames_per_row=cols,
            )
            self._selected_id = info.id
            self._populate_characters()
            self._reload_preview()
            QMessageBox.information(self, "Imported", f"Imported '{info.name}'! Click 'Apply to Desktop Companion' to switch live.")
        except Exception as exc:
            QMessageBox.warning(self, "Import Failed", str(exc))

    def _on_delete_custom(self) -> None:
        info = self.library.get(self._selected_id)
        if info.builtin:
            return
        ans = QMessageBox.question(
            self,
            "Delete Character",
            f"Delete custom character '{info.name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.library.delete_custom(info.id)
            self._selected_id = "tiny_robot"
            self._populate_characters()
            self._reload_preview()

    def _on_save_preset(self) -> None:
        name, ok = QInputDialog.getText(self, "Save Preset", "Preset name:")
        if not ok or not name.strip():
            return
        self.config.save_preset(name.strip(), {
            "character_id": self._selected_id,
            "color_tint": self._selected_tint,
            "character_size": self._selected_size,
            "animation_speed": round(self._selected_speed, 2),
        })
        self._populate_presets()

    def _on_load_preset(self) -> None:
        item = self._preset_list.currentItem()
        if item is None:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, dict):
            return
        self._selected_id = str(data.get("character_id", self._selected_id))
        self._selected_tint = str(data.get("color_tint", "") or "")
        self._selected_size = int(data.get("character_size", 128))
        self._selected_speed = float(data.get("animation_speed", 1.0))
        self._size_slider.setValue(self._selected_size)
        self._speed_slider.setValue(int(self._selected_speed * 100))
        self._populate_characters()
        self._reload_preview()
        self._on_apply_live()

    def _on_delete_preset(self) -> None:
        item = self._preset_list.currentItem()
        if item is None:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, dict) and data.get("_file"):
            self.config.delete_preset(data["_file"])
            self._populate_presets()
