"""Customizable wake-word detector with fuzzy matching and command extraction."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Tuple


def _normalize_text(text: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _phonetic_key(text: str) -> str:
    """Lightweight phonetic normalizer so 'pixel', 'pixle', 'picksel', 'pixels' align cleanly."""
    s = _normalize_text(text)
    s = s.replace("ph", "f").replace("ck", "k").replace("qu", "kw").replace("x", "ks")
    s = s.replace("c", "k").replace("z", "s").replace("y", "i")
    # Collapse repeated letters and strip trailing plural 's' on longer words
    s = re.sub(r"(.)\1+", r"\1", s)
    tokens = []
    for tok in s.split():
        if len(tok) > 4 and tok.endswith("s"):
            tok = tok[:-1]
        tokens.append(tok)
    return " ".join(tokens)


class WakeWordDetector:
    """Detects configurable wake phrases like 'Hey Pixels', 'Hey Nova', etc."""

    def __init__(self, wake_word: str = "Hey Pixels", sensitivity: float = 0.72) -> None:
        self.wake_word = wake_word.strip() or "Hey Pixels"
        self.sensitivity = max(0.5, min(0.95, float(sensitivity)))

    def set_wake_word(self, wake_word: str) -> None:
        self.wake_word = wake_word.strip() or "Hey Pixels"

    def set_sensitivity(self, sensitivity: float) -> None:
        self.sensitivity = max(0.5, min(0.95, float(sensitivity)))

    def match(self, transcript: str) -> Tuple[bool, str]:
        """Check if transcript starts with or contains the wake phrase.

        Returns (matched, trailing_command).
        Example:
            "Hey Pixels, open Visual Studio Code" -> (True, "open Visual Studio Code")
            "Hey Pixels!" -> (True, "")
        """
        raw = transcript.strip()
        if not raw:
            return False, ""

        norm_target = _normalize_text(self.wake_word)
        target_tokens = norm_target.split()
        if not target_tokens:
            return False, ""

        # Split raw text preserving trailing words nicely
        word_matches = list(re.finditer(r"[\w']+", raw))
        norm_tokens = [_normalize_text(m.group(0)) for m in word_matches]
        t_len = len(target_tokens)
        if len(norm_tokens) < t_len:
            return False, ""

        # First check exact substring window at start or anywhere
        best_ratio = 0.0
        best_end_idx = -1

        max_start = min(len(norm_tokens) - t_len + 1, 8)
        target_phon = _phonetic_key(norm_target)
        target_name_phon = _phonetic_key(" ".join(target_tokens[1:])) if len(target_tokens) > 1 else target_phon
        for i in range(max_start):
            window = " ".join(norm_tokens[i : i + t_len])
            if window == norm_target:
                best_ratio = 1.0
                best_end_idx = i + t_len - 1
                break
            ratio = SequenceMatcher(None, window, norm_target).ratio()
            # Phonetic match across whole phrase (catches "hey picksel", "hey pixle", "hey pixels")
            win_phon = _phonetic_key(window)
            phon_ratio = SequenceMatcher(None, win_phon, target_phon).ratio()
            ratio = max(ratio, phon_ratio)
            # Also boost slight greeting/accent variants ("hey"/"hi"/"ok"/"ay"/"right")
            if target_tokens[0] in ("hey", "hi", "ok", "okay") and norm_tokens[i] in ("hey", "hi", "ok", "okay", "ay", "hay", "a"):
                win_name_phon = _phonetic_key(" ".join(norm_tokens[i + 1 : i + t_len]))
                name_ratio = max(
                    SequenceMatcher(
                        None,
                        " ".join(norm_tokens[i + 1 : i + t_len]),
                        " ".join(target_tokens[1:]),
                    ).ratio(),
                    SequenceMatcher(None, win_name_phon, target_name_phon).ratio(),
                )
                ratio = max(ratio, (0.35 + 0.65 * name_ratio))
            if ratio > best_ratio:
                best_ratio = ratio
                best_end_idx = i + t_len - 1

        if best_ratio >= self.sensitivity and best_end_idx >= 0:
            char_end = word_matches[best_end_idx].end()
            remainder = raw[char_end:].lstrip(" ,.!?:;-—").strip()
            return True, remainder

        return False, ""
