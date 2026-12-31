"""Microphone device listing, smart real-mic selection, and RMS VAD audio capture."""

from __future__ import annotations

import io
import threading
import wave
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

SAMPLE_RATE = 16000
CHANNELS = 1

_VIRTUAL_MIC_KEYWORDS = (
    "oculus",
    "meta virtual",
    "meta quest",
    "steam streaming",
    "vb-audio",
    "vb-cable",
    "voicemeeter",
    "stereo mix",
    "wave out",
    "what u hear",
    "sound mapper",
    "primary sound capture",
    "virtual",
    "droidcam",
)


@dataclass
class CaptureResult:
    samples: Optional[np.ndarray] = None
    error: str = ""
    peak_rms: float = 0.0
    device_index: Optional[int] = None
    device_name: str = ""
    speech_detected: bool = False


def is_virtual_input_name(name: str) -> bool:
    low = name.lower()
    return any(kw in low for kw in _VIRTUAL_MIC_KEYWORDS)


def list_input_devices(dedupe_mme_first: bool = True) -> List[Dict[str, object]]:
    """Return available audio input devices via sounddevice (preferring MME/DirectSound)."""
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        hostapis = [str(h.get("name", "")) for h in sd.query_hostapis()]
        out: List[Dict[str, object]] = []
        seen_names = set()
        for idx, dev in enumerate(devices):
            if int(dev.get("max_input_channels", 0)) <= 0:
                continue
            name = str(dev.get("name", f"Input {idx}"))
            h_idx = int(dev.get("hostapi", 0))
            h_name = hostapis[h_idx] if 0 <= h_idx < len(hostapis) else ""
            norm_key = name.strip().lower()[:24]
            if dedupe_mme_first and norm_key in seen_names:
                continue
            seen_names.add(norm_key)
            out.append({
                "index": idx,
                "name": name,
                "hostapi": h_name,
                "sample_rate": int(dev.get("default_samplerate", SAMPLE_RATE) or SAMPLE_RATE),
                "is_virtual": is_virtual_input_name(name),
            })
        return out
    except Exception:
        return []


def resolve_best_input_device(preferred_device: Optional[int] = None) -> Tuple[Optional[int], str]:
    """Return (device_index, device_name). Skips virtual mics when Auto is selected."""
    try:
        import sounddevice as sd

        devices = sd.query_devices()
        if preferred_device is not None and 0 <= preferred_device < len(devices):
            dev = devices[preferred_device]
            if int(dev.get("max_input_channels", 0)) > 0:
                return preferred_device, str(dev.get("name", f"Input {preferred_device}"))

        # Check Windows default input device
        default_in = None
        try:
            d_pair = sd.default.device
            if isinstance(d_pair, (list, tuple)) and len(d_pair) >= 1 and d_pair[0] is not None and int(d_pair[0]) >= 0:
                default_in = int(d_pair[0])
        except Exception:
            default_in = None

        if default_in is not None and default_in < len(devices):
            d_name = str(devices[default_in].get("name", ""))
            if int(devices[default_in].get("max_input_channels", 0)) > 0 and not is_virtual_input_name(d_name):
                return default_in, d_name

        # Prefer a real physical microphone (skip Oculus Virtual, VB-Cable, Sound Mapper, etc.)
        real_candidates: List[Tuple[int, str]] = []
        for idx, dev in enumerate(devices):
            if int(dev.get("max_input_channels", 0)) <= 0:
                continue
            name = str(dev.get("name", ""))
            if not is_virtual_input_name(name):
                # Prefer MME (hostapi 0) for widest sample-rate compatibility on Windows
                real_candidates.append((idx, name))
        if real_candidates:
            return real_candidates[0]

        if default_in is not None and default_in < len(devices):
            return default_in, str(devices[default_in].get("name", "Default Microphone"))
        return None, "System Default"
    except Exception:
        return preferred_device, "System Default"


