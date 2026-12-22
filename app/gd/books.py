"""The teacher's books: any subject's PDF, kept in the data folder; the questions are written from a range of its pages.

Arabic PDFs often store their text in presentation forms or in visual (reversed) order: the text is normalised, and
lines that read backwards are turned around. Pages with almost no text are scans, which only Gemini can read.
"""
from __future__ import annotations

import hashlib
import io
import re
import unicodedata
from pathlib import Path

from .lang import UserError, tr
from .store import now_iso

MAX_PAGES = 30
MIN_CHARS = 120
COMMON = {"في", "من", "على", "إلى", "الى", "عن", "أن", "ان", "التي", "الذي", "هذا", "هذه", "مع", "كان", "لا", "ما", "هو", "هي"}
ARABIC = re.compile(r"[\u0600-\u06FF]")


def path_of(store, book: dict) -> Path:
    return store.folder / "books" / f"{book['id']}.pdf"


def _open(source):
    import pypdfium2
    try:
        return pypdfium2.PdfDocument(source)
    except Exception:  # noqa: BLE001
        raise UserError(tr("تعذّر فتح ملف PDF", "Could not open the PDF file")) from None


def add(store, name: str, data: bytes) -> dict:
    if data[:1024].find(b"%PDF-") < 0:
        raise UserError(tr("الملف ليس PDF", "The file is not a PDF"))
    doc = _open(data)
    pages = len(doc)
    doc.close()
    bid = hashlib.sha256(data).hexdigest()[:16]
    with store.lock:
        old = store.get("books", bid)
        if old:
            return old
        path = store.folder / "books" / f"{bid}.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        stem = re.sub(r"\.pdf$", "", str(name or ""), flags=re.I).strip()[:120] or tr("كتاب", "Book")
        book = store.put("books", {"id": bid, "name": stem, "pages": pages, "size": len(data), "addedAt": now_iso(), "deleted": False})
        store.save()
    return book


def remove(store, book_id: str) -> None:
    with store.lock:
        book = store.get("books", book_id)
        if not book:
            raise UserError(tr("الكتاب غير موجود", "The book was not found"))
        store.data["books"].remove(book)
        store.save()
    path_of(store, book).unlink(missing_ok=True)


def check_range(book: dict, a, b) -> tuple[int, int]:
    try:
        a, b = int(a), int(b)
    except (TypeError, ValueError):
        raise UserError(tr("اكتب رقم الصفحة الأولى والأخيرة", "Write the first and last page")) from None
    if not 1 <= a <= b <= book["pages"]:
        raise UserError(tr(f"الصفحات من 1 إلى {book['pages']}، والأولى قبل الأخيرة",
                           f"Pages go from 1 to {book['pages']}, the first before the last"))
    if b - a + 1 > MAX_PAGES:
        raise UserError(tr(f"اختر {MAX_PAGES} صفحة على الأكثر للاختبار الواحد", f"Choose at most {MAX_PAGES} pages for one test"))
    return a, b


def fix_arabic(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    words = re.findall(r"[\u0600-\u06FF]+", text)
    forward, backward = sum(w in COMMON for w in words), sum(w[::-1] in COMMON for w in words)
    if backward > forward * 2 and backward >= 3:
        text = "\n".join(line[::-1] for line in text.splitlines())
    return text


def tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if ARABIC.search(text):
        text = fix_arabic(text)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n{3,}", "\n\n", text)).strip()


def pages_text(store, book: dict, a, b) -> tuple[str, bool]:
    """(the pages' text, whether it is real text and not scanned images)."""
    a, b = check_range(book, a, b)
    doc = _open(str(path_of(store, book)))
    try:
        chunks = []
        for i in range(a - 1, b):
            page = doc[i].get_textpage()
            chunks.append(page.get_text_bounded())
            page.close()
    finally:
        doc.close()
    text = tidy("\n".join(chunks))
    return text, len(text) >= MIN_CHARS * (b - a + 1) * 0.5


def pages_pdf(store, book: dict, a, b) -> bytes:
    """Those pages as a small PDF of their own, for Gemini."""
    import pypdfium2
    a, b = check_range(book, a, b)
    doc, out = _open(str(path_of(store, book))), pypdfium2.PdfDocument.new()
    try:
        out.import_pages(doc, list(range(a - 1, b)))
        buffer = io.BytesIO()
        out.save(buffer)
        return buffer.getvalue()
    finally:
        out.close()
        doc.close()


def page_png(source, index: int, width: int) -> bytes:
    """A page of a PDF (a path or bytes) as a picture, for the previews in the window."""
    doc = _open(source)
    try:
        page = doc[max(0, min(index, len(doc) - 1))]
        image = page.render(scale=width / page.get_width()).to_pil().convert("RGB")
        buffer = io.BytesIO()
        image.save(buffer, "PNG", optimize=True)
        return buffer.getvalue()
    finally:
        doc.close()


def page_count(source) -> int:
    doc = _open(source)
    n = len(doc)
    doc.close()
    return n
