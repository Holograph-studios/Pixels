"""Interruptible Text-to-Speech supporting Edge TTS (neural), Windows SAPI5, and pyttsx3."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Callable, Optional


def _strip_markdown_for_speech(text: str) -> str:
    """Make spoken replies sound natural instead of reading markdown symbols aloud."""
    s = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"\*([^*]+)\*", r"\1", s)
    s = re.sub(r"https?://\S+", "link", s)
    s = re.sub(r"[_#>~]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:900]


class TTSEngine:
    """Non-blocking, interruptible TTS engine with Edge TTS & offline Windows SAPI5."""

    def __init__(self) -> None:
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._sapi_voice = None
        self._native_proc: Optional[subprocess.Popen] = None
        self._pygame_ready = False
        self._speaking = False

    @property
    def is_speaking(self) -> bool:
        return self._speaking

    def _ensure_pygame(self) -> bool:
        if self._pygame_ready:
            return True
        try:
            import pygame

            if not pygame.mixer.get_init():
                pygame.mixer.init()
            self._pygame_ready = True
            return True
        except Exception:
            return False

    def stop(self) -> None:
        """Immediately interrupt any currently playing speech."""
        self._stop_event.set()
        try:
            if self._pygame_ready:
                import pygame

                if pygame.mixer.get_init() and pygame.mixer.music.get_busy():
                    pygame.mixer.music.stop()
        except Exception:
            pass
        if self._sapi_voice is not None:
            try:
                # SVSFPurgeBeforeSpeak (2) | SVSFlagsAsync (1)
                self._sapi_voice.Speak("", 3)
            except Exception:
                pass
        if self._native_proc is not None and self._native_proc.poll() is None:
            try:
                self._native_proc.terminate()
            except Exception:
                pass

    def speak(
        self,
        text: str,
        engine: str = "edge_tts",
        voice: str = "en-US-AriaNeural",
        rate: float = 1.0,
        volume: float = 0.9,
        on_start: Optional[Callable[[], None]] = None,
        on_done: Optional[Callable[[], None]] = None,
    ) -> None:
        """Speak text on a background thread; calling stop() interrupts immediately."""
        clean = _strip_markdown_for_speech(text)
        if not clean or engine == "off":
            if on_done:
                on_done()
            return

        self.stop()
        self._stop_event.clear()

        def _worker() -> None:
            with self._lock:
                self._speaking = True
                if on_start:
                    on_start()
                try:
                    ok = False
                    if engine == "edge_tts":
                        ok = self._speak_edge_tts(clean, voice, rate, volume)
                    elif engine == "pyttsx3":
                        ok = self._speak_pyttsx3(clean, rate, volume)
                    elif engine in ("sapi", "native"):
                        ok = self._speak_native_offline(clean, rate, volume)
                    # Automatic offline fallback if Edge TTS fails (e.g., no internet)
                    if not ok and not self._stop_event.is_set() and engine == "edge_tts":
                        self._speak_native_offline(clean, rate, volume)
                finally:
                    self._speaking = False
                    if on_done:
                        on_done()

        threading.Thread(target=_worker, daemon=True, name="PixelsTTS").start()

    def _speak_edge_tts(self, text: str, voice: str, rate: float, volume: float) -> bool:
        tmp_path: Optional[Path] = None
        try:
            import edge_tts
            import pygame

            if not self._ensure_pygame():
                return False

            rate_pct = int(round((max(0.6, min(1.8, rate)) - 1.0) * 100))
            rate_str = f"{rate_pct:+d}%"
            vol_pct = int(round((max(0.1, min(1.0, volume)) - 1.0) * 100))
            vol_str = f"{vol_pct:+d}%"

            fd, raw_name = tempfile.mkstemp(prefix="pixels_tts_", suffix=".mp3")
            os.close(fd)
            tmp_path = Path(raw_name)

            async def _synth() -> None:
                comm = edge_tts.Communicate(text, voice=voice or "en-US-AriaNeural", rate=rate_str, volume=vol_str)
                await comm.save(str(tmp_path))

            asyncio.run(_synth())
            if self._stop_event.is_set():
                return True

            pygame.mixer.music.load(str(tmp_path))
            pygame.mixer.music.set_volume(max(0.0, min(1.0, volume)))
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                if self._stop_event.is_set():
                    pygame.mixer.music.stop()
                    break
                pygame.time.wait(50)
            try:
                pygame.mixer.music.unload()
            except Exception:
                pass
            return True
        except Exception:
            return False
        finally:
            if tmp_path is not None and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except Exception:
                    pass

    def _speak_native_offline(self, text: str, rate: float, volume: float) -> bool:
        if sys.platform == "win32":
            return self._speak_sapi(text, rate, volume)
        if sys.platform == "darwin" and shutil.which("say"):
            try:
                wpm = max(120, min(320, int(round(190 * rate))))
                proc = subprocess.Popen(["say", "-r", str(wpm), text])
                self._native_proc = proc
                while proc.poll() is None:
                    if self._stop_event.is_set():
                        proc.terminate()
                        break
                    threading.Event().wait(0.05)
                return True
            except Exception:
                return False
            finally:
                self._native_proc = None
        for tool in ("espeak-ng", "espeak"):
            if shutil.which(tool):
                try:
                    wpm = max(100, min(320, int(round(165 * rate))))
                    amp = max(20, min(200, int(round(volume * 140))))
                    proc = subprocess.Popen([tool, "-s", str(wpm), "-a", str(amp), text])
                    self._native_proc = proc
                    while proc.poll() is None:
                        if self._stop_event.is_set():
                            proc.terminate()
                            break
                        threading.Event().wait(0.05)
                    return True
                except Exception:
                    return False
                finally:
                    self._native_proc = None
        return self._speak_pyttsx3(text, rate, volume)

    def _speak_sapi(self, text: str, rate: float, volume: float) -> bool:
        if sys.platform != "win32":
            return False
        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
            try:
                sp = win32com.client.Dispatch("SAPI.SpVoice")
                self._sapi_voice = sp
                sp.Rate = max(-10, min(10, int(round((rate - 1.0) * 10))))
                sp.Volume = max(0, min(100, int(round(volume * 100))))
                # SVSFlagsAsync = 1
                sp.Speak(text, 1)
                while not sp.WaitUntilDone(80):
                    if self._stop_event.is_set():
                        sp.Speak("", 3)
                        break
                return True
            finally:
                self._sapi_voice = None
                pythoncom.CoUninitialize()
        except Exception:
            return False

    def _speak_pyttsx3(self, text: str, rate: float, volume: float) -> bool:
        try:
            import pyttsx3  # type: ignore[import-not-found]

            eng = pyttsx3.init()
            eng.setProperty("rate", int(185 * max(0.6, min(1.8, rate))))
            eng.setProperty("volume", max(0.0, min(1.0, volume)))
            eng.say(text)
            eng.runAndWait()
            return True
        except Exception:
            return False
