"""Class lists. A list comes from a file the teacher already has (Excel, CSV, a web page saved as .xls, or a PDF), or is
pasted, one name per line; then merge() brings it into the store.

A new class gets the next free prefix 1-9 and a new student the prefix with the next free two-digit serial: this
3-digit number is his for good, and is what he shades on the answer sheet. A student who left the list becomes inactive.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from html.parser import HTMLParser

from .lang import UserError, tr
from .skills import key_of
from .store import new_id

NAME_WORDS = ("اسم الطالب", "اسم الطالبة", "الاسم", "اسم", "name", "student", "student name", "full name")
CLASS_WORDS = ("الفصل", "الشعبة", "الصف", "class", "section")
ID_WORDS = ("رقم الهوية", "الهوية", "السجل المدني", "رقم الطالب", "national", "id")
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def normal(name: str) -> str:
    return key_of(name).replace(" ", "")


def clean_name(name) -> str:
    return re.sub(r"\s+", " ", str(name or "").replace("ـ", "")).strip()[:80]


# ---------- reading ----------
class _Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append("".join(self.cell))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def _cell(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return "" if v is None else re.sub(r"\s+", " ", str(v)).strip()


def _rows(data: bytes) -> list[list[str]]:
    if data[:2] == b"PK":
        from openpyxl import load_workbook
        book = load_workbook(io.BytesIO(data), data_only=True)
        return [[_cell(v) for v in row] for sheet in book.worksheets for row in sheet.iter_rows(values_only=True)]
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise UserError(tr("هذا ملف Excel قديم (xls). افتحه في Excel واحفظه بصيغة xlsx ثم أضفه.",
                           "This is an old Excel file (xls). Open it in Excel, save it as xlsx, then add it."))
    if data[:1024].find(b"%PDF-") >= 0:
        from . import books
        doc = books._open(data)
        try:
            text = "\n".join(p.get_textpage().get_text_bounded() for p in doc)
        finally:
            doc.close()
        # a list printed to PDF: each line is a serial, a name and perhaps an ID number
        out = []
        for line in books.tidy(text).translate(DIGITS).splitlines():
            nid = re.search(r"\b\d{10}\b", line)
            name = re.sub(r"[\d|/\\.:()-]+", " ", line)
            out.append([clean_name(name), nid[0] if nid else ""])
        return out
    text = None
    for encoding in (("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1256")):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise UserError(tr("تعذّرت قراءة الملف", "Could not read the file"))
    if "<table" in text[:200000].lower():
        page = _Tables()
        page.feed(text)
        return [[_cell(c) for c in r] for r in page.rows]
    delimiter = max(",;\t", key=text[:4000].count)
    if delimiter in text[:4000]:
        return [[_cell(c) for c in r] for r in csv.reader(io.StringIO(text), delimiter=delimiter)]
    return [[_cell(line)] for line in text.splitlines()]


def _is_name_header(cell: str) -> bool:
    t = cell.strip().lower()
    return t in NAME_WORDS or t.startswith(("اسم ال", "الاسم ", "student name", "name "))


def _find(header: list[str], words) -> int | None:
    low = [h.lower() for h in header]
    return next((i for w in words for i, h in enumerate(low) if h == w or (len(w) > 3 and w in h)), None)


def _looks_like_name(s: str) -> bool:
    return bool(re.search(r"[^\W\d_]", s)) and 2 <= len(s.split()) <= 8 and not re.search(r"\d{3,}", s)


def from_rows(rows: list[list[str]], class_name: str = "") -> list[dict]:
    rows = [r for r in rows if any(r)]
    head = name_col = class_col = id_col = None
    for i, r in enumerate(rows[:30]):
        c = next((k for k, cell in enumerate(r) if _is_name_header(cell)), None)
        if c is not None:
            head, name_col, class_col, id_col = i, c, _find(r, CLASS_WORDS), _find(r, ID_WORDS)
            id_col = None if id_col == name_col else id_col
            break
    if head is None:                      # no header: the column that holds the most names
        width = max((len(r) for r in rows), default=0)
        scores = [sum(c < len(r) and _looks_like_name(r[c]) for r in rows) for c in range(width)]
        if not scores or not max(scores):
            raise UserError(tr("لم أجد أسماء طلاب في الملف", "No student names were found in the file"))
        name_col, head = scores.index(max(scores)), -1
        id_col = next((c for c in range(width) if c != name_col and sum(c < len(r) and bool(re.fullmatch(r"\d{10}", r[c].translate(DIGITS))) for r in rows) > 1), None)
    classes: dict[str, list] = {}
    for r in rows[head + 1:]:
        name = r[name_col] if name_col < len(r) else ""
        if not _looks_like_name(name) or _is_name_header(name):
            continue
        cname = clean_name(((r[class_col] if class_col is not None and class_col < len(r) else "") or class_name).translate(DIGITS))
        if not cname:
            raise UserError(tr("اكتب اسم الفصل، فالملف لا يذكره", "Write the class name: the file does not say it"))
        nid = (r[id_col] if id_col is not None and id_col < len(r) else "").translate(DIGITS)
        classes.setdefault(cname, []).append({"name": name, "nationalId": nid if re.fullmatch(r"\d{6,12}", nid) else ""})
    if not classes:
        raise UserError(tr("لم أجد أسماء طلاب في الملف", "No student names were found in the file"))
    return [{"name": k, "students": v} for k, v in classes.items()]


def read_file(data: bytes, class_name: str = "") -> list[dict]:
    try:
        return from_rows(_rows(data), class_name)
    except UserError:
        raise
    except Exception:  # noqa: BLE001
        raise UserError(tr("تعذّرت قراءة الملف. احفظه من Excel بصيغة xlsx ثم أعد المحاولة.",
                           "Could not read the file. Save it from Excel as xlsx and try again.")) from None


def read_pasted(text: str, class_name: str) -> list[dict]:
    names = [clean_name(line).strip(" \t-•.,0123456789٠١٢٣٤٥٦٧٨٩") for line in str(text or "").splitlines()]
    names = [n for n in names if n]
    if not names:
        raise UserError(tr("الصق الأسماء، اسمًا في كل سطر", "Paste the names, one per line"))
    if not clean_name(class_name):
        raise UserError(tr("اكتب اسم الفصل", "Write the class name"))
    return [{"name": clean_name(class_name), "students": [{"name": n, "nationalId": ""} for n in names]}]


# ---------- the store ----------
def new_class(store, name: str) -> dict:
    used = {c.get("prefix") for c in store.current("classes")}
    free = next((p for p in range(1, 10) if p not in used), None)
    if free is None:
        raise UserError(tr("الحد الأعلى تسعة فصول في السنة", "Nine classes a year at most"))
    return store.put("classes", {"id": new_id(), "name": name, "prefix": free, "archived": None, "deleted": False})


def _free_number(store, prefix: int) -> str:
    """A removed student's number is not given again in the same year: his old papers carry it."""
    used = {s.get("gradalId") for s in store.all("students", deleted=True) if not s.get("archived")}
    free = next((f"{prefix}{n:02d}" for n in range(1, 100) if f"{prefix}{n:02d}" not in used), None)
    if free is None:
        raise UserError(tr("تجاوز الفصل 99 طالبًا", "The class has more than 99 students"))
    return free


