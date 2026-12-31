"""Tests for starter sprite sheets, tinting, and custom sprite-sheet imports."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from pixels.core.constants import ANIMATION_STATES, SPRITE_FRAMES_PER_ROW, SPRITE_FRAME_SIZE
from pixels.graphics.character_library import CharacterLibrary
from pixels.graphics.sprite_engine import apply_color_tint


def test_all_starter_characters_valid(tmp_path: Path) -> None:
    lib = CharacterLibrary(user_dir=tmp_path / "user_chars")
    chars = lib.list_all()
    ids = {c.id for c in chars}
    assert {"tiny_robot", "digital_spirit", "pixel_cat", "mini_astronaut", "glowing_orb"}.issubset(ids)

    for c in chars:
        sheet = lib.load_sheet(c.id)
        for st in ANIMATION_STATES:
            frames = sheet.get_frames(st)
            assert len(frames) == SPRITE_FRAMES_PER_ROW, f"{c.id} {st} frame count mismatch"
            for idx, frame in enumerate(frames):
                assert frame.size == (SPRITE_FRAME_SIZE, SPRITE_FRAME_SIZE)
                assert frame.getbbox() is not None, f"{c.id} {st}[{idx}] is completely empty!"


def test_tint_preserves_transparency() -> None:
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    for x in range(4, 12):
        for y in range(4, 12):
            img.putpixel((x, y), (200, 200, 200, 255))
    tinted = apply_color_tint(img, "#38BDF8", strength=0.6)
    assert tinted.getpixel((0, 0))[3] == 0
    assert tinted.getpixel((8, 8))[2] > tinted.getpixel((8, 8))[0]  # Blue channel boosted


def test_custom_sprite_sheet_import_and_delete(tmp_path: Path) -> None:
    lib = CharacterLibrary(user_dir=tmp_path / "user_chars")
    src_sheet = tmp_path / "my_bot.png"
    img = Image.new("RGBA", (32 * 4, 32 * 6), (0, 0, 0, 0))
    for r in range(6):
        for c in range(4):
            img.putpixel((c * 32 + 16, r * 32 + 16), (139, 92, 246, 255))
    img.save(src_sheet, "PNG")

    imported = lib.import_sprite_sheet(src_sheet, name="My Test Bot", frame_width=32, frame_height=32, frames_per_row=4)
    assert not imported.builtin
    loaded = lib.load_sheet(imported.id)
    assert len(loaded.get_frames("idle")) == 4

    assert lib.delete_custom(imported.id) is True
    assert lib.delete_custom("tiny_robot") is False