def _resample_to_16k(samples: np.ndarray, orig_sr: int) -> np.ndarray:
    if orig_sr == SAMPLE_RATE or len(samples) == 0:
        return samples.astype(np.float32, copy=False)
    arr = samples.astype(np.float32, copy=False)
    # Apply lightweight low-pass box filter before downsampling to avoid aliasing for Whisper
    if orig_sr > SAMPLE_RATE:
        win = max(2, int(round(orig_sr / float(SAMPLE_RATE))))
        kernel = np.ones(win, dtype=np.float32) / float(win)
        arr = np.convolve(arr, kernel, mode="same")
    ratio = SAMPLE_RATE / float(orig_sr)
    out_len = max(1, int(round(len(arr) * ratio)))
    x_old = np.linspace(0.0, 1.0, num=len(arr), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=out_len, endpoint=False)
    return np.interp(x_new, x_old, arr).astype(np.float32)


def test_microphone_level(duration_s: float = 1.5, device: Optional[int] = None) -> Dict[str, object]:
    """Record briefly and report real RMS/peak levels for mic troubleshooting."""
    import sounddevice as sd

    dev_idx, dev_name = resolve_best_input_device(device)
    try:
        sr = SAMPLE_RATE
        try:
            data = sd.rec(int(sr * duration_s), samplerate=sr, channels=CHANNELS, dtype="float32", device=dev_idx)
            sd.wait()
        except Exception:
            info = sd.query_devices(dev_idx if dev_idx is not None else "input")
            sr = int(info.get("default_samplerate", 44100))
            data = sd.rec(int(sr * duration_s), samplerate=sr, channels=CHANNELS, dtype="float32", device=dev_idx)
            sd.wait()
        mono = data[:, 0]
        rms = float(np.sqrt(np.mean(np.square(mono)) + 1e-12))
        peak = float(np.max(np.abs(mono)))
        return {
            "ok": True,
            "device_index": dev_idx,
            "device_name": dev_name,
            "sample_rate": sr,
            "rms": rms,
            "peak": peak,
            "is_virtual": is_virtual_input_name(dev_name),
        }
    except Exception as exc:
        return {"ok": False, "device_name": dev_name, "error": str(exc)}


def pcm_to_wav_bytes(samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Convert float32 [-1, 1] or int16 numpy audio samples into WAV bytes."""
    if samples.dtype != np.int16:
        clipped = np.clip(samples, -1.0, 1.0)
        int16_data = (clipped * 32767.0).astype(np.int16)
    else:
        int16_data = samples
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(int16_data.tobytes())
    return buf.getvalue()


def _open_stream(sd, dev_idx: Optional[int]) -> Tuple[object, int]:
    """Prefer the device's native sample rate (cleaner/louder on Intel Smart Sound MME), else 16kHz."""
    native_sr = SAMPLE_RATE
    try:
        dev_info = sd.query_devices(dev_idx if dev_idx is not None else "input")
        native_sr = int(dev_info.get("default_samplerate", SAMPLE_RATE) or SAMPLE_RATE)
    except Exception:
        native_sr = SAMPLE_RATE

    for sr in (native_sr, SAMPLE_RATE):
        try:
            stream = sd.InputStream(
                samplerate=sr,
                channels=CHANNELS,
                dtype="float32",
                blocksize=max(256, int(sr * 0.1)),
                device=dev_idx,
            )
            return stream, sr
        except Exception:
            continue
    # Final fallback: raise from native_sr so caller surfaces the real error
    stream = sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="float32",
        blocksize=int(SAMPLE_RATE * 0.1),
        device=dev_idx,
    )
    return stream, SAMPLE_RATE


