"""Unified voice pipeline connecting mic capture, wake word, STT, and interruptible TTS."""

from __future__ import annotations

from datetime import datetime
import threading
from typing import Optional

from PySide6.QtCore import QObject, Signal

from pixels.core.config import ConfigManager
from pixels.core.constants import LOGS_DIR
from pixels.core.events import EventBus
from pixels.voice.audio_capture import record_utterance_detailed, resolve_best_input_device
from pixels.voice.stt_engine import STTEngine
from pixels.voice.tts_engine import TTSEngine
from pixels.voice.wake_word import WakeWordDetector


class VoiceManager(QObject):
    """Coordinates continuous wake-word listening, push-to-talk, mute, and speech output."""

    command_captured = Signal(str, str)  # (source: "wake"|"ptt", text)
    status_changed = Signal(str)         # human-readable mic status
    error_occurred = Signal(str)

    def __init__(self, config: ConfigManager, bus: EventBus, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.config = config
        self.bus = bus
        self.tts = TTSEngine()
        self.stt = STTEngine(
            engine=str(config.get("voice", "stt_engine", "auto")),
            whisper_model=str(config.get("voice", "whisper_model", "base")),
            device=str(config.get("voice", "whisper_device", "cpu")),
        )
        self.wake_detector = WakeWordDetector(
            wake_word=str(config.get("identity", "wake_word", "Hey Pixels")),
            sensitivity=float(config.get("voice", "wake_sensitivity", 0.72)),
        )

        self._shutdown = threading.Event()
        self._cancel_wake = threading.Event()
        self._cancel_ptt = threading.Event()
        self._mic_lock = threading.Lock()
        self._wake_thread: Optional[threading.Thread] = None
        self._ptt_active = False
        self._muted = bool(config.get("voice", "mic_muted", False))
        self._last_wake_error = ""

        self.bus.config_updated.connect(self._sync_config)

    def _sync_config(self, section: str) -> None:
        if section in ("voice", "identity", "all"):
            self.wake_detector.set_wake_word(str(self.config.get("identity", "wake_word", "Hey Pixels")))
            self.wake_detector.set_sensitivity(float(self.config.get("voice", "wake_sensitivity", 0.72)))
            self.stt.configure(
                engine=str(self.config.get("voice", "stt_engine", "auto")),
                whisper_model=str(self.config.get("voice", "whisper_model", "base")),
                device=str(self.config.get("voice", "whisper_device", "cpu")),
            )
            self._muted = bool(self.config.get("voice", "mic_muted", False))
            self.bus.mic_state_changed.emit(self.is_listening, self._muted)

    @property
    def muted(self) -> bool:
        return self._muted

    @property
    def is_listening(self) -> bool:
        return self._ptt_active or (self._wake_thread is not None and self._wake_thread.is_alive())

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        self.config.set("voice", "mic_muted", self._muted)
        if self._muted:
            self._cancel_wake.set()
            self._cancel_ptt.set()
            self.tts.stop()
            self.status_changed.emit("Microphone muted")
        else:
            self._cancel_wake.clear()
            self._cancel_ptt.clear()
            self.status_changed.emit("Microphone active")
        self.bus.mic_state_changed.emit(self.is_listening, self._muted)

    def toggle_mute(self) -> bool:
        self.set_muted(not self._muted)
        return self._muted

    def start_wake_loop(self) -> None:
        if self._wake_thread is not None and self._wake_thread.is_alive():
            return
        if not bool(self.config.get("voice", "enabled", True)):
            return
        if not bool(self.config.get("voice", "wake_word_enabled", True)):
            return
        self._shutdown.clear()
        self._cancel_wake.clear()
        # Pre-load local Faster-Whisper model in background so first utterance doesn't stall
        self.stt.preload()
        self._wake_thread = threading.Thread(target=self._wake_loop, daemon=True, name="PixelsWakeLoop")
        self._wake_thread.start()
        self.bus.mic_state_changed.emit(True, self._muted)

    def stop_wake_loop(self) -> None:
        self._shutdown.set()
        self._cancel_wake.set()
        self._cancel_ptt.set()
        self.tts.stop()
        self.bus.mic_state_changed.emit(False, self._muted)

    def trigger_push_to_talk(self) -> None:
        """Capture one spoken command immediately without colliding with the wake loop."""
        if self._muted:
            self.error_occurred.emit("Microphone is muted. Unmute to speak.")
            return
        if self._ptt_active:
            self._cancel_ptt.set()
            return
        self.tts.stop()
        self._cancel_ptt.clear()
        self._cancel_wake.set()  # Ask background wake loop to yield the microphone immediately
        self._ptt_active = True
        self.bus.state_changed.emit("listening")
        self.bus.mic_state_changed.emit(True, self._muted)
        dev = self.config.get("voice", "input_device", None)
        _idx, dev_name = resolve_best_input_device(dev if isinstance(dev, int) else None)
        self.status_changed.emit(f"Listening on {dev_name}…")

        threading.Thread(target=self._run_ptt_once, daemon=True, name="PixelsPTT").start()

    def _build_prompt_hint(self) -> str:
        wake = str(self.config.get("identity", "wake_word", "Hey Pixels"))
        name = str(self.config.get("identity", "name", "Pixels"))
        return (
            f"{wake}. {name}. Hey {name}. "
            "Open VS Code, Chrome, Notepad, Spotify, Discord, Calculator, "
            "CPU, RAM, battery, volume, screenshot, lock computer."
        )

    def _run_ptt_once(self) -> None:
        try:
            dev = self.config.get("voice", "input_device", None)
            dev_idx = dev if isinstance(dev, int) else None
            threshold = float(self.config.get("voice", "silence_threshold", 0.008))

            # Wait briefly for wake loop to release the microphone stream
            acquired = self._mic_lock.acquire(timeout=3.0)
            if not acquired:
                self.error_occurred.emit("Microphone is currently busy. Please try again.")
                self.bus.state_changed.emit("idle")
                return
            try:
                cap = record_utterance_detailed(
                    silence_threshold=threshold,
                    silence_duration_s=float(self.config.get("voice", "silence_duration_s", 1.2)),
                    max_record_s=float(self.config.get("voice", "max_record_s", 12.0)),
                    wait_for_speech_s=6.0,
                    device=dev_idx,
                    stop_event=self._cancel_ptt,
                )
            finally:
                self._mic_lock.release()

            if cap.error:
                self.error_occurred.emit(cap.error)
                self.bus.state_changed.emit("idle")
                return
            if cap.samples is None:
                self.status_changed.emit(
                    f"No speech detected on {cap.device_name} "
                    f"(peak {cap.peak_rms:.4f} < threshold {threshold:.3f}). "
                    "Check Settings → Voice & Audio."
                )
                self.bus.state_changed.emit("idle")
                return

            self.bus.state_changed.emit("thinking")
            self.status_changed.emit(f"Transcribing with {self.stt.active_backend()}…")
            lang = str(self.config.get("identity", "language", "en"))
            ok, text, err = self.stt.transcribe(cap.samples, language=lang, prompt_hint=self._build_prompt_hint())
            if not ok:
                self.error_occurred.emit(err)
                self.bus.state_changed.emit("idle")
                return
            if not text:
                self.status_changed.emit("Heard audio, but couldn't transcribe words. Try speaking closer or louder.")
                self.bus.state_changed.emit("idle")
                return
            self.command_captured.emit("ptt", text)
        finally:
            self._ptt_active = False
            self._cancel_wake.clear()
            self.bus.mic_state_changed.emit(self.is_listening, self._muted)

    def _log_voice(self, line: str) -> None:
        try:
            LOGS_DIR.mkdir(parents=True, exist_ok=True)
            log_file = LOGS_DIR / "voice_debug.log"
            ts = datetime.now().strftime("%H:%M:%S")
            with log_file.open("a", encoding="utf-8") as fh:
                fh.write(f"[{ts}] {line}\n")
        except Exception:
            pass

    def _wake_loop(self) -> None:
        self._log_voice(f'Wake loop started (wake="{self.wake_detector.wake_word}", strictness={self.wake_detector.sensitivity})')
        while not self._shutdown.is_set():
            if (
                self._muted
                or self._ptt_active
                or self.tts.is_speaking
                or not bool(self.config.get("voice", "wake_word_enabled", True))
                or not bool(self.config.get("voice", "enabled", True))
            ):
                self._shutdown.wait(0.25)
                continue

            if self.stt.active_backend() == "unavailable":
                self._shutdown.wait(2.0)
                continue

            dev = self.config.get("voice", "input_device", None)
            dev_idx = dev if isinstance(dev, int) else None
            threshold = float(self.config.get("voice", "silence_threshold", 0.008))

            if not self._mic_lock.acquire(timeout=0.3):
                continue
            try:
                if self._ptt_active or self._muted or self._shutdown.is_set():
                    continue
                self._cancel_wake.clear()
                cap = record_utterance_detailed(
                    silence_threshold=threshold,
                    silence_duration_s=0.65,
                    max_record_s=3.8,
                    wait_for_speech_s=2.5,
                    device=dev_idx,
                    stop_event=self._cancel_wake,
                    adaptive=True,
                )
            finally:
                self._mic_lock.release()

            if cap.error:
                if cap.error != self._last_wake_error:
                    self._last_wake_error = cap.error
                    self.error_occurred.emit(cap.error)
                self._shutdown.wait(1.5)
                continue
            self._last_wake_error = ""

            if cap.samples is None or self._muted or self._ptt_active or self._shutdown.is_set():
                continue
            # Ignore very faint ambient blips that trigger Whisper hallucinations ("Thank you", "Mm-hmm")
            if cap.peak_rms < max(threshold * 2.0, 0.035) or len(cap.samples) < 6400:
                continue

            lang = str(self.config.get("identity", "language", "en"))
            ok, text, err = self.stt.transcribe(cap.samples, language=lang, prompt_hint=self._build_prompt_hint())
            if not ok:
                self.status_changed.emit(err)
                continue
            if not text:
                continue

            matched, remainder = self.wake_detector.match(text)
            self._log_voice(f'heard={text!r} peak={cap.peak_rms:.4f} dur={len(cap.samples)/16000:.1f}s matched={matched} rem={remainder!r}')
            if not matched:
                wake = self.wake_detector.wake_word
                self.status_changed.emit(f'Heard "{text[:48]}" — waiting for "{wake}"')
                continue

            self.tts.stop()
            if remainder:
                self.command_captured.emit("wake", remainder)
            else:
                user_name = str(self.config.get("identity", "user_name", "")).strip()
                greeting = f"Hey {user_name}! What can I do for you?" if user_name else "Hey there! What can I do for you?"
                self.bus.bubble_requested.emit(greeting, 4500)
                self.speak(greeting)
                # Wait for Pixels to finish speaking the greeting before listening (avoid self-trigger)
                self._shutdown.wait(0.25)
                waited_tts = 0.0
                while self.tts.is_speaking and waited_tts < 5.0 and not self._shutdown.is_set() and not self._muted:
                    self._shutdown.wait(0.1)
                    waited_tts += 0.1
                if self._shutdown.is_set() or self._muted:
                    continue
                # Follow-up listen window
                self.bus.state_changed.emit("listening")
                self.status_changed.emit("Listening for your command…")
                if not self._mic_lock.acquire(timeout=1.5):
                    continue
                try:
                    cmd_cap = record_utterance_detailed(
                        silence_threshold=threshold,
                        silence_duration_s=float(self.config.get("voice", "silence_duration_s", 0.85)),
                        max_record_s=float(self.config.get("voice", "max_record_s", 12.0)),
                        wait_for_speech_s=6.0,
                        device=dev_idx,
                        stop_event=self._cancel_wake,
                    )
                finally:
                    self._mic_lock.release()
                if cmd_cap.samples is not None and not self._shutdown.is_set() and not self._muted:
                    ok2, cmd_text, _err2 = self.stt.transcribe(cmd_cap.samples, language=lang, prompt_hint=self._build_prompt_hint())
                    if ok2 and cmd_text:
                        self.command_captured.emit("wake", cmd_text)
                    else:
                        self.bus.state_changed.emit("idle")
                else:
                    self.bus.state_changed.emit("idle")

    def speak(self, text: str) -> None:
        engine = str(self.config.get("voice", "tts_engine", "edge_tts"))
        voice = str(self.config.get("voice", "tts_voice", "en-US-AriaNeural"))
        rate = float(self.config.get("voice", "tts_rate", 1.0))
        volume = float(self.config.get("voice", "tts_volume", 0.9))

        self.tts.speak(
            text=text,
            engine=engine,
            voice=voice,
            rate=rate,
            volume=volume,
            on_start=lambda: self.bus.state_changed.emit("talking"),
            on_done=lambda: self.bus.state_changed.emit("idle"),
        )

    def interrupt_speech(self) -> None:
        self.tts.stop()
        self.bus.state_changed.emit("idle")
