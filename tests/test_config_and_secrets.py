"""Tests for JSON config persistence, presets, secrets vault, and audit log redaction."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pixels.core.config import ConfigManager, suggest_wake_word
from pixels.core.events import ActionHistoryLogger
from pixels.core.secrets_store import SecretsStore


def test_config_roundtrip_and_presets(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg = ConfigManager(cfg_path)
    assert cfg.get("identity", "name") == "Pixels"
    assert cfg.get("identity", "wake_word") == "Hey Pixels"

    cfg.set("identity", "name", "Nova")
    cfg.set("identity", "wake_word", suggest_wake_word("Nova"))
    assert suggest_wake_word("Orion") == "Hey Orion"
    assert suggest_wake_word("Pixie") == "Hey Pixie"

    reloaded = ConfigManager(cfg_path)
    assert reloaded.get("identity", "name") == "Nova"
    assert reloaded.get("identity", "wake_word") == "Hey Nova"

    presets_dir = tmp_path / "presets"
    saved = cfg.save_preset("Cyber Bot", {"character_id": "tiny_robot", "color_tint": "#38BDF8"}, presets_dir)
    assert saved.exists()
    presets = cfg.list_presets(presets_dir)
    assert len(presets) == 1
    assert presets[0]["preset_name"] == "Cyber Bot"
    assert cfg.delete_preset(saved) is True
    assert cfg.list_presets(presets_dir) == []


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI test is Windows-only")
def test_dpapi_secrets_vault(tmp_path: Path) -> None:
    vault = tmp_path / "secrets.dpapi"
    store = SecretsStore(vault_path=vault)
    store._keyring = None  # Explicitly exercise DPAPI backend

    assert store.set_secret("openai_api_key", "sk-test-secret-123456") is True
    assert store.get_secret("openai_api_key") == "sk-test-secret-123456"
    assert store.mask_status("openai_api_key") == "••••••3456"

    # Vault file on disk must not contain plaintext key
    raw = vault.read_text(encoding="utf-8")
    assert "sk-test-secret-123456" not in raw

    # Clear secret
    store.set_secret("openai_api_key", "")
    assert store.get_secret("openai_api_key") == ""
    assert store.mask_status("openai_api_key") == "Not configured"


def test_action_history_redacts_secrets(tmp_path: Path) -> None:
    logger = ActionHistoryLogger(tmp_path / "audit.jsonl")
    logger.log("test_op", {"api_key": "super-secret", "normal": "ok"}, "ok", "done")
    recent = logger.recent(5)
    assert len(recent) == 1
    assert recent[0]["params"]["api_key"] == "***REDACTED***"
    assert recent[0]["params"]["normal"] == "ok"
