"""Speech-to-text engine supporting Faster-Whisper (local) and SpeechRecognition."""

from __future__ import annotations

import io
import os
import threading
from typing import Optional, Tuple

import numpy as np

from pixels.voice.audio_capture import SAMPLE_RATE, pcm_to_wav_bytes


def check_stt_backends() -> dict:
    """Inspect installed STT engines without importing heavy models."""
    status = {"faster_whisper": False, "speech_recognition": False, "sounddevice": False}
    for mod in ("faster_whisper", "speech_recognition", "sounddevice"):
        try:
            __import__(mod)
            status[mod] = True
        except Exception:
            status[mod] = False
    return status


def _normalize_audio_gain(audio: np.ndarray) -> np.ndarray:
    """Boost quiet laptop-mic recordings gently without clipping loud speech."""
    arr = audio.astype(np.float32, copy=True)
    if arr.size == 0:
        return arr
    # Remove DC offset
    arr -= float(np.mean(arr))
    peak = float(np.max(np.abs(arr)))
    if 0.002 < peak < 0.5:
        gain = min(12.0, 0.7 / peak)
        arr = np.clip(arr * gain, -1.0, 1.0)
    return arr


class STTEngine:
    """Transcribes 16kHz mono float32 audio using Faster-Whisper or SpeechRecognition."""

    def __init__(self, engine: str = "auto", whisper_model: str = "base", device: str = "cpu") -> None:
        self.engine = engine
        self.whisper_model_name = whisper_model
        self.device = device
        self._whisper_model = None
        self._lock = threading.Lock()

    def configure(self, engine: str, whisper_model: str = "base", device: str = "cpu") -> None:
        with self._lock:
            if whisper_model != self.whisper_model_name or device != self.device:
                self._whisper_model = None
            self.engine = engine
            self.whisper_model_name = whisper_model
            self.device = device

    def active_backend(self) -> str:
        backends = check_stt_backends()
        if self.engine == "faster_whisper":
            return "faster_whisper" if backends["faster_whisper"] else "unavailable"
        if self.engine == "speech_recognition":
            return "speech_recognition" if backends["speech_recognition"] else "unavailable"
        if backends["faster_whisper"]:
            return "faster_whisper"
        if backends["speech_recognition"]:
            return "speech_recognition"
        return "unavailable"

    def transcribe(self, audio: np.ndarray, language: str = "en", prompt_hint: str = "") -> Tuple[bool, str, str]:
        """Return (ok, transcript_text, error_message)."""
        norm_audio = _normalize_audio_gain(audio)
        backend = self.active_backend()
        if backend == "faster_whisper":
            ok, text, err = self._transcribe_whisper(norm_audio, language, prompt_hint=prompt_hint)
            if ok:
                return ok, text, err
            # Graceful fallback to SpeechRecognition when engine is 'auto'
            if self.engine == "auto" and check_stt_backends().get("speech_recognition"):
                ok2, text2, err2 = self._transcribe_sr(norm_audio, language)
                if ok2:
                    return ok2, text2, ""
                return False, "", f"{err} | Fallback: {err2}"
            return ok, text, err
        if backend == "speech_recognition":
            return self._transcribe_sr(norm_audio, language)
        return False, "", "No STT backend installed. Install `faster-whisper` or `SpeechRecognition`."

    def preload(self) -> None:
        """Warm up the Faster-Whisper model in the background so the first command is fast."""
        if self.active_backend() != "faster_whisper":
            return

        def _warm() -> None:
            try:
                self._get_whisper_model()
            except Exception:
                pass

        threading.Thread(target=_warm, daemon=True, name="PixelsWhisperWarmup").start()

    def _get_whisper_model(self):
        with self._lock:
            if self._whisper_model is None:
                from faster_whisper import WhisperModel  # type: ignore[import-not-found]

                compute = "int8" if self.device == "cpu" else "float16"
                threads = max(2, min(8, os.cpu_count() or 4))
                self._whisper_model = WhisperModel(
                    self.whisper_model_name,
                    device=self.device,
                    compute_type=compute,
                    cpu_threads=threads,
                )
            return self._whisper_model

    def _transcribe_whisper(self, audio: np.ndarray, language: str, prompt_hint: str = "") -> Tuple[bool, str, str]:
        try:
            model = self._get_whisper_model()
            lang = language.split("-")[0].strip() if language else None
            # Keep vad_filter=False because Silero VAD often drops short wake words ("Hey Pixels")
            # beam_size=1 + without_timestamps=True + condition_on_previous_text=False is ~2x faster on CPU
            kwargs = {
                "language": lang or None,
                "beam_size": 1,
                "best_of": 1,
                "vad_filter": False,
                "without_timestamps": True,
                "condition_on_previous_text": False,
                "no_speech_threshold": 0.7,
            }
            if prompt_hint.strip():
                # Bias Whisper's decoder toward the assistant's name, wake word & command vocabulary
                kwargs["initial_prompt"] = prompt_hint.strip()[:220]
            segments, _info = model.transcribe(audio, **kwargs)
            text = " ".join(seg.text.strip() for seg in segments).strip()
            return True, text, ""
        except Exception as exc:
            return False, "", f"Faster-Whisper error: {exc}"

    def _transcribe_sr(self, audio: np.ndarray, language: str) -> Tuple[bool, str, str]:
        try:
            import speech_recognition as sr

            wav_bytes = pcm_to_wav_bytes(audio, SAMPLE_RATE)
            recognizer = sr.Recognizer()
            with sr.AudioFile(io.BytesIO(wav_bytes)) as src:
                audio_data = recognizer.record(src)
            lang = language if "-" in language else f"{language}-US" if language == "en" else language
            text = recognizer.recognize_google(audio_data, language=lang)
            return True, text.strip(), ""
        except Exception as exc:
            msg = type(exc).__name__
            if msg == "UnknownValueError":
                return True, "", ""
            return False, "", f"Speech recognition error: {exc}"
