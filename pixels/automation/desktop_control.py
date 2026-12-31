"""Mouse, keyboard, hotkey, and screenshot desktop automation via PyAutoGUI & mss."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from pixels.core.constants import SCREENSHOTS_DIR

_BLOCKED_HOTKEYS = {
    ("ctrl", "alt", "delete"),
    ("ctrl", "alt", "del"),
    ("win", "r"),  # Prevent unchecked Run-dialog shell execution
}


def _load_pyautogui():
    """Lazy-import PyAutoGUI so headless/Wayland Linux sessions never crash on startup."""
    import pyautogui

    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.08
    return pyautogui


def mouse_move(x: int, y: int, duration: float = 0.25) -> Dict[str, Any]:
    pyautogui = _load_pyautogui()
    sw, sh = pyautogui.size()
    tx = max(0, min(sw - 1, int(x)))
    ty = max(0, min(sh - 1, int(y)))
    dur = max(0.0, min(2.0, float(duration)))
    pyautogui.moveTo(tx, ty, duration=dur)
    return {"ok": True, "x": tx, "y": ty, "message": f"Moved cursor to ({tx}, {ty})."}


def mouse_click(
    x: Optional[int] = None,
    y: Optional[int] = None,
    button: str = "left",
    clicks: int = 1,
) -> Dict[str, Any]:
    pyautogui = _load_pyautogui()
    btn = button.lower().strip()
    if btn not in ("left", "right", "middle"):
        return {"ok": False, "error": f"Invalid mouse button '{button}'."}
    n = max(1, min(3, int(clicks)))
    if x is not None and y is not None:
        sw, sh = pyautogui.size()
        tx = max(0, min(sw - 1, int(x)))
        ty = max(0, min(sh - 1, int(y)))
        pyautogui.click(x=tx, y=ty, button=btn, clicks=n)
        return {"ok": True, "x": tx, "y": ty, "button": btn, "clicks": n, "message": f"Clicked ({tx}, {ty})."}
    pyautogui.click(button=btn, clicks=n)
    pos = pyautogui.position()
    return {"ok": True, "x": pos.x, "y": pos.y, "button": btn, "clicks": n, "message": f"Clicked at ({pos.x}, {pos.y})."}


def mouse_scroll(clicks: int, x: Optional[int] = None, y: Optional[int] = None) -> Dict[str, Any]:
    pyautogui = _load_pyautogui()
    amount = max(-20, min(20, int(clicks)))
    if x is not None and y is not None:
        pyautogui.scroll(amount * 100, x=int(x), y=int(y))
    else:
        pyautogui.scroll(amount * 100)
    direction = "up" if amount > 0 else "down"
    return {"ok": True, "clicks": amount, "message": f"Scrolled {direction}."}


def keyboard_type(text: str, interval: float = 0.015) -> Dict[str, Any]:
    pyautogui = _load_pyautogui()
    if not text:
        return {"ok": False, "error": "Text to type is empty."}
    safe_text = text[:1500]
    pyautogui.write(safe_text, interval=max(0.0, min(0.15, float(interval))))
    return {"ok": True, "length": len(safe_text), "message": f"Typed {len(safe_text)} character(s)."}


def keyboard_hotkey(keys: List[str]) -> Dict[str, Any]:
    pyautogui = _load_pyautogui()
    if not keys or len(keys) > 4:
        return {"ok": False, "error": "Provide 1 to 4 keys for a shortcut."}
    norm = [k.strip().lower() for k in keys if k.strip()]
    remap = {"control": "ctrl", "windows": "win", "super": "win", "return": "enter", "escape": "esc"}
    norm = [remap.get(k, k) for k in norm]
    if tuple(norm) in _BLOCKED_HOTKEYS:
        return {"ok": False, "error": f"Shortcut {'+'.join(norm)} is blocked for safety."}
    valid = set(pyautogui.KEYBOARD_KEYS)
    invalid = [k for k in norm if k not in valid]
    if invalid:
        return {"ok": False, "error": f"Unknown key(s): {', '.join(invalid)}"}
    pyautogui.hotkey(*norm)
    return {"ok": True, "keys": norm, "message": f"Pressed shortcut {' + '.join(k.upper() for k in norm)}."}


def capture_screenshot(filename: str = "") -> Dict[str, Any]:
    """Capture the primary monitor screenshot and save it to Pixels screenshots directory."""
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    if filename.strip():
        clean = Path(filename.strip()).name
        if not clean.lower().endswith(".png"):
            clean += ".png"
    else:
        clean = f"pixels_shot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
    dest = SCREENSHOTS_DIR / clean

    try:
        import mss
        from PIL import Image

        with mss.mss() as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(mon)
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            img.save(dest, "PNG")
    except Exception:
        pyautogui = _load_pyautogui()
        shot = pyautogui.screenshot()
        shot.save(dest, "PNG")

    return {"ok": True, "path": str(dest), "message": f"Saved screenshot to {dest}."}
