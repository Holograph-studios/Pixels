# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec file for Pixels (Windows, macOS, Linux)."""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

block_cipher = None
ROOT = Path(SPECPATH)

# Collect full NumPy 2.x package (fixes missing numpy._core submodules in PyInstaller)
np_datas, np_binaries, np_hiddenimports = collect_all("numpy")

datas = [
    (str(ROOT / "assets"), "assets"),
    *np_datas,
    *collect_data_files("certifi"),
]

binaries = [
    *np_binaries,
]

hiddenimports = [
    *np_hiddenimports,
    "numpy._core",
    "numpy._core._exceptions",
    "numpy._core.multiarray",
    "numpy._core.umath",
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

icon_path = None
if sys.platform == "win32":
    ico = ROOT / "assets" / "icons" / "pixels_icon.ico"
    icon_path = str(ico) if ico.exists() else None
elif sys.platform == "darwin":
    png = ROOT / "assets" / "icons" / "pixels_icon.png"
    icon_path = str(png) if png.exists() else None

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter", "matplotlib", "pandas", "torch", "scipy",
        "transformers", "faster_whisper", "ctranslate2", "onnxruntime",
        "huggingface_hub", "tokenizers", "safetensors", "pydub",
        "openai", "anthropic", "google", "playwright", "cv2", "PyQt6",
        "streamlit", "gradio", "altair", "pydeck", "pyarrow", "sympy",
        "trimesh", "networkx", "pytest",
    ],
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

if sys.platform == "darwin":
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="Pixels",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        icon=icon_path,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.zipfiles,
        a.datas,
        strip=False,
        upx=False,
        name="Pixels",
    )
    app = BUNDLE(
        coll,
        name="Pixels.app",
        icon=icon_path,
        bundle_identifier="com.holographstudios.pixels",
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name="Pixels",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        icon=icon_path,
    )
