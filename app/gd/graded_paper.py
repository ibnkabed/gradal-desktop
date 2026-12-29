"""The self-grading question paper: the questions with a bubble at every option, so the student answers on the paper
itself and the phone's camera grades it.

The frame comes from shared/paper-layout.json; the barcode carries the printed layout's own code and, as its version, the
page (0-3). The bubbles' places are kept in the test as `paperSheets` (the current one last), and the phone reads them
there. A paper has no student number on it: the teacher picks the student on the phone.
"""
from __future__ import annotations

import difflib
import json
import re
from functools import lru_cache

from . import formula
from .paths import PAPER_LAYOUT
from .pdf import MM_PT, Page, school_header
from .sheets import BAND, LETTER, barcode
from .skills import norm, squash

MAX_PAGES, KEEP = 4, 4
LEFT, RIGHT, FIRST_TOP, NEXT_TOP, BOTTOM = 22.0, 188.0, 35.0, 16.0, 283.0      # clear of the markers and the barcode
SIZES = (11.5, 10.5, 9.5, 8.5)
NUMBER_W, BUBBLE_GAP, COLUMN_GAP, PITCH = 8.5, 1.6, 3.0, 1.42
GREY, RING, HAIR = "#737373", "#4d4d4d", "#d1d1d1"
TEXT = {
    "ar": {"name": "اسم الطالب:", "class": "الفصل:", "note": "ظلّل دائرة واحدة لكل سؤال تظليلًا كاملًا، وامسح الخطأ جيدًا.", "letters": "أبجد", "tf": ["صح", "خطأ"]},
    "en": {"name": "Student's name:", "class": "Class:", "note": "Fill one circle per question completely, and erase mistakes well.", "letters": "ABCD", "tf": ["True", "False"]},
}


@lru_cache(maxsize=1)
def layout() -> dict:
    return json.loads(PAPER_LAYOUT.read_text(encoding="utf-8"))


def _wrap(p: Page, text: str, width: float, mm: float, bold: bool, rtl: bool) -> list[str]:
    """Lines broken between words. Each word is measured once, at one size: a paper is laid out at several sizes."""
    known = p.__dict__.setdefault("word_widths", {})

    def measure(word: str) -> float:
        if (word, bold) not in known:
            known[word, bold] = p.width(word, 4.0, bold, rtl) / 4.0
        return known[word, bold] * mm
    space, lines, line, used = measure("a a") - 2 * measure("a"), [], "", 0.0
    for word in text.split():
        w = measure(word)
        while w > width and len(word) > 1:                # longer than a line: broken where it must be
            cut = next(n for n in range(len(word) - 1, 0, -1) if n == 1 or measure(word[:n]) <= width)
            if line:
                lines.append(line)
            lines.append(word[:cut])
            line, used, word = "", 0.0, word[cut:]
            w = measure(word)
        if line and used + space + w > width:
            lines.append(line)
            line, used = "", 0.0
        line, used = (f"{line} {word}", used + space + w) if line else (word, w)
    return [*lines, line] if line or not lines else lines


class _Block:
    """Text wrapped to a width: its lines and their height, in millimetres."""

    def __init__(self, p: Page, text: str, size: float, bold: bool, rtl: bool, width: float):
        self.mm, self.bold, self.rtl = size / MM_PT, bold, rtl
        self.lines = []
        for part in str(text).split("\n"):
            lines = _wrap(p, part, width - 0.2, self.mm, bold, rtl)
            self.lines += formula.shown_lines(part, lines) if rtl else lines
        self.pitch = self.mm * PITCH
        self.height = len(self.lines) * self.pitch

    def draw(self, p: Page, x: float, y: float) -> None:
        """With its reading edge at x and its top at y."""
        for i, line in enumerate(self.lines):
            p.put(x, y + (i + 0.5) * self.pitch, line, self.mm, "end" if self.rtl else "start", self.bold, rtl=self.rtl)


