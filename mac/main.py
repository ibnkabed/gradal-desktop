"""Gradal Desktop for Mac: the same app as on Windows (app/gd) in a normal Mac window.

Closing the window only minimizes it to the Dock while phones are linked, so they still find the computer; Quit
(Cmd+Q) stops the app. «Open at login» writes a LaunchAgent that starts it minimized. A second start only shows the
window of the copy already running. `--quit` closes the running copy; `--selftest` checks a build.
"""
from __future__ import annotations

import fcntl
import logging
import os
import plistlib
import sys
import threading
import time
from pathlib import Path

if not getattr(sys, "frozen", False):          # from the source tree
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from gd import paths, run  # noqa: E402
from gd.flyout import file_types  # noqa: E402
from gd.paths import APP_NAME, DATA  # noqa: E402

LOCK = DATA / "running.lock"
AGENT_ID = "io.github.ibnkabed.gradaldesktop"
AGENT = Path.home() / "Library" / "LaunchAgents" / f"{AGENT_ID}.plist"
WIDTH, HEIGHT = 480, 700
PAGE = (460, 640)             # the page's own size: a smaller window draws it smaller, and nothing is cut off


def room() -> int:
    """The height between the menu bar and the Dock, in points (GRADAL_ROOM: another one, for the build's check)."""
    from AppKit import NSScreen
    return int(os.environ.get("GRADAL_ROOM") or NSScreen.mainScreen().visibleFrame().size.height)


log = logging.getLogger("gd.mac")


def set_autostart(on: bool) -> None:
    if not getattr(sys, "frozen", False):
        return
    try:
        if not on:
            AGENT.unlink(missing_ok=True)
            return
        AGENT.parent.mkdir(parents=True, exist_ok=True)
        AGENT.write_bytes(plistlib.dumps({"Label": AGENT_ID, "ProgramArguments": [sys.executable, "--background"],
                                          "RunAtLoad": True, "ProcessType": "Interactive"}))
    except OSError as error:
        log.warning("could not change the login item: %s", error)


class MacWindow:
    """The page in a normal Mac window, with the same commands as the Windows flyout."""

    def __init__(self, url: str, start_hidden: bool):
        self.url, self.start_hidden, self.window, self.keep = url, start_hidden, None, lambda: False

    def show(self) -> None:
        if self.window:
            self.window.restore()
            self.window.show()

    def hide(self) -> None:
        if self.window:
            self.window.minimize()

    def quit(self) -> None:
        self.keep = lambda: False
        if self.window:
            self.window.destroy()

    def _dialog(self, kind, **options):
        try:
            return self.window.create_file_dialog(kind, **options) if self.window else None
        except Exception:  # noqa: BLE001
            log.exception("file dialog")
            return None

    def pick(self, kind: str) -> list[str]:
        import webview
        return list(self._dialog(webview.OPEN_DIALOG, allow_multiple=kind in ("list", "pdf"), file_types=file_types(kind)) or [])

    def save(self, name: str) -> str | None:
        import webview
        picked = self._dialog(webview.SAVE_DIALOG, save_filename=name)
        return (picked if isinstance(picked, str) else picked[0]) if picked else None

    def _closing(self):
        if not self.keep():
            return True
        threading.Thread(target=self.hide, daemon=True).start()
        return False

    def _picture(self, path: str) -> None:
        """For the build's check: the window as macOS draws it, saved as a PNG (GRADAL_PICTURE)."""
        from AppKit import NSBitmapImageRep
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView

        def save(image, _error):
            if image:
                rep = NSBitmapImageRep.imageRepWithData_(image.TIFFRepresentation())
                rep.representationUsingType_properties_(4, None).writeToFile_atomically_(path, True)      # 4: PNG

        time.sleep(6)
        AppHelper.callAfter(lambda: BrowserView.instances[self.window.uid].webview.takeSnapshotWithConfiguration_completionHandler_(None, save))

    def _fit(self, *_size) -> None:
        """Keeps the whole page in the window, on a short screen too."""
        from PyObjCTools import AppHelper
        from webview.platforms.cocoa import BrowserView

        def apply():
            view = BrowserView.instances[self.window.uid].webview
            size = view.frame().size
            zoom = min(1.0, size.width / PAGE[0], size.height / PAGE[1])
            if abs(view.pageZoom() - zoom) > .005:
                view.setPageZoom_(zoom)
                # the page is told, so it lays itself out again in the room it has now
                view.evaluateJavaScript_completionHandler_("setTimeout(() => dispatchEvent(new Event('resize')), 60); 0", None)
        AppHelper.callAfter(apply)

    def run(self) -> None:
        import webview
        self.window = webview.create_window(APP_NAME, self.url, width=WIDTH, height=min(HEIGHT, room()), resizable=True, min_size=(322, 476),
                                            minimized=self.start_hidden, background_color="#f3f5f4", text_select=True)
        self.window.events.closing += self._closing
        self.window.events.loaded += self._fit
        self.window.events.resized += self._fit
        if os.environ.get("GRADAL_PICTURE"):
            self.window.events.loaded += lambda: threading.Thread(target=self._picture, args=(os.environ["GRADAL_PICTURE"],), daemon=True).start()
        webview.start(private_mode=False, storage_path=str(DATA / "webview"))


def main(argv: list[str]) -> int:
    paths.ensure()
    if "--selftest" in argv:
        code = run.selftest()
        print((DATA / "selftest.json").read_text(encoding="utf-8"))
        return code
    if "--quit" in argv:
        return 0 if run.tell_running_copy("quit") else 1
    lock = open(LOCK, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        run.tell_running_copy("show")
        return 0
    run.setup_logging()
    local = run.Local()
    service = local.service
    window = MacWindow(local.url, "--background" in argv)
    window.keep = lambda: bool(service.store.settings.get("phoneSync"))
    service.window, service.autostart = window, set_autostart
    set_autostart(bool(service.store.settings.get("autostart")))
    try:
        window.run()                  # blocks until Quit
    finally:
        local.stop()
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
