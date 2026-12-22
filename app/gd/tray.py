"""Tray icon: the app's master switch.

The mark is white; a dot in Gradal's teal means a phone brought new papers that have not been looked at.
Left click toggles the window. Menu: open, link a phone, then Quit last (it closes at once).
"""
from __future__ import annotations

import ctypes
import logging
import os
import threading
import uuid

from PIL import Image, ImageDraw

from .lang import tr
from .paths import APP_NAME, ASSETS

log = logging.getLogger("gd.tray")

TRAY_SIZE = 48
# the app's own tray identity; never reuse elsewhere. Development runs pass a throwaway one.
ICON_GUID = os.environ.get("GRADAL_TRAY_GUID") or "a7d2c49e-5b13-4f86-8c27-3e90b16f5d84"
NIF_GUID = 0x20
NIM_ADD, NIM_DELETE = 0, 2
MARK = ASSETS / "tray-mark.png"


def tray_image(attention: bool = False, size: int = TRAY_SIZE) -> Image.Image:
    """The white mark, with a teal dot in its corner when there are new papers."""
    try:
        img = Image.open(MARK).convert("RGBA").resize((size, size), Image.LANCZOS)
    except OSError:
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle((4, 4, size - 4, size - 4), 10, outline=(255, 255, 255, 255), width=4)
    if attention:
        d = size // 3
        ImageDraw.Draw(img).ellipse((size - d - 1, 1, size - 1, d + 1), fill=(45, 212, 191, 255))
    return img


def _icon_class(pystray):
    """pystray Icon registered with the app's own GUID, so it never sticks to another app's icon."""
    base = pystray.Icon
    if not hasattr(base, "_message"):
        return base
    raw = uuid.UUID(ICON_GUID)

    class Icon(base):
        def _message(self, code, flags, **kwargs):
            from pystray._util import win32

            value = win32.NOTIFYICONDATAW.GUID(raw.time_low, raw.time_mid, raw.time_hi_version,
                                               (ctypes.c_ubyte * 8)(*raw.bytes[8:]))

            def send(message, message_flags, **extra):
                if getattr(self, "_no_guid", False):
                    identity = {"uID": 0}
                else:
                    identity = {"uFlags": message_flags | NIF_GUID, "guidItem": value}
                return win32.Shell_NotifyIcon(message, win32.NOTIFYICONDATAW(
                    cbSize=ctypes.sizeof(win32.NOTIFYICONDATAW), hWnd=self._hwnd,
                    **{"uFlags": message_flags, **identity}, **extra))

            if code == NIM_ADD and not getattr(self, "_no_guid", False):
                send(NIM_DELETE, 0)
            if not send(code, flags, **kwargs) and code == NIM_ADD and not getattr(self, "_no_guid", False):
                self._no_guid = True
                send(code, flags, **kwargs)

    return Icon


class Tray:
    def __init__(self, on_open, on_link, on_stop) -> None:
        self.on_open, self.on_link, self.on_stop = on_open, on_link, on_stop
        self.icon = None
        self.attention = False

    def entries(self):
        return [
            (lambda: tr(f"فتح {APP_NAME}", f"Open {APP_NAME}"), self.on_open),
            (lambda: tr("ربط الجوال", "Link a phone"), self.on_link),
            (None, None),
            (lambda: tr(f"إغلاق {APP_NAME}", f"Quit {APP_NAME}"), self.on_stop),
        ]

    def start(self) -> bool:
        import pystray

        def item(i, label, handler):
            return pystray.MenuItem(lambda _: label(), lambda icon, _: threading.Thread(target=handler, daemon=True).start(), default=(i == 0))
        items = [pystray.Menu.SEPARATOR if label is None else item(i, label, handler) for i, (label, handler) in enumerate(self.entries())]
        try:
            self.icon = _icon_class(pystray)("gradal-desktop", tray_image(), APP_NAME, pystray.Menu(*items))
        except Exception as error:  # noqa: BLE001
            log.warning("tray create failed: %s", error)
            return False
        ready = threading.Event()
        threading.Thread(target=self.icon.run, kwargs={"setup": lambda icon: (setattr(icon, "visible", True), ready.set())},
                         name="tray", daemon=True).start()
        return ready.wait(10)

    def update(self, new_papers: int = 0) -> None:
        """Repaints the mark when there are new papers, and the menu in the present language."""
        if self.icon is None:
            return
        try:
            self.icon.update_menu()
            if bool(new_papers) != self.attention:
                self.attention = bool(new_papers)
                self.icon.icon = tray_image(self.attention)
            self.icon.title = f"{APP_NAME} — {tr('أوراق جديدة', 'new papers')}: {new_papers}" if new_papers else APP_NAME
        except Exception as error:  # noqa: BLE001
            log.warning("tray paint failed: %s", error)

    def stop(self) -> None:
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:  # noqa: BLE001
                pass
