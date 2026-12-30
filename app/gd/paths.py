"""Where Gradal Desktop keeps its files.

Program files (page, icons, fonts, the sheet layout) sit beside the code, or inside the bundle when frozen. The
teacher's data (classes, tests, answers, page images, books) lives in %LOCALAPPDATA%\\Gradal Desktop, or
~/Library/Application Support/Gradal Desktop on a Mac. Printable files and reports go to Documents/Gradal Desktop.
AI keys are never written here: they are in Windows Credential Manager or the macOS Keychain.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Gradal Desktop"
VERSION = "1.1.4"
APP_ID = "IbnKabed.GradalDesktop"
FULL_APP_REPO = "https://github.com/ibnkabed/gradal-app"
REPO = "https://github.com/ibnkabed/gradal-desktop"

if getattr(sys, "frozen", False):
    ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    LAYOUT = ROOT / "shared" / "sheet-layouts.json"
else:
    ROOT = Path(__file__).resolve().parents[1]
    LAYOUT = ROOT.parent / "shared" / "sheet-layouts.json"
PAPER_LAYOUT = LAYOUT.with_name("paper-layout.json")          # the self-grading question paper

if sys.platform == "darwin":
    _HOME = Path.home() / "Library" / "Application Support"
else:
    _HOME = Path(os.environ.get("LOCALAPPDATA", Path.home()))
DATA = Path(os.environ.get("GRADAL_DATA") or (_HOME / APP_NAME))
LOGS = DATA / "logs"
STATIC = ROOT / "static"
ASSETS = ROOT / "assets"
FONTS = ASSETS / "fonts"


def support(lang: str) -> str:
    """The support page, told which app, version, system and language it is opened from. Nothing else is sent."""
    system = "mac" if sys.platform == "darwin" else "windows"
    return f"https://ibnkabed-support.pages.dev/?app=gradal-desktop&v={VERSION}&os={system}&lang={lang}"



def documents() -> Path:
    """The user's real Documents folder (it may be redirected to another drive or to OneDrive)."""
    if os.environ.get("GRADAL_DOCUMENTS"):
        return Path(os.environ["GRADAL_DOCUMENTS"])
    if sys.platform == "win32":
        import ctypes
        buffer = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0 and buffer.value:
            return Path(buffer.value) / APP_NAME
    return Path.home() / "Documents" / APP_NAME


def ensure() -> None:
    for folder in (DATA, LOGS):
        folder.mkdir(parents=True, exist_ok=True)
