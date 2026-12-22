"""Gradal Desktop for Windows: writes tests from the teacher's books, prints them, and keeps every grade.

Tray icon + flyout window + local server, in one process. A second start only shows the window of the copy already
running. `--background` starts hidden (used at sign-in to Windows); `--quit` closes the running copy; `--selftest` checks a build.
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time
import winreg

from gd import paths, run
from gd.paths import APP_ID, APP_NAME

MUTEX = "Local\\IbnKabed.GradalDesktop" + os.environ.get("GRADAL_INSTANCE", "")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def set_autostart(on: bool) -> None:
    """Starts the app hidden at sign-in to Windows, so the phone finds it. Off until the teacher turns it on."""
    if not getattr(sys, "frozen", False):
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if on:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, f'"{sys.executable}" --background')
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
    except OSError as error:
        logging.warning("autostart: %s", error)


def main(argv: list[str]) -> int:
    paths.ensure()
    if "--selftest" in argv:
        return run.selftest("pystray._win32", "gd.flyout", "gd.tray")
    if "--quit" in argv:
        return 0 if run.tell_running_copy("quit") else 1
    kernel32 = ctypes.windll.kernel32
    mutex = kernel32.CreateMutexW(None, False, MUTEX)
    if kernel32.GetLastError() == 183:          # ERROR_ALREADY_EXISTS
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
        run.tell_running_copy("show")
        return 0
    run.setup_logging()
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:  # noqa: BLE001
        pass

    from gd.flyout import Flyout
    from gd.tray import ICON_GUID, Tray

    local = run.Local()
    service = local.service
    flyout = Flyout(local.url, ICON_GUID)

    def link():
        service.wanted = "phone"
        flyout.show()

    tray = Tray(on_open=flyout.toggle, on_link=link, on_stop=flyout.quit)
    for _ in range(3):
        if tray.start():
            break
        time.sleep(2)
    else:
        logging.error("tray icon failed three times; the app does not run without it")
        return 1
    service.window, service.autostart, service.on_change = flyout, set_autostart, tray.update
    set_autostart(bool(service.store.settings.get("autostart")))
    if "--background" not in argv:
        threading.Timer(0.5, flyout.show).start()
    try:
        flyout.run()
    finally:
        local.stop()
        tray.stop()
        kernel32.CloseHandle(mutex)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