def new_student(store, cls: dict, name: str, national_id: str = "", order: int | None = None) -> dict:
    mine = [s for s in store.current("students") if cls["id"] in s["classIds"]]
    return store.put("students", {"id": new_id(), "classIds": [cls["id"]], "name": name, "gradalId": _free_number(store, cls["prefix"]),
                                  "nationalId": national_id or None, "order": order or max((s["order"] for s in mine), default=0) + 1,
                                  "active": True, "archived": None, "archivedActive": None, "deleted": False})


def merge(store, classes: list[dict]) -> list[dict]:
    summary = []
    with store.lock:
        new = [c for c in classes if not any(normal(x["name"]) == normal(c["name"]) for x in store.current("classes"))]
        if len(new) + len(store.current("classes")) > 9:
            raise UserError(tr("الحد الأعلى تسعة فصول في السنة", "Nine classes a year at most"))
        for entry in classes:
            people = [(clean_name(p["name"]), str(p.get("nationalId") or "")) for p in entry["students"] if clean_name(p["name"])]
            if len(people) > 99:
                raise UserError(tr("تجاوز الفصل 99 طالبًا", "The class has more than 99 students"))
            cls = next((c for c in store.current("classes") if normal(c["name"]) == normal(entry["name"])), None) or new_class(store, clean_name(entry["name"]))
            left, added = [s for s in store.current("students") if cls["id"] in s["classIds"]], 0
            for order, (name, nid) in enumerate(people, 1):
                st = next((s for s in left if nid and s.get("nationalId") == nid), None) or next((s for s in left if normal(s["name"]) == normal(name)), None)
                if st is None:
                    new_student(store, cls, name, nid, order)
                    added += 1
                    continue
                left.remove(st)
                changed = {"order": order, "active": True, "name": name, **({"nationalId": nid} if nid else {})}
                if any(st.get(k) != v for k, v in changed.items()):
                    st.update(changed)
                    store.touch(st)
            gone = [s for s in left if s.get("active", True)]
            for st in gone:
                st["active"] = False
                store.touch(st)
            summary.append({"name": cls["name"], "count": len(people), "added": added, "inactive": len(gone)})
        store.save()
    return summary


def year_label(today: date | None = None) -> str:
    """The school year being closed: in August and September that is the year just ended."""
    d = today or date.today()
    start = d.year - 1 if d.month <= 9 else d.year
    return f"{start}-{start + 1} · {d.isoformat()}"


def archive(store, class_ids: list[str] | None = None, label: str = "") -> str:
    """A new year (every class) or one class no longer taught: they leave the lists with their students, and stay in the
    old tests and records. Nothing is deleted, and their numbers are free again."""
    label = label.strip()[:60] or year_label()
    with store.lock:
        for c in store.current("classes"):
            if class_ids is None or c["id"] in class_ids:
                c["archived"] = label
                store.touch(c)
        gone = {c["id"] for c in store.all("classes", deleted=True) if c.get("archived") or c.get("deleted")}
        for s in store.current("students"):
            if set(s["classIds"]) <= gone:
                s.update(archived=label, archivedActive=bool(s.get("active", True)), active=False)
                store.touch(s)
        store.save()
    return label


def students_of(store, cls: dict) -> list[dict]:
    """A class's active students in the list's order; a past class keeps those who were active when it was closed."""
    flag = "archivedActive" if cls.get("archived") else "active"
    rows = [s for s in store.all("students") if cls["id"] in s["classIds"] and s.get(flag) and bool(s.get("archived")) == bool(cls.get("archived"))]
    return sorted(rows, key=lambda s: (s.get("order") or 9999, s["name"]))
