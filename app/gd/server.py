"""The local server behind the window: the page and its commands, on 127.0.0.1 only.

Every command carries the secret the page was given, so no other page or program on the computer can read the grades.
"""
from __future__ import annotations

import logging
import secrets
import sys

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .lang import UserError, tr
from .paths import FONTS, STATIC

log = logging.getLogger("gd.server")


def build_app(service, secret: str):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            return JSONResponse({"error": "forbidden"}, 403)
        if request.url.path.startswith("/api/") and not secrets.compare_digest(request.headers.get("x-gd", "").encode(), secret.encode()):
            return JSONResponse({"error": "forbidden"}, 403)
        reply = await call_next(request)
        reply.headers["Cache-Control"] = "no-store"
        return reply

    @app.post("/api/{command}")
    async def run(command: str, request: Request):
        work = getattr(service, "do_" + command, None)
        if not command.replace("_", "").isalpha() or work is None:
            return JSONResponse({"error": "unknown"}, 404)
        try:
            body = await request.json()
        except ValueError:
            body = {}
        try:
            return JSONResponse(await run_in_threadpool(work, body if isinstance(body, dict) else {}))
        except UserError as error:
            return JSONResponse({"error": str(error)}, 400)
        except Exception:  # noqa: BLE001
            log.exception("command %s", command)
            return JSONResponse({"error": tr("خطأ غير متوقع. أعد المحاولة.", "Unexpected error. Please try again.")}, 500)

    @app.get("/", response_class=HTMLResponse)
    def index():
        page = (STATIC / "index.html").read_text(encoding="utf-8")
        ar = service.store.settings["language"] == "ar"
        return (page.replace("{{SECRET}}", secret).replace("{{OS}}", "mac" if sys.platform == "darwin" else "win")
                .replace("{{LANG}}", "ar" if ar else "en").replace("{{DIR}}", "rtl" if ar else "ltr"))

    app.mount("/fonts", StaticFiles(directory=str(FONTS)), name="fonts")
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")
    return app
