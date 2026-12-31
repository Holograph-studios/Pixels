"""Procedural crisp pixel-art sprite-sheet generator for Pixels' 5 starter characters.

Generates 192x192 RGBA PNG sprite sheets (6 animation rows x 6 frames of 32x32 pixels)
matching canonical row order: idle, walking, talking, thinking, listening, sleeping.
Also generates the multi-resolution Holograph Studios / Pixels application icon.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Tuple

from PIL import Image, ImageDraw

from pixels.core.constants import (
    ANIMATION_STATES,
    CHARACTERS_DIR,
    ICONS_DIR,
    SPRITE_FRAMES_PER_ROW,
    SPRITE_FRAME_SIZE,
)

RGBA = Tuple[int, int, int, int]


def _hex(h: str, a: int = 255) -> RGBA:
    s = h.lstrip("#")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), a)


def _px(img: Image.Image, x: int, y: int, c: RGBA) -> None:
    if 0 <= x < img.width and 0 <= y < img.height:
        img.putpixel((x, y), c)


def _rect(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, fill: RGBA, outline: RGBA | None = None) -> None:
    draw.rectangle([x0, y0, x1, y1], fill=fill, outline=outline)


def _rounded(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, fill: RGBA, outline: RGBA | None = None) -> None:
    draw.rectangle([x0 + 1, y0, x1 - 1, y1], fill=fill)
    draw.rectangle([x0, y0 + 1, x1, y1 - 1], fill=fill)
    if outline:
        draw.line([(x0 + 1, y0), (x1 - 1, y0)], fill=outline)
        draw.line([(x0 + 1, y1), (x1 - 1, y1)], fill=outline)
        draw.line([(x0, y0 + 1), (x0, y1 - 1)], fill=outline)
        draw.line([(x1, y0 + 1), (x1, y1 - 1)], fill=outline)


def _ellipse_px(draw: ImageDraw.ImageDraw, cx: float, cy: float, rx: float, ry: float, fill: RGBA) -> None:
    for y in range(int(cy - ry - 1), int(cy + ry + 2)):
        for x in range(int(cx - rx - 1), int(cx + rx + 2)):
            if rx > 0 and ry > 0:
                if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0:
                    draw.point((x, y), fill=fill)


def _draw_z(draw: ImageDraw.ImageDraw, x: int, y: int, color: RGBA, small: bool = False) -> None:
    if small:
        pts = [(0, 0), (1, 0), (2, 0), (1, 1), (0, 2), (1, 2), (2, 2)]
    else:
        pts = [
            (0, 0), (1, 0), (2, 0), (3, 0),
            (2, 1), (1, 2),
            (0, 3), (1, 3), (2, 3), (3, 3),
        ]
    for dx, dy in pts:
        draw.point((x + dx, y + dy), fill=color)


def _draw_state_overlay(draw: ImageDraw.ImageDraw, state: str, f: int, accent_a: RGBA, accent_b: RGBA) -> None:
    """Draw expressive state indicator pixels (sound waves, thought dots, listening ring, Zzz)."""
    if state == "talking":
        # Animated soundwave arcs on the right side
        if f % 3 in (0, 1):
            for dy in (-2, -1, 0, 1, 2):
                x = 26 + (1 if abs(dy) <= 1 else 0)
                draw.point((x, 11 + dy), fill=accent_b)
        if f % 3 == 1:
            for dy in (-4, -3, -2, -1, 0, 1, 2, 3, 4):
                x = 28 + (1 if abs(dy) <= 2 else 0)
                if abs(dy) % 2 == 0 or abs(dy) <= 2:
                    draw.point((x, 11 + dy), fill=(*accent_a[:3], 210))
        elif f % 3 == 2:
            for dy in (-3, -2, 2, 3):
                draw.point((28, 11 + dy), fill=(*accent_b[:3], 180))
            draw.point((29, 10), fill=accent_a)
            draw.point((29, 12), fill=accent_a)
    elif state == "thinking":
        # Floating bubble dots above right
        phase = f % 6
        c_dim = (*accent_a[:3], 120)
        c_hi = (*accent_b[:3], 255)
        draw.rectangle([21, 5, 22, 6], fill=c_hi if phase in (0, 1, 2) else c_dim)
        draw.rectangle([24, 3, 25, 4], fill=c_hi if phase in (2, 3, 4) else c_dim)
        draw.rectangle([27, 1, 29, 3], fill=c_hi if phase in (4, 5, 0) else c_dim)
    elif state == "listening":
        # Pulsing cyan listening rings on both sides
        r_a = (*accent_b[:3], 240 if f % 2 == 0 else 130)
        r_b = (*accent_a[:3], 140 if f % 2 == 0 else 230)
        for dy in (-2, -1, 0, 1, 2):
            draw.point((3 if abs(dy) <= 1 else 4, 13 + dy), fill=r_a)
            draw.point((28 if abs(dy) <= 1 else 27, 13 + dy), fill=r_a)
        if f % 3 != 0:
            for dy in (-4, -3, 3, 4):
                draw.point((2, 13 + dy), fill=r_b)
                draw.point((29, 13 + dy), fill=r_b)
    elif state == "sleeping":
        rise = f % 3
        _draw_z(draw, 22, 9 - rise, (*accent_a[:3], 220), small=True)
        _draw_z(draw, 25, 5 - ((f + 1) % 3), (*accent_b[:3], 235), small=False)


# ---------------------------------------------------------------------------
# 1. Tiny Robot ("Pixels" default mascot)
# ---------------------------------------------------------------------------
def _draw_tiny_robot(state: str, f: int) -> Image.Image:
    img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    outline = _hex("#1E1B4B")
    body = _hex("#E2E8F0")
    body_shade = _hex("#CBD5E1")
    purple = _hex("#8B5CF6")
    purple_hi = _hex("#A78BFA")
    cyan = _hex("#38BDF8")
    cyan_hi = _hex("#BAE6FD")
    screen = _hex("#0F172A")
    shadow = _hex("#0B0E1A", 75)

    bob = 0
    if state == "idle":
        bob = 1 if f in (2, 3, 4) else 0
    elif state == "walking":
        bob = -1 if f in (1, 4) else 0
    elif state == "talking":
        bob = -1 if f % 2 == 1 else 0
    elif state == "thinking":
        bob = 1 if f in (1, 2) else 0
    elif state == "listening":
        bob = -1 if f in (0, 1, 3, 4) else 0
    elif state == "sleeping":
        bob = 2

    # Ground shadow
    _ellipse_px(d, 16, 28, 7 if bob <= 0 else 8, 2, shadow)

    y = bob
    # Antenna
    ant_x = 15 + (1 if state == "walking" and f in (1, 2) else (-1 if state == "walking" and f in (4, 5) else 0))
    d.line([(ant_x, 3 + y), (ant_x, 6 + y)], fill=purple)
    orb_c = cyan_hi if (state == "listening" and f % 2 == 0) else (purple_hi if f % 2 == 0 else cyan)
    _rect(d, ant_x - 1, 2 + y, ant_x + 1, 3 + y, orb_c)

    # Head
    _rounded(d, 8, 7 + y, 23, 17 + y, body, outline)
    # Top shine
    d.line([(10, 8 + y), (18, 8 + y)], fill=_hex("#FFFFFF", 200))
    # Side ear panels
    _rect(d, 6, 10 + y, 7, 14 + y, purple)
    _rect(d, 24, 10 + y, 25, 14 + y, purple)
    if state == "listening":
        _rect(d, 6, 11 + y, 7, 13 + y, cyan if f % 2 == 0 else purple_hi)
        _rect(d, 24, 11 + y, 25, 13 + y, cyan if f % 2 == 0 else purple_hi)

    # Face visor
    _rounded(d, 10, 9 + y, 21, 15 + y, screen)

    # Eyes
    blink = state == "idle" and f == 5
    if state == "sleeping":
        d.line([(11, 12 + y), (13, 12 + y)], fill=purple_hi)
        d.line([(18, 12 + y), (20, 12 + y)], fill=purple_hi)
    elif blink:
        d.line([(11, 12 + y), (13, 12 + y)], fill=cyan)
        d.line([(18, 12 + y), (20, 12 + y)], fill=cyan)
    elif state == "thinking":
        _rect(d, 12, 10 + y, 13, 11 + y, purple_hi)
        _rect(d, 18, 10 + y, 19, 11 + y, purple_hi)
    elif state == "talking":
        _rect(d, 11, 10 + y, 13, 11 + y, cyan)
        _rect(d, 18, 10 + y, 20, 11 + y, cyan)
        mouth_h = 1 if f % 2 == 0 else 2
        _rect(d, 14, 13 + y, 17, 13 + y + (mouth_h - 1), cyan_hi)
    else:
        _rect(d, 11, 10 + y, 13, 12 + y, cyan)
        _rect(d, 18, 10 + y, 20, 12 + y, cyan)
        _px(img, 12, 10 + y, cyan_hi)
        _px(img, 19, 10 + y, cyan_hi)
        if state == "idle" and f in (0, 1, 2, 3):
            _px(img, 15, 14 + y, purple_hi)
            _px(img, 16, 14 + y, purple_hi)

    # Torso
    _rounded(d, 10, 18 + y, 21, 24 + y, body_shade, outline)
    _rect(d, 12, 20 + y, 19, 22 + y, purple)
    core_c = cyan_hi if f % 2 == 0 else cyan
    _rect(d, 15, 20 + y, 16, 22 + y, core_c)

    # Arms (fill solid body pixels so outline stays crisp)
    la_y = 19 + y + (1 if state == "walking" and f in (0, 1, 2) else (-1 if state == "walking" else 0))
    ra_y = 19 + y + (-1 if state == "walking" and f in (0, 1, 2) else (1 if state == "walking" else 0))
    if state == "talking" and f % 2 == 0:
        ra_y -= 2
    _rect(d, 7, la_y, 9, la_y + 3, body, outline)
    _rect(d, 22, ra_y, 24, ra_y + 3, body, outline)
    _px(img, 8, la_y + 1, body_shade)
    _px(img, 23, ra_y + 1, body_shade)

    # Legs (taller inner fill so purple shoes pop cleanly)
    if state == "walking":
        step = [(-1, 1), (0, 0), (1, -1), (1, -1), (0, 0), (-1, 1)][f]
        _rect(d, 11, 25 + y + min(0, step[0]), 14, 27 + y + min(0, step[0]), outline)
        _rect(d, 12, 25 + y + min(0, step[0]), 13, 26 + y + min(0, step[0]), purple_hi)
        _rect(d, 17, 25 + y + min(0, step[1]), 20, 27 + y + min(0, step[1]), outline)
        _rect(d, 18, 25 + y + min(0, step[1]), 19, 26 + y + min(0, step[1]), purple_hi)
    else:
        _rect(d, 11, 25 + y, 14, 27 + y, outline)
        _rect(d, 12, 25 + y, 13, 26 + y, purple_hi)
        _rect(d, 17, 25 + y, 20, 27 + y, outline)
        _rect(d, 18, 25 + y, 19, 26 + y, purple_hi)

    _draw_state_overlay(d, state, f, purple_hi, cyan)
    return img


# ---------------------------------------------------------------------------
# 2. Digital Spirit
# ---------------------------------------------------------------------------
def _draw_digital_spirit(state: str, f: int) -> Image.Image:
    img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    glow_outer = _hex("#8B5CF6", 65)
    body = _hex("#DDD6FE")
    body_mid = _hex("#C4B5FD")
    body_shade = _hex("#8B5CF6")
    outline = _hex("#312E81")
    eye = _hex("#1E1B4B")
    spark = _hex("#38BDF8")
    cheek = _hex("#F472B6", 190)
    shadow = _hex("#0B0E1A", 60)

    bob = int(round(math.sin((f / 6.0) * math.tau) * 1.5))
    if state == "sleeping":
        bob = 3
    elif state == "walking":
        bob = int(round(math.sin((f / 6.0) * math.tau) * 2.0))

    _ellipse_px(d, 16, 28, 6 - abs(bob) * 0.4, 1.5, shadow)
    _ellipse_px(d, 16, 15 + bob, 10, 9, glow_outer)

    # Head/torso teardrop
    _ellipse_px(d, 16, 14 + bob, 7.5, 7.5, outline)
    _ellipse_px(d, 16, 14 + bob, 6.5, 6.5, body_mid)
    _ellipse_px(d, 15, 13 + bob, 5.5, 5.5, body)

    # Wavy floating tail wisps
    wave = f % 6
    _rect(d, 10, 17 + bob, 22, 20 + bob, body_mid)
    for i, tx in enumerate((10, 13, 16, 19, 22)):
        wy = 22 + bob + ((i + wave) % 2)
        c = body_shade if i % 2 == 0 else body_mid
        _rect(d, tx - 1, 19 + bob, tx + 1, wy, c)
        if i in (0, 2, 4):
            _px(img, tx, wy + 1, spark if (i + wave) % 3 == 0 else (*body_shade[:3], 180))

    # Sparkle orbiting pixels
    sx = int(16 + math.cos((f / 6.0) * math.tau) * 10)
    sy = int(13 + bob + math.sin((f / 6.0) * math.tau) * 5)
    _rect(d, sx, sy, sx, sy, spark)
    _px(img, sx - 1, sy, _hex("#BAE6FD", 180))
    _px(img, sx + 1, sy, _hex("#BAE6FD", 180))

    # Face
    if state == "sleeping":
        d.line([(12, 14 + bob), (14, 14 + bob)], fill=eye)
        d.line([(18, 14 + bob), (20, 14 + bob)], fill=eye)
    elif state == "idle" and f == 5:
        d.line([(12, 14 + bob), (14, 14 + bob)], fill=eye)
        d.line([(18, 14 + bob), (20, 14 + bob)], fill=eye)
    elif state == "thinking":
        _rect(d, 13, 12 + bob, 14, 13 + bob, eye)
        _rect(d, 19, 12 + bob, 20, 13 + bob, eye)
    else:
        _rect(d, 12, 13 + bob, 13, 15 + bob, eye)
        _rect(d, 18, 13 + bob, 19, 15 + bob, eye)
        _px(img, 12, 13 + bob, _hex("#FFFFFF"))
        _px(img, 18, 13 + bob, _hex("#FFFFFF"))

    _px(img, 11, 16 + bob, cheek)
    _px(img, 20, 16 + bob, cheek)
    if state == "talking":
        mh = 1 if f % 2 == 0 else 2
        _rect(d, 15, 16 + bob, 16, 16 + bob + mh - 1, spark)
    elif state != "sleeping":
        _px(img, 15, 16 + bob, eye)
        _px(img, 16, 16 + bob, eye)

    _draw_state_overlay(d, state, f, _hex("#A78BFA"), spark)
    return img


# ---------------------------------------------------------------------------
# 3. Pixel Cat
# ---------------------------------------------------------------------------
def _draw_pixel_cat(state: str, f: int) -> Image.Image:
    img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    outline = _hex("#0F172A")
    fur = _hex("#312E81")
    fur_hi = _hex("#4F46E5")
    belly = _hex("#C7D2FE")
    ear_in = _hex("#F472B6")
    eye = _hex("#38BDF8")
    eye_hi = _hex("#E0F2FE")
    purple_hi = _hex("#A78BFA")
    shadow = _hex("#0B0E1A", 75)

    _ellipse_px(d, 16, 28, 8, 2, shadow)

    if state == "sleeping":
        # Curled up sleepy loaf
        _ellipse_px(d, 16, 23, 8.5, 4.5, outline)
        _ellipse_px(d, 16, 23, 7.5, 3.8, fur)
        _ellipse_px(d, 14, 21, 5.5, 3.2, fur_hi)
        # Ears
        d.polygon([(9, 19), (10, 15), (13, 18)], fill=fur, outline=outline)
        d.polygon([(14, 18), (17, 15), (18, 19)], fill=fur, outline=outline)
        _px(img, 10, 17, ear_in)
        _px(img, 16, 17, ear_in)
        # Closed eyes
        d.line([(11, 21), (12, 21)], fill=eye_hi)
        d.line([(14, 21), (15, 21)], fill=eye_hi)
        # Tail curled in front
        d.line([(19, 25), (23, 25), (24, 23)], fill=fur_hi)
        _draw_state_overlay(d, state, f, purple_hi, eye)
        return img

    bob = -1 if (state == "walking" and f in (1, 4)) else (1 if state == "idle" and f in (2, 3) else 0)
    if state == "talking" and f % 2 == 1:
        bob = -1

    y = bob
    # Wagging tail
    tw = int(round(math.sin((f / 6.0) * math.tau) * 2))
    d.line([(21, 22 + y), (25, 19 + y + tw), (26, 15 + y + tw)], fill=outline, width=3)
    d.line([(21, 22 + y), (25, 19 + y + tw), (26, 15 + y + tw)], fill=fur_hi, width=1)
    _px(img, 26, 15 + y + tw, belly)

    # Body
    _rounded(d, 10, 17 + y, 21, 25 + y, fur, outline)
    _rounded(d, 13, 19 + y, 18, 24 + y, belly)

    # Paws
    if state == "walking":
        p1 = -1 if f in (0, 1, 2) else 0
        p2 = 0 if f in (0, 1, 2) else -1
        _rect(d, 11, 25 + y + p1, 13, 27 + y + p1, belly, outline)
        _rect(d, 18, 25 + y + p2, 20, 27 + y + p2, belly, outline)
    else:
        _rect(d, 11, 25 + y, 13, 27 + y, belly, outline)
        _rect(d, 18, 25 + y, 20, 27 + y, belly, outline)

    # Ears
    ear_twitch = -1 if (state == "listening" and f % 2 == 0) else 0
    _rect(d, 8, 5 + y + ear_twitch, 12, 10 + y, fur, outline)
    _rect(d, 19, 5 + y, 23, 10 + y, fur, outline)
    _rect(d, 9, 7 + y + ear_twitch, 11, 9 + y, ear_in)
    _rect(d, 20, 7 + y, 22, 9 + y, ear_in)

    # Head
    _rounded(d, 8, 9 + y, 23, 18 + y, fur, outline)
    _rect(d, 10, 10 + y, 21, 12 + y, fur_hi)

    # Eyes
    blink = state == "idle" and f == 5
    if blink:
        d.line([(11, 13 + y), (13, 13 + y)], fill=eye)
        d.line([(18, 13 + y), (20, 13 + y)], fill=eye)
    elif state == "thinking":
        _rect(d, 12, 12 + y, 13, 13 + y, eye)
        _rect(d, 19, 12 + y, 20, 13 + y, eye)
    else:
        _rect(d, 11, 12 + y, 13, 14 + y, eye)
        _rect(d, 18, 12 + y, 20, 14 + y, eye)
        _px(img, 11, 12 + y, eye_hi)
        _px(img, 18, 12 + y, eye_hi)

    # Nose & mouth
    _px(img, 15, 15 + y, ear_in)
    _px(img, 16, 15 + y, ear_in)
    if state == "talking" and f % 2 == 1:
        _rect(d, 15, 16 + y, 16, 17 + y, ear_in)
    else:
        _px(img, 14, 16 + y, belly)
        _px(img, 17, 16 + y, belly)

    # Collar with glowing bell
    d.line([(10, 18 + y), (21, 18 + y)], fill=purple_hi)
    _rect(d, 15, 18 + y, 16, 19 + y, eye)

    _draw_state_overlay(d, state, f, purple_hi, eye)
    return img


# ---------------------------------------------------------------------------
# 4. Miniature Astronaut
# ---------------------------------------------------------------------------
def _draw_mini_astronaut(state: str, f: int) -> Image.Image:
    img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    outline = _hex("#1E1B4B")
    suit = _hex("#F1F5F9")
    suit_sh = _hex("#CBD5E1")
    pack = _hex("#64748B")
    visor = _hex("#0F172A")
    visor_glow = _hex("#8B5CF6")
    cyan = _hex("#38BDF8")
    flame_a = _hex("#38BDF8")
    flame_b = _hex("#A78BFA")
    shadow = _hex("#0B0E1A", 70)

    bob = int(round(math.sin((f / 6.0) * math.tau) * 1.2))
    if state == "sleeping":
        bob = 2
    y = bob

    _ellipse_px(d, 16, 28, 7, 1.8, shadow)

    # Backpack + subtle thruster flame
    _rounded(d, 7, 16 + y, 10, 23 + y, pack, outline)
    if state in ("walking", "listening", "talking") or f % 2 == 0:
        fh = 2 + (f % 2)
        _rect(d, 8, 24 + y, 9, 24 + y + fh - 1, flame_a if f % 2 == 0 else flame_b)

    # Helmet with soft rounded top
    _rounded(d, 9, 6 + y, 22, 16 + y, suit, outline)
    _rounded(d, 11, 8 + y, 20, 14 + y, visor)
    d.line([(12, 9 + y), (14, 9 + y)], fill=visor_glow)
    _px(img, 12, 10 + y, cyan)

    # Expressive HUD eyes inside visor
    if state == "sleeping":
        d.line([(13, 12 + y), (14, 12 + y)], fill=flame_b)
        d.line([(17, 12 + y), (18, 12 + y)], fill=flame_b)
    elif state == "idle" and f == 5:
        d.line([(13, 12 + y), (14, 12 + y)], fill=cyan)
        d.line([(17, 12 + y), (18, 12 + y)], fill=cyan)
    elif state == "talking":
        _rect(d, 13, 11 + y, 14, 12 + y, cyan)
        _rect(d, 17, 11 + y, 18, 12 + y, cyan)
        if f % 2 == 1:
            _rect(d, 15, 13 + y, 16, 13 + y, _hex("#BAE6FD"))
    else:
        _rect(d, 13, 11 + y, 14, 12 + y, cyan)
        _rect(d, 17, 11 + y, 18, 12 + y, cyan)

    # Body suit
    _rounded(d, 11, 17 + y, 20, 23 + y, suit, outline)
    _rect(d, 13, 18 + y, 18, 21 + y, suit_sh)
    _rect(d, 14, 19 + y, 15, 20 + y, cyan)
    _rect(d, 16, 19 + y, 17, 20 + y, flame_b)

    # Arms
    ra_y = 17 + y + (-1 if state == "talking" and f % 2 == 0 else 0)
    _rect(d, 21, ra_y, 23, ra_y + 4, suit, outline)

    # Boots
    if state == "walking":
        l_off = -1 if f in (0, 1, 2) else 0
        r_off = 0 if f in (0, 1, 2) else -1
        _rect(d, 11, 24 + y + l_off, 14, 27 + y + l_off, suit_sh, outline)
        _rect(d, 17, 24 + y + r_off, 20, 27 + y + r_off, suit_sh, outline)
    else:
        _rect(d, 11, 24 + y, 14, 27 + y, suit_sh, outline)
        _rect(d, 17, 24 + y, 20, 27 + y, suit_sh, outline)

    _draw_state_overlay(d, state, f, flame_b, cyan)
    return img


# ---------------------------------------------------------------------------
# 5. Glowing Pixel Orb (J.A.R.V.I.S.-inspired core)
# ---------------------------------------------------------------------------
def _draw_glowing_orb(state: str, f: int) -> Image.Image:
    img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    bob = int(round(math.sin((f / 6.0) * math.tau) * 1.5))
    if state == "sleeping":
        bob = 2
    cx, cy = 16, 15 + bob

    purple = _hex("#8B5CF6")
    purple_hi = _hex("#A78BFA")
    cyan = _hex("#38BDF8")
    core_hi = _hex("#E0F2FE")
    shadow = _hex("#0B0E1A", 65)

    _ellipse_px(d, 16, 28, 6, 1.5, shadow)

    # Pulse radius
    pulse = 0.7 if f % 2 == 0 else -0.3
    if state == "talking":
        pulse = 1.6 if f % 2 == 0 else -0.6
    elif state == "sleeping":
        pulse = -1.2

    # Outer aura
    _ellipse_px(d, cx, cy, 9.5 + pulse, 9.5 + pulse, (*purple[:3], 70))
    _ellipse_px(d, cx, cy, 7.2 + pulse * 0.5, 7.2 + pulse * 0.5, (*cyan[:3], 130))
    # Main ring
    _ellipse_px(d, cx, cy, 5.8, 5.8, _hex("#1E1B4B"))
    _ellipse_px(d, cx, cy, 4.9, 4.9, purple if f % 2 == 0 else _hex("#6366F1"))
    # Inner glowing core
    _ellipse_px(d, cx, cy, 3.2, 3.2, cyan)
    _ellipse_px(d, cx - 1, cy - 1, 1.4, 1.4, core_hi)

    # Orbiting holographic ring dots
    for i in range(4):
        ang = (f / 6.0) * math.tau + i * (math.pi / 2)
        ox = int(round(cx + math.cos(ang) * 9.0))
        oy = int(round(cy + math.sin(ang) * 3.8))
        c = core_hi if i % 2 == 0 else purple_hi
        if state != "sleeping" or i % 2 == 0:
            _rect(d, ox, oy, ox + 1 if i == 0 else ox, oy, c)

    # Talking waveform across core
    if state == "talking":
        for dx in range(-4, 5):
            h = (abs(dx + f) % 3) + 1
            d.line([(cx + dx, cy - h), (cx + dx, cy + h)], fill=core_hi)
    elif state == "listening":
        for deg in range(0, 360, 30):
            rad = math.radians(deg + f * 15)
            rx = int(round(cx + math.cos(rad) * (10.2 if f % 2 == 0 else 8.8)))
            ry = int(round(cy + math.sin(rad) * (10.2 if f % 2 == 0 else 8.8)))
            _px(img, rx, ry, cyan)

    _draw_state_overlay(d, state, f, purple_hi, cyan)
    return img


STARTER_CHARACTERS: List[Dict] = [
    {
        "id": "tiny_robot",
        "name": "Tiny Robot",
        "description": "Pixels' signature companion — a friendly violet & cyan mini-bot with a glowing visor.",
        "builder": _draw_tiny_robot,
        "fps": {"idle": 4, "walking": 8, "talking": 8, "thinking": 6, "listening": 7, "sleeping": 3},
        "accent": "#8B5CF6",
    },
    {
        "id": "digital_spirit",
        "name": "Digital Spirit",
        "description": "A floating lavender wisp with expressive eyes and orbiting data sparkles.",
        "builder": _draw_digital_spirit,
        "fps": {"idle": 5, "walking": 7, "talking": 8, "thinking": 6, "listening": 7, "sleeping": 3},
        "accent": "#A78BFA",
    },
    {
        "id": "pixel_cat",
        "name": "Pixel Cat",
        "description": "A cozy midnight-indigo companion with twitching ears and a curled sleepy pose.",
        "builder": _draw_pixel_cat,
        "fps": {"idle": 4, "walking": 8, "talking": 8, "thinking": 6, "listening": 7, "sleeping": 3},
        "accent": "#6366F1",
    },
    {
        "id": "mini_astronaut",
        "name": "Mini Astronaut",
        "description": "A tiny space explorer with a holographic visor and humming thruster pack.",
        "builder": _draw_mini_astronaut,
        "fps": {"idle": 5, "walking": 8, "talking": 8, "thinking": 6, "listening": 7, "sleeping": 3},
        "accent": "#38BDF8",
    },
    {
        "id": "glowing_orb",
        "name": "Glowing Pixel Orb",
        "description": "A J.A.R.V.I.S.-inspired holographic AI core with orbiting rings and waveform pulses.",
        "builder": _draw_glowing_orb,
        "fps": {"idle": 6, "walking": 8, "talking": 10, "thinking": 7, "listening": 8, "sleeping": 3},
        "accent": "#38BDF8",
    },
]


def build_sprite_sheet(builder_fn) -> Image.Image:
    """Build a 192x192 sprite sheet for a character builder function."""
    w = SPRITE_FRAME_SIZE * SPRITE_FRAMES_PER_ROW
    h = SPRITE_FRAME_SIZE * len(ANIMATION_STATES)
    sheet = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for row_idx, state in enumerate(ANIMATION_STATES):
        for col_idx in range(SPRITE_FRAMES_PER_ROW):
            frame = builder_fn(state, col_idx)
            sheet.paste(frame, (col_idx * SPRITE_FRAME_SIZE, row_idx * SPRITE_FRAME_SIZE))
    return sheet


def generate_app_icon(out_dir: Path | None = None) -> Tuple[Path, Path]:
    """Generate the Pixels pixel-art app icon (PNG + multi-size ICO)."""
    target = out_dir or ICONS_DIR
    target.mkdir(parents=True, exist_ok=True)
    # Compose Tiny Robot centered on a dark indigo rounded badge with purple/blue glow
    base = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    d.rounded_rectangle([2, 2, 61, 61], radius=14, fill=_hex("#0F1326"), outline=_hex("#8B5CF6"), width=3)
    d.rounded_rectangle([6, 6, 57, 57], radius=11, fill=_hex("#181D36"), outline=_hex("#38BDF8", 120), width=1)
    robot = _draw_tiny_robot("idle", 0).resize((48, 48), Image.Resampling.NEAREST)
    base.paste(robot, (8, 8), robot)

    png_path = target / "pixels_icon.png"
    ico_path = target / "pixels_icon.ico"
    base_256 = base.resize((256, 256), Image.Resampling.NEAREST)
    base_256.save(png_path, "PNG")
    base_256.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return png_path, ico_path


def generate_all_assets(characters_dir: Path | None = None, icons_dir: Path | None = None) -> List[Path]:
    """Generate all 5 starter character sprite sheets, metadata JSONs, and app icons."""
    c_dir = characters_dir or CHARACTERS_DIR
    c_dir.mkdir(parents=True, exist_ok=True)
    created: List[Path] = []

    for char in STARTER_CHARACTERS:
        sheet = build_sprite_sheet(char["builder"])
        png_path = c_dir / f"{char['id']}.png"
        sheet.save(png_path, "PNG")
        meta = {
            "id": char["id"],
            "name": char["name"],
            "description": char["description"],
            "frame_width": SPRITE_FRAME_SIZE,
            "frame_height": SPRITE_FRAME_SIZE,
            "frames_per_row": SPRITE_FRAMES_PER_ROW,
            "states": ANIMATION_STATES,
            "fps": char["fps"],
            "accent": char["accent"],
            "builtin": True,
        }
        meta_path = c_dir / f"{char['id']}.json"
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        created.extend([png_path, meta_path])

    png_ico, ico_path = generate_app_icon(icons_dir)
    created.extend([png_ico, ico_path])
    return created
