"""Application-wide constants, paths, defaults, and theme palette."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Dict, List


def get_base_dir() -> Path:
    """Return the runtime root directory (supports PyInstaller frozen builds)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent.parent.parent


def get_user_data_dir() -> Path:
    """Return the persistent per-user application data directory for Windows, macOS, or Linux."""
    candidates: List[Path] = []
    override = os.environ.get("PIXELS_DATA_DIR")
    if override:
        candidates.append(Path(override))
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        if local_app_data:
            candidates.append(Path(local_app_data) / "HolographStudios" / "Pixels")
    elif sys.platform == "darwin":
        candidates.append(Path.home() / "Library" / "Application Support" / "HolographStudios" / "Pixels")
    else:
        xdg_data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        candidates.append(Path(xdg_data) / "HolographStudios" / "Pixels")
    candidates.append(Path.home() / ".pixels")
    candidates.append(get_base_dir() / ".pixels_data")

    for path in candidates:
        try:
            path.mkdir(parents=True, exist_ok=True)
            return path
        except OSError:
            continue
    return get_base_dir() / ".pixels_data"


BASE_DIR: Path = get_base_dir()
ASSETS_DIR: Path = BASE_DIR / "assets"
CHARACTERS_DIR: Path = ASSETS_DIR / "characters"
ICONS_DIR: Path = ASSETS_DIR / "icons"

USER_DATA_DIR: Path = get_user_data_dir()
USER_CHARACTERS_DIR: Path = USER_DATA_DIR / "characters"
USER_PRESETS_DIR: Path = USER_DATA_DIR / "presets"
SCREENSHOTS_DIR: Path = USER_DATA_DIR / "screenshots"
LOGS_DIR: Path = USER_DATA_DIR / "logs"

CONFIG_FILE: Path = USER_DATA_DIR / "config.json"
ACTION_HISTORY_FILE: Path = LOGS_DIR / "action_history.jsonl"
SECRETS_VAULT_FILE: Path = USER_DATA_DIR / "secrets.dpapi"

for _d in (USER_CHARACTERS_DIR, USER_PRESETS_DIR, SCREENSHOTS_DIR, LOGS_DIR):
    try:
        _d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

# Animation states in canonical sprite-sheet row order
ANIMATION_STATES: List[str] = [
    "idle",
    "walking",
    "talking",
    "thinking",
    "listening",
    "sleeping",
]

SPRITE_FRAME_SIZE: int = 32
SPRITE_FRAMES_PER_ROW: int = 6

STATE_LABELS: Dict[str, str] = {
    "idle": "Idle",
    "walking": "Walking",
    "talking": "Talking",
    "thinking": "Thinking",
    "listening": "Listening",
    "sleeping": "Sleeping",
}

DEFAULT_IDENTITY = {
    "name": "Pixels",
    "user_name": "",
    "wake_word": "Hey Pixels",
    "personality": (
        "Friendly, intelligent, helpful, and slightly playful. "
        "Inspired by J.A.R.V.I.S. and F.R.I.D.A.Y., concise, clear, and transparent "
        "about every action taken on the computer."
    ),
    "language": "en",
    "accent": "en-US",
}

DEFAULT_COMPANION = {
    "character_id": "tiny_robot",
    "character_size": 128,
    "animation_speed": 1.0,
    "always_on_top": True,
    "roaming_enabled": True,
    "show_speech_bubbles": True,
    "bubble_duration_ms": 5200,
    "sleep_timeout_seconds": 180,
    "pos_x": -1,
    "pos_y": -1,
    "color_tint": "",
    "palette_overrides": {},
    "opacity": 1.0,
}

DEFAULT_VOICE = {
    "enabled": True,
    "wake_word_enabled": True,
    "mic_muted": False,
    "push_to_talk_hotkey": "ctrl+space",
    "stt_engine": "auto",  # auto | faster_whisper | speech_recognition
    "whisper_model": "base",
    "whisper_device": "cpu",
    "wake_sensitivity": 0.72,
    "silence_threshold": 0.008,
    "silence_duration_s": 0.85,
    "max_record_s": 12.0,
    "tts_engine": "edge_tts",  # edge_tts | sapi | pyttsx3 | off
    "tts_voice": "en-US-AriaNeural",
    "tts_rate": 1.0,
    "tts_volume": 0.9,
    "input_device": None,
}

