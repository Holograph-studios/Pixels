"""Animated sprite-sheet engine supporting state machines, smooth scaling, and tinting."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PIL import Image
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPixmap

from pixels.core.constants import ANIMATION_STATES, SPRITE_FRAMES_PER_ROW, SPRITE_FRAME_SIZE


def pil_to_qpixmap(img: Image.Image) -> QPixmap:
    """Convert a Pillow RGBA image to a Qt QPixmap."""
    rgba = img.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    qimg = QImage(data, rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888)
    return QPixmap.fromImage(qimg.copy())


def apply_color_tint(img: Image.Image, hex_color: str, strength: float = 0.45) -> Image.Image:
    """Apply a soft hue/color tint to non-transparent pixels while preserving shading."""
    if not hex_color:
        return img
    s = hex_color.lstrip("#")
    if len(s) != 6:
        return img
    try:
        tr, tg, tb = int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except ValueError:
        return img

    rgba = img.convert("RGBA")
    pixels = rgba.load()
    w, h = rgba.size
    inv = 1.0 - max(0.0, min(1.0, strength))
    str_clamped = 1.0 - inv
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            if a == 0:
                continue
            lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
            # Blend tinted luminance with original pixel to preserve crisp contrast & dark outlines
            if lum < 0.18:
                continue
            nr = int(r * inv + (tr * min(1.25, lum + 0.15)) * str_clamped)
            ng = int(g * inv + (tg * min(1.25, lum + 0.15)) * str_clamped)
            nb = int(b * inv + (tb * min(1.25, lum + 0.15)) * str_clamped)
            pixels[x, y] = (max(0, min(255, nr)), max(0, min(255, ng)), max(0, min(255, nb)), a)
    return rgba


class SpriteSheet:
    """Loaded sprite sheet sliced into per-state lists of crisp PIL frames."""

    def __init__(
        self,
        image_path: Path,
        frame_width: int = SPRITE_FRAME_SIZE,
        frame_height: int = SPRITE_FRAME_SIZE,
        states: Optional[List[str]] = None,
        frames_per_row: Optional[int] = None,
        fps_map: Optional[Dict[str, float]] = None,
        color_tint: str = "",
        tint_strength: float = 0.42,
    ) -> None:
        self.image_path = Path(image_path)
        self.frame_width = max(8, int(frame_width))
        self.frame_height = max(8, int(frame_height))
        self.states = list(states or ANIMATION_STATES)
        self.fps_map = dict(fps_map or {})
        self.color_tint = color_tint
        self.tint_strength = tint_strength
        self.frames: Dict[str, List[Image.Image]] = {}
        self._load(frames_per_row)

    def _load(self, frames_per_row: Optional[int]) -> None:
        raw = Image.open(self.image_path).convert("RGBA")
        if self.color_tint:
            raw = apply_color_tint(raw, self.color_tint, self.tint_strength)

        cols = frames_per_row or max(1, raw.width // self.frame_width)
        rows = max(1, raw.height // self.frame_height)

        for row_idx, state in enumerate(self.states):
            actual_row = min(row_idx, rows - 1)
            row_frames: List[Image.Image] = []
            for col_idx in range(cols):
                x0 = col_idx * self.frame_width
                y0 = actual_row * self.frame_height
                if x0 + self.frame_width > raw.width or y0 + self.frame_height > raw.height:
                    break
                crop = raw.crop((x0, y0, x0 + self.frame_width, y0 + self.frame_height))
                # Skip fully empty trailing frames if sheet has sparse rows
                if col_idx > 0 and crop.getbbox() is None:
                    continue
                row_frames.append(crop)
            if not row_frames:
                row_frames = [raw.crop((0, 0, min(self.frame_width, raw.width), min(self.frame_height, raw.height)))]
            self.frames[state] = row_frames

    def get_frames(self, state: str) -> List[Image.Image]:
        return self.frames.get(state) or self.frames.get("idle") or next(iter(self.frames.values()))

    def get_fps(self, state: str) -> float:
        return float(self.fps_map.get(state, 5.0))


class SpriteAnimator(QObject):
    """Drives timed frame advances and emits crisp scaled QPixmaps for rendering."""

    frame_changed = Signal(QPixmap)
    state_changed = Signal(str)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._sheet: Optional[SpriteSheet] = None
        self._state: str = "idle"
        self._frame_idx: int = 0
        self._speed: float = 1.0
        self._size: int = 128
        self._flipped: bool = False
        self._pixmap_cache: Dict[tuple, QPixmap] = {}

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)

    @property
    def state(self) -> str:
        return self._state

    @property
    def speed(self) -> float:
        return self._speed

    @property
    def size(self) -> int:
        return self._size

    @property
    def flipped(self) -> bool:
        return self._flipped

    def load_sheet(self, sheet: SpriteSheet) -> None:
        self._sheet = sheet
        self._pixmap_cache.clear()
        self._frame_idx = 0
        self._sync_interval()
        self._emit_current()
        if not self._timer.isActive():
            self._timer.start()

    def set_state(self, state: str) -> None:
        norm = state.lower().strip()
        if norm not in ANIMATION_STATES:
            norm = "idle"
        if norm != self._state:
            self._state = norm
            self._frame_idx = 0
            self._sync_interval()
            self.state_changed.emit(self._state)
            self._emit_current()

    def set_speed(self, speed: float) -> None:
        self._speed = max(0.25, min(3.0, float(speed)))
        self._sync_interval()

    def set_size(self, size: int) -> None:
        new_size = max(48, min(320, int(size)))
        if new_size != self._size:
            self._size = new_size
            self._pixmap_cache.clear()
            self._emit_current()

    def set_flipped(self, flipped: bool) -> None:
        if flipped != self._flipped:
            self._flipped = flipped
            self._emit_current()

    def stop(self) -> None:
        self._timer.stop()

    def start(self) -> None:
        if self._sheet is not None and not self._timer.isActive():
            self._sync_interval()
            self._timer.start()

    def current_pixmap(self) -> Optional[QPixmap]:
        if self._sheet is None:
            return None
        frames = self._sheet.get_frames(self._state)
        idx = self._frame_idx % len(frames)
        key = (self._state, idx, self._size, self._flipped)
        cached = self._pixmap_cache.get(key)
        if cached is not None:
            return cached
        pil_frame = frames[idx]
        if self._flipped:
            pil_frame = pil_frame.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        # Keep crisp pixel edges using NEAREST resampling
        scaled = pil_frame.resize((self._size, self._size), Image.Resampling.NEAREST)
        pm = pil_to_qpixmap(scaled)
        self._pixmap_cache[key] = pm
        return pm

    def _sync_interval(self) -> None:
        if self._sheet is None:
            return
        fps = max(1.0, self._sheet.get_fps(self._state) * self._speed)
        self._timer.setInterval(max(40, int(1000.0 / fps)))

    def _advance(self) -> None:
        if self._sheet is None:
            return
        frames = self._sheet.get_frames(self._state)
        self._frame_idx = (self._frame_idx + 1) % len(frames)
        self._emit_current()

    def _emit_current(self) -> None:
        pm = self.current_pixmap()
        if pm is not None:
            self.frame_changed.emit(pm)
