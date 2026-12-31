"""Build script to package Pixels into a standalone Windows executable using PyInstaller."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from pixels.graphics.pixel_art_gen import generate_all_assets

ROOT = Path(__file__).resolve().parent


def main() -> int:
    print("1/2 Regenerating crisp pixel-art assets and icon...")
    generate_all_assets()

    print("2/2 Building Windows executable with PyInstaller (Pixels.spec)...")
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(ROOT / "Pixels.spec")]
    res = subprocess.run(cmd, cwd=str(ROOT))
    if res.returncode == 0:
        out = ROOT / "dist" / "Pixels.exe"
        print(f"\nSuccess! Built: {out}")
    else:
        print(f"\nPyInstaller exited with code {res.returncode}")
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
