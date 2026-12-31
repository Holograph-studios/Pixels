"""Pixels — Entry point for Holograph Studios' customizable pixel-art AI desktop assistant."""

from __future__ import annotations

import argparse
import sys

from PySide6.QtCore import Qt
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from pixels.app import PixelsApp
from pixels.graphics.pixel_art_gen import generate_all_assets
from pixels.core.constants import CHARACTERS_DIR

INSTANCE_KEY = "HolographStudios_Pixels_SingleInstance"


def _is_already_running() -> bool:
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_KEY)
    if sock.waitForConnected(150):
        sock.disconnectFromServer()
        return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Pixels AI Desktop Assistant by Holograph Studios")
    parser.add_argument("--minimized", action="store_true", help="Start quietly without welcome bubble")
    args = parser.parse_args()

    # Ensure starter pixel-art assets exist on first run
    if not (CHARACTERS_DIR / "tiny_robot.png").exists():
        generate_all_assets()

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qt_app = QApplication(sys.argv)

    if _is_already_running():
        return 0

    server = QLocalServer()
    QLocalServer.removeServer(INSTANCE_KEY)
    server.listen(INSTANCE_KEY)

    controller = PixelsApp(qt_app, start_minimized=args.minimized)
    # Keep references alive for the app lifetime
    qt_app._pixels_controller = controller  # type: ignore[attr-defined]
    qt_app._pixels_ipc = server  # type: ignore[attr-defined]

    return qt_app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