def record_utterance_detailed(
    silence_threshold: float = 0.008,
    silence_duration_s: float = 0.85,
    max_record_s: float = 10.0,
    wait_for_speech_s: float = 5.0,
    device: Optional[int] = None,
    stop_event: Optional[threading.Event] = None,
    adaptive: bool = False,
) -> CaptureResult:
    """Capture one spoken utterance via RMS VAD (with optional adaptive noise floor)."""
    try:
        import sounddevice as sd
    except Exception as exc:
        return CaptureResult(error=f"sounddevice unavailable: {exc}")

    dev_idx, dev_name = resolve_best_input_device(device)
    chunk_duration = 0.1
    pre_roll: List[np.ndarray] = []
    recorded: List[np.ndarray] = []
    speech_started = False
    silent_chunks = 0
    waited_chunks = 0
    peak_rms = 0.0
    used_sr = SAMPLE_RATE
    # Track ambient room noise so constant fans/TV don't stall wake-word capture
    noise_floor: Optional[float] = None
    warm_chunks = 0

    max_wait_chunks = max(1, int(wait_for_speech_s / chunk_duration))
    max_speech_chunks = max(5, int(max_record_s / chunk_duration))
    max_silence_chunks = max(3, int(silence_duration_s / chunk_duration))

    try:
        stream, used_sr = _open_stream(sd, dev_idx)
        chunk_samples = max(256, int(used_sr * chunk_duration))
        with stream:
            while True:
                if stop_event is not None and stop_event.is_set():
                    return CaptureResult(peak_rms=peak_rms, device_index=dev_idx, device_name=dev_name)
                data, _overflow = stream.read(chunk_samples)
                mono = data[:, 0].copy()
                rms = float(np.sqrt(np.mean(np.square(mono)) + 1e-12))
                if rms > peak_rms:
                    peak_rms = rms

                if adaptive and not speech_started:
                    if noise_floor is None:
                        noise_floor = rms
                    elif rms < noise_floor * 2.0:
                        noise_floor = noise_floor * 0.8 + rms * 0.2
                    start_thr = max(silence_threshold, (noise_floor or 0.0) * 1.9 + 0.003)
                    stop_thr = max(silence_threshold * 0.8, (noise_floor or 0.0) * 1.35 + 0.002)
                else:
                    start_thr = silence_threshold
                    stop_thr = max(silence_threshold * 0.75, ((noise_floor or 0.0) * 1.35 + 0.002) if adaptive else 0.0)

                if not speech_started:
                    pre_roll.append(mono)
                    if len(pre_roll) > 5:
                        pre_roll.pop(0)
                    warm_chunks += 1
                    # Give adaptive noise floor 3 chunks (0.3s) to settle before triggering
                    if adaptive and warm_chunks < 3:
                        continue
                    if rms >= start_thr:
                        speech_started = True
                        recorded.extend(pre_roll)
                        silent_chunks = 0
                    else:
                        waited_chunks += 1
                        if waited_chunks >= max_wait_chunks:
                            return CaptureResult(
                                samples=None,
                                peak_rms=peak_rms,
                                device_index=dev_idx,
                                device_name=dev_name,
                                speech_detected=False,
                            )
                else:
                    recorded.append(mono)
                    if rms < stop_thr:
                        silent_chunks += 1
                        if silent_chunks >= max_silence_chunks:
                            break
                    else:
                        silent_chunks = 0
                    if len(recorded) >= max_speech_chunks:
                        break
    except Exception as exc:
        return CaptureResult(
            error=f"Microphone error ({dev_name}): {exc}",
            peak_rms=peak_rms,
            device_index=dev_idx,
            device_name=dev_name,
        )

    if not recorded:
        return CaptureResult(peak_rms=peak_rms, device_index=dev_idx, device_name=dev_name)

    full = np.concatenate(recorded).astype(np.float32)
    full = _resample_to_16k(full, used_sr)
    return CaptureResult(
        samples=full,
        peak_rms=peak_rms,
        device_index=dev_idx,
        device_name=dev_name,
        speech_detected=True,
    )


def record_utterance(
    silence_threshold: float = 0.008,
    silence_duration_s: float = 1.2,
    max_record_s: float = 10.0,
    wait_for_speech_s: float = 5.0,
    device: Optional[int] = None,
    stop_event: Optional[threading.Event] = None,
) -> Optional[np.ndarray]:
    """Convenience wrapper returning mono 16kHz float32 samples or None."""
    return record_utterance_detailed(
        silence_threshold=silence_threshold,
        silence_duration_s=silence_duration_s,
        max_record_s=max_record_s,
        wait_for_speech_s=wait_for_speech_s,
        device=device,
        stop_event=stop_event,
    ).samples
