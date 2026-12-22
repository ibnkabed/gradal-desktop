"""The language of the messages the core writes: tr("عربي", "English") returns the one the teacher chose."""
from __future__ import annotations

import os
import subprocess
import sys

_current = "en"


def set_language(code: str) -> None:
    global _current
    _current = "ar" if code == "ar" else "en"


def language() -> str:
    return _current


def tr(ar: str, en: str) -> str:
    return ar if _current == "ar" else en


def system_language() -> str:
    """Arabic when Windows or macOS speaks Arabic, English otherwise."""
    forced = os.environ.get("GRADAL_LANG")
    if forced in ("ar", "en"):
        return forced
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, timeout=5).stdout
            first = out.decode("utf-8", "replace").replace("(", "").strip().split(",")[0].strip(' "\n')
            return "ar" if first.startswith("ar") else "en"
        import ctypes
        return "ar" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x01 else "en"
    except Exception:  # noqa: BLE001
        return "en"


class UserError(ValueError):
    """A message for the teacher, already in his language."""
