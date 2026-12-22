"""The teacher's records in one JSON file (docs/DATA.md), one lock, atomic writes.

Every change gives the record a new `updatedAt` (which side of a phone sync is newer) and a new `rev`, a counter of
this computer alone: a phone asks for everything after the last `rev` it saw. Deleting leaves a tombstone.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

KINDS = ("classes", "students", "quizzes", "scans", "lessons", "books")
SYNCED = ("classes", "students", "quizzes", "scans")
ID_RE = re.compile(r"^[0-9a-f][0-9a-f-]{7,63}$")
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def now_dt() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def now_iso() -> str:
    return iso(now_dt())


def parse_time(text) -> datetime:
    """ISO-8601 with 'Z' or an offset, with or without a fraction; anything else is the epoch."""
    if not isinstance(text, str) or not text.strip():
        return EPOCH
    t = text.strip()
    if t[-1] in "Zz":
        t = t[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(t)
    except ValueError:
        return EPOCH
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


def valid_id(value) -> bool:
    return isinstance(value, str) and bool(ID_RE.match(value))


def default_settings() -> dict:
    return {"language": "", "schoolLines": ["المملكة العربية السعودية", "وزارة التعليم", "", ""], "schoolName": "",
            "teacher": "", "logo": "", "ministryLogo": True, "classShare": 40, "folders": [], "phoneSync": False,
            "autostart": False}


class Store:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "gradal.json"
        self.lock = threading.RLock()
        self.data = self._load()

    # ---------- the file ----------
    def _empty(self) -> dict:
        return {"format": 1, "computerId": secrets.token_hex(8), "epoch": "", "rev": 0, **{k: [] for k in KINDS}, "devices": [],
                "ai": [], "settings": default_settings()}

    def _load(self) -> dict:
        data = self._empty()
        if self.path.exists():
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            settings = {**data["settings"], **(saved.get("settings") or {})}
            data.update({k: v for k, v in saved.items() if k in data})
            data["settings"] = settings
        return data

    def save(self) -> None:
        with self.lock:
            tmp = self.path.with_name(f"gradal.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8", newline="\n")
            for attempt in range(20):
                try:
                    os.replace(tmp, self.path)
                    return
                except PermissionError:          # a virus scanner or a backup may hold the file for a moment
                    threading.Event().wait(0.05 * (attempt + 1))
            os.replace(tmp, self.path)

    def image_path(self, scan_id: str) -> Path:
        if not valid_id(scan_id):
            raise ValueError("bad id")
        return self.folder / "pages" / f"{scan_id}.jpg"

    @property
    def settings(self) -> dict:
        return self.data["settings"]

    # ---------- reading ----------
    def all(self, kind: str, deleted: bool = False) -> list[dict]:
        return [r for r in self.data[kind] if deleted or not r.get("deleted")]

    def get(self, kind: str, rid, deleted: bool = False) -> dict | None:
        return next((r for r in self.data[kind] if r.get("id") == rid and (deleted or not r.get("deleted"))), None)

    def current(self, kind: str) -> list[dict]:
        """Classes or students of the running school year."""
        return [r for r in self.all(kind) if not r.get("archived")]

    def scans_of(self, quiz_id: str) -> list[dict]:
        return [s for s in self.all("scans") if s.get("quizId") == quiz_id]

    # ---------- changing ----------
    def touch(self, record: dict) -> dict:
        """Marks a record as just changed: strictly newer than it was, and next in this computer's count."""
        t, before = now_dt(), parse_time(record.get("updatedAt"))
        if t < before + timedelta(milliseconds=1):          # times are kept to the millisecond
            t = before + timedelta(milliseconds=1)
        record["updatedAt"] = iso(t)
        self._count(record)
        return record

    def _count(self, record: dict) -> None:
        self.data["rev"] += 1
        record["rev"] = self.data["rev"]

    def put(self, kind: str, record: dict) -> dict:
        with self.lock:
            old = self.get(kind, record["id"], deleted=True)
            if old is not None and old is not record:
                record.setdefault("updatedAt", old.get("updatedAt"))
                self.data[kind][self.data[kind].index(old)] = record
            elif old is None:
                self.data[kind].append(record)
            return self.touch(record)

    def delete(self, kind: str, rid: str) -> bool:
        with self.lock:
            record = self.get(kind, rid)
            if record is None:
                return False
            record["deleted"] = True
            self.touch(record)
            return True

    def merge(self, kind: str, record: dict) -> bool:
        """A record from a phone: kept only when it is strictly newer. True when stored."""
        with self.lock:
            old = self.get(kind, record["id"], deleted=True)
            if old is not None and parse_time(record.get("updatedAt")) <= parse_time(old.get("updatedAt")):
                return False
            if old is None:
                self.data[kind].append(record)
            else:
                self.data[kind][self.data[kind].index(old)] = record
            self._count(record)
            return True