DEFAULT_AI = {
    "provider": "ollama",  # ollama | openai_compatible | gemini
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "llama3.2",
    "openai_base_url": "https://api.openai.com/v1",
    "openai_model": "gpt-4o-mini",
    "gemini_model": "gemini-3.5-flash-lite",
    "temperature": 0.6,
    "max_history_turns": 16,
    "max_tool_steps": 6,
    "timeout_s": 60,
}

# Risk levels: "safe" (auto-allow if enabled), "confirm" (prompt user), "deny" (blocked)
DEFAULT_PERMISSIONS = {
    "open_app": "safe",
    "close_app": "confirm",
    "window_control": "safe",
    "search_apps": "safe",
    "open_file_folder": "safe",
    "create_folder": "safe",
    "rename_file": "confirm",
    "move_file": "confirm",
    "copy_file": "safe",
    "search_files": "safe",
    "read_text_file": "confirm",
    "delete_file": "confirm",
    "mouse_control": "confirm",
    "keyboard_control": "confirm",
    "capture_screenshot": "confirm",
    "system_info": "safe",
    "set_volume": "safe",
    "open_settings": "safe",
    "lock_computer": "confirm",
    "send_to_recycle_bin": True,
    "allowed_dirs": [],  # Empty = user profile directories allowed by default checks
    "emergency_stop_hotkey": "ctrl+shift+escape",
}

DEFAULT_STARTUP = {
    "launch_at_startup": False,
    "start_minimized": False,
    "minimize_to_tray": True,
    "show_welcome_bubble": True,
}

EDGE_TTS_VOICES: List[Dict[str, str]] = [
    {"id": "en-US-AriaNeural", "label": "Aria (US Female — Warm & Friendly)"},
    {"id": "en-US-GuyNeural", "label": "Guy (US Male — Crisp & Helpful)"},
    {"id": "en-US-JennyNeural", "label": "Jenny (US Female — Expressive)"},
    {"id": "en-US-ChristopherNeural", "label": "Christopher (US Male — Calm)"},
    {"id": "en-GB-SoniaNeural", "label": "Sonia (UK Female — F.R.I.D.A.Y. feel)"},
    {"id": "en-GB-RyanNeural", "label": "Ryan (UK Male — J.A.R.V.I.S. feel)"},
    {"id": "en-IE-EmilyNeural", "label": "Emily (Irish Female — Lively)"},
    {"id": "en-AU-NatashaNeural", "label": "Natasha (AU Female — Bright)"},
    {"id": "en-IN-NeerjaNeural", "label": "Neerja (IN Female — Clear)"},
    {"id": "en-IN-PrabhatNeural", "label": "Prabhat (IN Male — Steady)"},
    {"id": "ja-JP-NanamiNeural", "label": "Nanami (JP Female)"},
    {"id": "es-ES-ElviraNeural", "label": "Elvira (ES Female)"},
    {"id": "fr-FR-DeniseNeural", "label": "Denise (FR Female)"},
    {"id": "de-DE-KatjaNeural", "label": "Katja (DE Female)"},
]

# Soft purple & blue dark theme tokens
THEME_COLORS: Dict[str, str] = {
    "bg_dark": "#0B0E1A",
    "bg_surface": "#121629",
    "bg_card": "#181D36",
    "bg_input": "#111528",
    "bg_hover": "#22294A",
    "border": "#2A325C",
    "border_focus": "#8B5CF6",
    "accent_purple": "#8B5CF6",
    "accent_purple_soft": "#A78BFA",
    "accent_blue": "#38BDF8",
    "accent_blue_deep": "#3B82F6",
    "text_primary": "#EEF2FF",
    "text_secondary": "#A5B4CF",
    "text_muted": "#6E7B9C",
    "success": "#34D399",
    "warning": "#FBBF24",
    "danger": "#F87171",
    "danger_bg": "#3A1722",
}
