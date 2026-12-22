"""What both computers share when starting: the log, the local server and the running copy's address."""
from __future__ import annotations

import json
import logging
import os
import secrets
import socket
import threading
import time
import urllib.request
from logging.handlers import RotatingFileHandler

from .paths import DATA, LOGS, STATIC, VERSION

SESSION = DATA / "session.json"
PREFERRED_PORT = 47814


def setup_logging() -> None:
    handler = RotatingFileHandler(LOGS / "gradal-desktop.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("asyncio", "uvicorn.access", "pywebview", "fontTools", "fpdf", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def free_port() -> int:
    for port in (PREFERRED_PORT, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise OSError("no free local port")


def tell_running_copy(command: str) -> bool:
    """Asks the copy already running to show its window or to close."""
    try:
        session = json.loads(SESSION.read_text(encoding="utf-8"))
        request = urllib.request.Request(f"http://127.0.0.1:{int(session['port'])}/api/{command}", data=b"{}", method="POST",
                                         headers={"x-gd": str(session["secret"]), "Content-Type": "application/json"})
        urllib.request.urlopen(request, timeout=5).close()        # noqa: S310 - this computer
        return True
    except Exception:  # noqa: BLE001
        return False


class Local:
    """The service and its local server, running until stop()."""

    def __init__(self):
        import uvicorn

        from .server import build_app
        from .service import Service
        from .store import Store
        self.port, self.secret = free_port(), secrets.token_urlsafe(24)
        self.service = Service(Store(DATA))
        config = uvicorn.Config(build_app(self.service, self.secret), host="127.0.0.1", port=self.port, log_config=None, access_log=False)
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, name="server", daemon=True)
        self.thread.start()
        for _ in range(200):
            if self.server.started:
                break
            time.sleep(0.05)
        SESSION.write_text(json.dumps({"port": self.port, "secret": self.secret}), encoding="utf-8")
        if os.name == "posix":
            os.chmod(SESSION, 0o600)
        if self.service.store.settings.get("phoneSync"):
            self.service.sync.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def stop(self) -> None:
        self.service.job_stop = True
        self.service.sync.stop()
        self.server.should_exit = True
        self.thread.join(10)
        self.service.store.save()
        SESSION.unlink(missing_ok=True)


def selftest(*modules: str) -> int:
    """Makes a real answer sheet, a question paper, an Excel report and a QR code with the parts inside the built app."""
    import importlib
    import tempfile
    from pathlib import Path
    result = {"ok": True, "version": VERSION}
    try:
        for name in ("uvicorn", "webview", "keyring", "PIL.Image", *modules):
            importlib.import_module(name)
        assert (STATIC / "index.html").exists(), "the page is missing"
        from . import keys
        from .service import Service
        from .store import Store
        with tempfile.TemporaryDirectory() as folder:
            s = Service(Store(Path(folder) / "data"), documents=Path(folder) / "docs")
            s.opens = False
            s.do_roster_paste({"className": "أ", "text": "سعد خالد\nأحمد علي"})
            cid = s.store.all("classes")[0]["id"]
            questions = [{"kind": "mcq", "text": f"ما ناتج {i} + 1؟", "options": [str(i + 1), str(i + 2), str(i + 3), str(i + 4)], "answer": i % 4, "skill": "الجمع"} for i in range(8)]
            qid = s.do_quiz_save({"name": "اختبار", "language": "ar", "classIds": [cid], "questions": questions})["id"]
            for kind in ("sheets", "key", "paper", "model", "report-total-pdf", "report-total-xlsx"):
                assert len(s.build({"quizId": qid, "kind": kind})[1]) > 3000, kind
            assert len(s.do_preview({"quizId": qid, "kind": "sheets"})["image"]) > 3000
            s.sync.new_code()
            assert "<svg" in s.sync.view()["qr"]
        result["keys"] = keys.backend()
    except Exception as error:  # noqa: BLE001
        import traceback
        result = {"ok": False, "error": f"{error.__class__.__name__}: {error}", "trace": traceback.format_exc()[-1500:]}
    (DATA / "selftest.json").write_text(json.dumps(result), encoding="utf-8")
    return 0 if result["ok"] else 1