def _lay(p: Page, quiz: dict, size: float, start: float, r: float) -> list[list[tuple]]:
    """The questions at one text size, over as many pages as they need: [(y, item)] a page. A section's title stays with
    its first question."""
    rtl = quiz.get("language") == "ar"
    words, toward, edge = TEXT["ar" if rtl else "en"], -1 if rtl else 1, RIGHT if rtl else LEFT
    inner = RIGHT - LEFT - NUMBER_W
    names = {s["from"]: s["name"] for s in quiz.get("sections") or []}
    pages, y = [[]], start
    for i, q in enumerate(quiz["paper"]["questions"]):
        group = []
        if names.get(i + 1):
            block = _Block(p, names[i + 1], size, True, rtl, RIGHT - LEFT - 4)
            group.append({"section": block, "height": block.height + 5.0})
        stem = _Block(p, q["text"], size, True, rtl, inner)
        texts = q["options"][:4] if q["kind"] == "mcq" else words["tf"]
        for n in (4, 2, 1):
            cell = (inner - (n - 1) * COLUMN_GAP) / n
            cells = [_Block(p, o, size, False, rtl, cell - 2 * r - BUBBLE_GAP) for o in texts]
            if n == 1 or max(len(c.lines) for c in cells) <= (1 if n == 4 else 2):
                break
        top, options = stem.height + 0.8, []
        for row in range(0, len(cells), n):
            part = cells[row:row + n]
            options += [(b, edge + toward * (NUMBER_W + c * (cell + COLUMN_GAP)), top) for c, b in enumerate(part)]
            top += max(max(b.height for b in part), 2 * r + 1.0) + 0.6
        group.append({"index": i, "stem": stem, "options": options, "height": top + 2.4})
        if y + sum(g["height"] for g in group) > BOTTOM and pages[-1]:
            pages.append([])
            y = NEXT_TOP + 10
        for item in group:
            pages[-1].append((y, item))
            y += item["height"]
    return pages


def _frame(p: Page, code: int, page: int) -> None:
    L = layout()
    p.set_fill_color("#000000")

    def fill(center, w, h):
        p.rect(center[0] - w / 2, center[1] - h / 2, w, h, "F")
    for c in L["markers"]["centers"]:
        fill(c, L["markers"]["sizeMm"], L["markers"]["sizeMm"])
    fill(L["orientationMark"]["center"], L["orientationMark"]["sizeMm"], L["orientationMark"]["sizeMm"])
    for bit, cell in zip(barcode(code, page), L["barcode"]["cells"]):
        if bit:
            fill(cell, *L["barcode"]["cellMm"])


def make(quiz: dict, settings: dict, code: int) -> tuple[bytes, dict] | None:
    """(the PDF, its paperSheet); None when the questions need more pages than the barcode can say."""
    rtl = quiz.get("language") == "ar"
    T, toward, edge, anchor = TEXT["ar" if rtl else "en"], -1 if rtl else 1, RIGHT if rtl else LEFT, "end" if rtl else "start"
    L, p = layout(), Page(quiz["name"], rtl)
    p.add_page()                                          # text is measured on an open page
    r = L["bubbleDiameterMm"] / 2
    title = _Block(p, quiz["name"], 12.5, True, rtl, RIGHT - LEFT)
    start, pages = FIRST_TOP + title.height + 16.5, None
    for most in (2, MAX_PAGES):                           # two pages at the largest size that allows it; a longer test keeps a readable size
        for size in SIZES:
            tried = _lay(p, quiz, size, start, r)
            if len(tried) <= most:
                pages = tried
                break
        if pages:
            break
    if not pages:
        return None
    places: list = [None] * len(quiz["paper"]["questions"])
    for n, items in enumerate(pages):
        if n:
            p.add_page()
        _frame(p, code, n)
        name_y = NEXT_TOP + 2.0
        if n == 0:
            school_header(p, L["print"]["headerBox"], settings, quiz)
            if len(title.lines) == 1:
                p.put((LEFT + RIGHT) / 2, FIRST_TOP + title.pitch / 2, title.lines[0], title.mm, "middle", True, rtl=rtl)
            else:
                title.draw(p, edge, FIRST_TOP)
            name_y = FIRST_TOP + title.height + 4.0
            p.put(edge, name_y + 7.6, T["note"], 3.1, anchor, color=GREY, rtl=rtl)
        for label, a, b, w in ((T["name"], edge, LEFT + 58 if rtl else RIGHT - 58, 26 if rtl else 32),
                               (T["class"], LEFT + 53 if rtl else RIGHT - 53, LEFT if rtl else RIGHT, 13)):
            p.put(a, name_y, label, 3.8, anchor, True, rtl=rtl)
            p.set_draw_color("#000000")
            p.set_line_width(0.25)
            p.set_dash_pattern(0.4, 0.8)
            p.line(a + toward * w, name_y + 2, b, name_y + 2)
            p.set_dash_pattern()
        for y, item in items:
            if "section" in item:
                p.set_fill_color(BAND)
                p.rect(LEFT, y + 1.0, RIGHT - LEFT, item["section"].height + 1.6, "F", round_corners=True, corner_radius=1.4)
                item["section"].draw(p, edge + toward * 2, y + 1.8)
                continue
            stem = item["stem"]
            p.put(edge, y + stem.pitch / 2, f"{item['index'] + 1}.", stem.mm, anchor, True, rtl=rtl)
            stem.draw(p, edge + toward * NUMBER_W, y)
            bubbles = []
            for j, (text, x, top) in enumerate(item["options"]):
                cx, cy = x + toward * r, y + top + text.pitch / 2
                p.set_draw_color(RING)
                p.set_line_width(0.22)
                p.ellipse(cx - r, cy - r, 2 * r, 2 * r, "D")
                p.put(cx, cy, T["letters"][j], 2.2, "middle", color=LETTER)
                text.draw(p, x + toward * (2 * r + BUBBLE_GAP), y + top)
                bubbles.append([round(cx, 3), round(cy, 3)])
            places[item["index"]] = {"page": n + 1, "bubbles": bubbles}
            p.set_draw_color(HAIR)
            p.set_line_width(0.2)
            p.line(LEFT, y + item["height"] - 1.2, RIGHT, y + item["height"] - 1.2)
        if len(pages) > 1:
            p.put((LEFT + RIGHT) / 2, 288.5, f"{n + 1} / {len(pages)}", 3.2, "middle", color=GREY, rtl=False)
    return p.data(), {"code": code, "version": L["version"], "pages": len(pages), "questions": places}


