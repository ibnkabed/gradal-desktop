"""The AI keys: Windows Credential Manager or the macOS Keychain, never a file and never a log."""
from __future__ import annotations

import os

from .paths import APP_NAME

_memory: dict[str, str] = {}


def _in_memory() -> bool:
    return os.environ.get("GRADAL_KEYS") == "memory"      # tests and demonstrations keep nothing on the computer


def get(provider: str) -> str:
    if _in_memory():
        return _memory.get(provider, "")
    import keyring
    try:
        return keyring.get_password(APP_NAME, provider) or ""
    except Exception:  # noqa: BLE001
        return ""


def put(provider: str, key: str | None) -> None:
    if _in_memory():
        _memory.pop(provider, None)
        if key:
            _memory[provider] = key
        return
    import keyring
    if key:
        keyring.set_password(APP_NAME, provider, key)
        return
    try:
        keyring.delete_password(APP_NAME, provider)
    except Exception:  # noqa: BLE001
        pass


def backend() -> str:
    """The keeper in use, for the build's self-test."""
    if _in_memory():
        return "memory"
    import keyring
    return keyring.get_keyring().__class__.__module__
