"""Phones on the same Wi-Fi: linking and sync (shared/PROTOCOL.md).

A phone is linked by scanning a QR code on this computer's screen, which carries a one-time secret. The computer then
gives that phone a key of its own, and everything between them is sealed with AES-256-GCM: nobody else on the school's
network can read a name or a grade, or send one. The port opens only when the teacher turns phone linking on.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import threading
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool

from .store import now_iso

log = logging.getLogger("gd.sync")
PORT = int(os.environ.get("GRADAL_SYNC_PORT") or 47815)
PROTOCOL = 1
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"       # no 0/O, 1/I; 16 of them carry 80 bits
CODE_LIFE, MAX_TRIES, MAX_BODY = 600, 20, 60 << 20


def seal(key: bytes, data: dict, purpose: str) -> bytes:
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(key).encrypt(nonce, json.dumps(data, ensure_ascii=False).encode("utf-8"), purpose.encode())


def unseal(key: bytes, body: bytes, purpose: str) -> dict:
    out = json.loads(AESGCM(key).decrypt(body[:12], body[12:], purpose.encode()))
    if not isinstance(out, dict):
        raise ValueError("not an object")
    return out


def code_key(code: str) -> bytes:
    plain = "".join(c for c in code.upper() if c in ALPHABET)
    return hashlib.sha256(b"gradal-desktop-pair:" + plain.encode()).digest()


def addresses() -> list[str]:
    """This computer's addresses on its local networks, the one in use first."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))                  # nothing is sent: it only picks the interface
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        if os.name == "nt":
            found += [a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
        else:                                            # a Mac may take half a minute to look its own name up
            listed = subprocess.run(["/sbin/ifconfig"], capture_output=True, text=True, timeout=5).stdout
            found += re.findall(r"\binet (\d+\.\d+\.\d+\.\d+)", listed)
    except (OSError, subprocess.SubprocessError):
        pass
    private = [a for a in dict.fromkeys(found) if a.startswith(("192.168.", "10.")) or
               (a.startswith("172.") and 16 <= int(a.split(".")[1]) <= 31)]
    return private[:4]


class Sync:
    def __init__(self, service):
        self.service, self.store = service, service.store
        self.code, self.until, self.tries = "", 0.0, 0
        self.lock = threading.Lock()
        self.server = None
        self.error = ""

    # ---------- linking ----------
    def new_code(self) -> None:
        self.code = "".join(secrets.choice(ALPHABET) for _ in range(16))
        self.until, self.tries = time.monotonic() + CODE_LIFE, 0

    def end_code(self) -> None:
        self.code = ""

    def code_alive(self) -> bool:
        return bool(self.code) and time.monotonic() < self.until and self.tries < MAX_TRIES

    def link_text(self) -> str:
        return f"gradal://link?h={','.join(addresses())}&p={PORT}&c={self.code}"

    def view(self) -> dict:
        out = {"on": bool(self.store.settings.get("phoneSync")), "running": self.server is not None, "error": self.error,
               "addresses": addresses(), "port": PORT, "code": "", "qr": "",
               "devices": [{"id": d["id"], "name": d["name"], "lastSync": d.get("lastSync") or ""} for d in self.store.data["devices"]]}
        if self.code_alive():
            import segno
            buffer = io.BytesIO()
            segno.make(self.link_text(), error="m").save(buffer, kind="svg", omitsize=True, border=2, dark="#04201d", light="#ffffff", xmldecl=False)
            out.update(code="-".join(self.code[i:i + 4] for i in range(0, 16, 4)), qr=buffer.getvalue().decode("utf-8"))
        return out

    def pair(self, body: bytes) -> bytes | None:
        with self.lock:
            if not self.code_alive():
                return None
            key = code_key(self.code)
            try:
                asked = unseal(key, body, "pair")
            except (InvalidTag, ValueError):
                self.tries += 1
                return None
            did, name = str(asked.get("deviceId") or "")[:64], str(asked.get("name") or "").strip()[:60] or "Phone"
            if len(did) < 8:
                return None
            own = secrets.token_bytes(32)
            with self.store.lock:
                self.store.data["devices"] = [d for d in self.store.data["devices"] if d["id"] != did] + [
                    {"id": did, "name": name, "key": base64.b64encode(own).decode(), "linkedAt": now_iso(), "lastSync": ""}]
                self.store.save()
            self.end_code()
            return seal(key, {"key": base64.b64encode(own).decode(), "id": self.store.data["computerId"],
                              "name": socket.gethostname()[:60]}, "pair-reply")

    def remove(self, device_id: str) -> None:
        with self.store.lock:
            self.store.data["devices"] = [d for d in self.store.data["devices"] if d["id"] != device_id]
            self.store.save()

    # ---------- a linked phone ----------
    def answer(self, device_id: str, body: bytes) -> bytes | None:
        device = next((d for d in self.store.data["devices"] if d["id"] == device_id), None)
        if not device:
            return None
        key = base64.b64decode(device["key"])
        try:
            asked = unseal(key, body, f"{device_id}:request")
        except (InvalidTag, ValueError):
            return None
        if asked.get("op") == "sync":
            reply = self.service.phone_sync(device, asked)
        elif asked.get("op") == "image":
            reply = self.service.phone_image(asked)
        else:
            reply = {"error": "unknown"}
        return seal(key, reply, f"{device_id}:reply")

    # ---------- the port ----------
    def app(self):
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        @app.get("/hello")
        def hello():
            return {"app": "gradal-desktop", "protocol": PROTOCOL, "id": self.store.data["computerId"]}

        async def read(request: Request) -> bytes | None:
            data = b""
            async for chunk in request.stream():
                data += chunk
                if len(data) > MAX_BODY:
                    return None
            return data

        async def reply(work, *args):
            out = await run_in_threadpool(work, *args)
            return Response(out, media_type="application/octet-stream") if out is not None else Response(status_code=401)

        @app.post("/pair")
        async def pair(request: Request):
            body = await read(request)
            return Response(status_code=413) if body is None else await reply(self.pair, body)

        @app.post("/m")
        async def m(request: Request):
            body = await read(request)
            return Response(status_code=413) if body is None else await reply(self.answer, request.headers.get("x-device", ""), body)

        return app

    def start(self) -> bool:
        if self.server:
            return True
        import uvicorn
        with socket.socket() as probe:
            if os.name == "posix":                       # a port closed a moment ago is free; on Windows this option means something else
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("0.0.0.0", PORT))            # noqa: S104 - phones on the Wi-Fi reach it, sealed
            except OSError:
                self.error = "port"
                return False
        server = uvicorn.Server(uvicorn.Config(self.app(), host="0.0.0.0", port=PORT, log_config=None, access_log=False))   # noqa: S104
        threading.Thread(target=server.run, name="sync", daemon=True).start()
        for _ in range(100):
            if server.started:
                self.server, self.error = server, ""
                return True
            time.sleep(0.05)
        self.error = "port"
        return False

    def stop(self) -> None:
        self.end_code()
        if self.server:
            self.server.should_exit = True
            self.server = None