# ---------- the printed layouts a test keeps ----------
def _like(a: dict, b: dict) -> bool:
    """The same question, perhaps with a corrected word; never one whose options changed places."""
    if a["kind"] != b["kind"]:
        return False
    x, y = ([squash(o).lower() for o in q.get("options") or []] for q in (a, b))
    if a["kind"] == "mcq" and x == y:
        return True
    return difflib.SequenceMatcher(None, norm(a["text"]), norm(b["text"])).ratio() >= 0.6 and not set(x) & {o for i, o in enumerate(y) if i >= len(x) or x[i] != o}


def _matches(a: dict, b: dict) -> bool:
    """Whether a copy printed with one layout is read right with the other."""
    return (a["version"], a["pages"], len(a["questions"])) == (b["version"], b["pages"], len(b["questions"])) and all(
        m["page"] == n["page"] and len(m["bubbles"]) == len(n["bubbles"]) and
        all(abs(p[k] - q[k]) < 0.2 for p, q in zip(m["bubbles"], n["bubbles"]) for k in (0, 1)) for m, n in zip(a["questions"], b["questions"]))


def has_signs(quiz: dict) -> bool:
    """Whether the paper holds a charge or a small letter (NH₄⁺, xⁿ). Version 1.1 had no glyph for them, so a line may break at
    another word now and its bubbles move: the layout of such a test is checked when the app starts."""
    drawn = [quiz.get("name") or "", *(s.get("name") or "" for s in quiz.get("sections") or [])]
    for q in quiz["paper"]["questions"]:
        drawn += [q["text"], *(q.get("options") or [])]
    return bool(re.search("[\u207a-\u207f\u2071\u208a-\u209c\u1d2c-\u1d6a\u2103]", " ".join(drawn)))


def sheets_of(quiz: dict, before: list[dict] | None, old: list[dict], new_code) -> list[dict]:
    """The test's `paperSheets` after a change. When the bubbles moved, the new layout gets a code of its own; the copies
    printed earlier stay readable while they ask the same questions in the same order."""
    asked = quiz["paper"]["questions"]
    if not before or len(before) != len(asked) or not all(_like(a, b) for a, b in zip(before, asked)):
        old = []
    made = make(quiz, {}, old[-1]["code"] if old else 0)
    if not made:
        return []
    if old and _matches(old[-1], made[1]):
        return old
    return [*old, {**made[1], "code": new_code()}][-KEEP:]
