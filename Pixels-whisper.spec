# -*- mode: python ; coding: utf-8 -*-
"""Optional PyInstaller spec bundling Faster-Whisper for offline, fast local STT.

Build manually with:
    python -m PyInstaller --noconfirm --clean Pixels-whisper.spec
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

block_cipher = None
ROOT = Path(SPECPATH)

np_datas, np_binaries, np_hiddenimports = collect_all("numpy")
fw_datas, fw_binaries, fw_hiddenimports = collect_all("faster_whisper")
ct_datas, ct_binaries, ct_hiddenimports = collect_all("ctranslate2")
tk_datas, tk_binaries, tk_hiddenimports = collect_all("tokenizers")

datas = [
    (str(ROOT / "assets"), "assets"),
    *np_datas,
    *fw_datas,
    *ct_datas,
    *tk_datas,
    *collect_data_files("certifi"),
]

binaries = [
    *np_binaries,
    *fw_binaries,
    *ct_binaries,
    *tk_binaries,
]

hiddenimports = [
    *np_hiddenimports,
    *fw_hiddenimports,
    *ct_hiddenimports,
    *tk_hiddenimports,
    "numpy._core",
    "numpy._core._exceptions",
    "numpy._core.multiarray",
    "numpy._core.umath",
    "huggingface_hub",
    "PySide6.QtNetwork",
    "psutil",
    "pyautogui",
    "pygetwindow",
    "mss",
    "send2trash",
    "edge_tts",
    "pygame",
    "sounddevice",
    "speech_recognition",
]

if sys.platform == "win32":
    hiddenimports.extend([
        "pycaw",
        "comtypes",
        "win32com.client",
        "win32gui",
        "win32con",
        "pythoncom",
    ])

icon_path = str(ROOT / "assets" / "icons" / "pixels_icon.ico") if sys.platform == "win32" else None

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pandas", "torch", "scipy", "cv2", "PyQt6", "playwright", "pytest"],
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="Pixels-Whisper",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    icon=icon_path,
)
