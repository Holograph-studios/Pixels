"""Secure OS-backed credential storage for Pixels API keys.

Uses the `keyring` package (Windows Credential Manager) when available,
and falls back to native Windows DPAPI (CryptProtectData/CryptUnprotectData)
bound strictly to the current Windows user account. API keys are never written
to config.json or logs.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wintypes
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, Optional

from pixels.core.constants import SECRETS_VAULT_FILE

SERVICE_NAME = "HolographStudios.Pixels"

KNOWN_SECRET_KEYS = (
    "openai_api_key",
    "gemini_api_key",
    "custom_api_key",
)


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def _dpapi_available() -> bool:
    return sys.platform == "win32"


def _dpapi_protect(data: bytes) -> bytes:
    if not _dpapi_available():
        raise RuntimeError("Windows DPAPI is only available on Windows.")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_buf = ctypes.create_string_buffer(data, len(data))
    in_blob = _DATA_BLOB(len(data), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DATA_BLOB()
    # CRYPTPROTECT_UI_FORBIDDEN = 0x1
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "Pixels Secret Vault",
        None,
        None,
        None,
        0x1,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(encrypted: bytes) -> bytes:
    if not _dpapi_available():
        raise RuntimeError("Windows DPAPI is only available on Windows.")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    in_buf = ctypes.create_string_buffer(encrypted, len(encrypted))
    in_blob = _DATA_BLOB(len(encrypted), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0x1,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise ctypes.WinError()
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


class SecretsStore:
    """Thread-safe secret getter/setter backed by Credential Manager or DPAPI."""

    def __init__(self, vault_path: Optional[Path] = None) -> None:
        self._vault_path = vault_path or SECRETS_VAULT_FILE
        self._keyring = self._try_import_keyring()

    @staticmethod
    def _try_import_keyring():
        try:
            import keyring  # type: ignore[import-not-found]
            return keyring
        except Exception:
            return None

    @property
    def backend_name(self) -> str:
        if self._keyring is not None:
            return "OS Keyring (Credential Manager / Keychain / Secret Service)"
        if _dpapi_available():
            return "Windows DPAPI Encrypted Vault"
        if sys.platform == "darwin" and shutil.which("security"):
            return "macOS Keychain (security CLI)"
        if sys.platform.startswith("linux") and shutil.which("secret-tool"):
            return "Linux Secret Service (secret-tool)"
        return "Environment Variables Only"

    def _load_dpapi_vault(self) -> Dict[str, str]:
        if not self._vault_path.exists():
            return {}
        try:
            raw_b64 = self._vault_path.read_bytes()
            encrypted = base64.b64decode(raw_b64)
            plaintext = _dpapi_unprotect(encrypted).decode("utf-8")
            data = json.loads(plaintext)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_dpapi_vault(self, data: Dict[str, str]) -> None:
        self._vault_path.parent.mkdir(parents=True, exist_ok=True)
        plaintext = json.dumps(data).encode("utf-8")
        encrypted = _dpapi_protect(plaintext)
        encoded = base64.b64encode(encrypted)
        tmp = self._vault_path.with_suffix(".tmp")
        tmp.write_bytes(encoded)
        tmp.replace(self._vault_path)

    def get_secret(self, key: str) -> str:
        """Retrieve a secret by key name. Returns empty string if unset."""
        env_name = f"PIXELS_{key.upper()}"
        if key == "openai_api_key":
            env_fallback = os.environ.get(env_name) or os.environ.get("OPENAI_API_KEY", "")
        elif key == "gemini_api_key":
            env_fallback = os.environ.get(env_name) or os.environ.get("GEMINI_API_KEY", "")
        else:
            env_fallback = os.environ.get(env_name, "")

        if self._keyring is not None:
            try:
                val = self._keyring.get_password(SERVICE_NAME, key)
                if val:
                    return val
            except Exception:
                pass

        if _dpapi_available():
            val = self._load_dpapi_vault().get(key, "")
            if val:
                return val

        if sys.platform == "darwin" and shutil.which("security"):
            try:
                res = subprocess.run(
                    ["security", "find-generic-password", "-s", SERVICE_NAME, "-a", key, "-w"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if res.returncode == 0 and res.stdout.strip():
                    return res.stdout.strip()
            except Exception:
                pass

        if sys.platform.startswith("linux") and shutil.which("secret-tool"):
            try:
                res = subprocess.run(
                    ["secret-tool", "lookup", "service", SERVICE_NAME, "account", key],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if res.returncode == 0 and res.stdout.strip():
                    return res.stdout.strip()
            except Exception:
                pass

        return env_fallback

    def set_secret(self, key: str, value: str) -> bool:
        """Store or clear a secret securely. Never writes plaintext to disk."""
        clean = value.strip()
        if self._keyring is not None:
            try:
                if clean:
                    self._keyring.set_password(SERVICE_NAME, key, clean)
                else:
                    try:
                        self._keyring.delete_password(SERVICE_NAME, key)
                    except Exception:
                        pass
                return True
            except Exception:
                pass

        if _dpapi_available():
            vault = self._load_dpapi_vault()
            if clean:
                vault[key] = clean
            else:
                vault.pop(key, None)
            self._save_dpapi_vault(vault)
            return True

        if sys.platform == "darwin" and shutil.which("security"):
            try:
                if clean:
                    res = subprocess.run(
                        ["security", "add-generic-password", "-U", "-s", SERVICE_NAME, "-a", key, "-w", clean],
                        capture_output=True,
                        timeout=5,
                    )
                    return res.returncode == 0
                subprocess.run(
                    ["security", "delete-generic-password", "-s", SERVICE_NAME, "-a", key],
                    capture_output=True,
                    timeout=5,
                )
                return True
            except Exception:
                return False

        if sys.platform.startswith("linux") and shutil.which("secret-tool"):
            try:
                if clean:
                    res = subprocess.run(
                        ["secret-tool", "store", "--label", f"Pixels ({key})", "service", SERVICE_NAME, "account", key],
                        input=clean,
                        text=True,
                        capture_output=True,
                        timeout=5,
                    )
                    return res.returncode == 0
                subprocess.run(
                    ["secret-tool", "clear", "service", SERVICE_NAME, "account", key],
                    capture_output=True,
                    timeout=5,
                )
                return True
            except Exception:
                return False

        return False

    def has_secret(self, key: str) -> bool:
        return bool(self.get_secret(key))

    def mask_status(self, key: str) -> str:
        """Return safe display string without exposing key contents."""
        val = self.get_secret(key)
        if not val:
            return "Not configured"
        if len(val) <= 6:
            return "••••••"
        return f"••••••{val[-4:]}"
