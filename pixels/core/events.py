"""Central Qt event bus and persistent JSONL action history logger."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QObject, Signal

from pixels.core.constants import ACTION_HISTORY_FILE


class EventBus(QObject):
    """Cross-module Qt signals synchronizing companion, chat, voice, and settings."""

    state_changed = Signal(str)               # idle | walking | talking | thinking | listening | sleeping
    bubble_requested = Signal(str, int)       # message, duration_ms (0 = default)
    config_updated = Signal(str)              # section name or "all"
    character_changed = Signal(str)           # character_id
    emergency_stop_changed = Signal(bool)     # active
    action_logged = Signal(dict)              # history entry
    mic_state_changed = Signal(bool, bool)    # listening, muted
    transcript_received = Signal(str, str)    # source ("wake"|"ptt"|"manual"), text
    assistant_reply_ready = Signal(str)       # text


class ActionHistoryLogger:
    """Append-only JSONL logger recording every automation request and outcome."""

    def __init__(self, log_path: Optional[Path] = None) -> None:
        self.path = log_path or ACTION_HISTORY_FILE
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def log(
        self,
        action: str,
        params: Dict[str, Any],
        status: str,
        result_summary: str,
        risk_level: str = "safe",
        confirmed: bool = False,
    ) -> Dict[str, Any]:
        entry: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "action": action,
            "params": self._sanitize_for_log(params),
            "status": status,
            "risk_level": risk_level,
            "confirmed": confirmed,
            "summary": result_summary[:400],
        }
        with self._lock:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    @staticmethod
    def _sanitize_for_log(params: Dict[str, Any]) -> Dict[str, Any]:
        redacted_keys = {"api_key", "key", "token", "password", "secret"}
        out: Dict[str, Any] = {}
        for k, v in params.items():
            if any(rk in k.lower() for rk in redacted_keys):
                out[k] = "***REDACTED***"
            elif isinstance(v, str) and len(v) > 200:
                out[k] = v[:200] + "…"
            else:
                out[k] = v
        return out

    def recent(self, limit: int = 100) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        with self._lock:
            lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
        entries: List[Dict[str, Any]] = []
        for line in reversed(lines[-limit:]):
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    entries.append(obj)
            except Exception:
                continue
        return entries

    def clear(self) -> None:
        with self._lock:
            if self.path.exists():
                self.path.unlink()
