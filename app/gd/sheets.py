"""The printable answer sheets, one A4 page a student.

The frame the phone reads (corner markers, orientation mark, barcode with the test's code, ID bubbles) comes from
shared/sheet-layouts.json, and the question area from the test's own `sheet` (sheet_layout.py). The reader depends on
these exact positions and on pure black, so nothing here moves without a new layout version.
"""
from __future__ import annotations

import json
from functools import lru_cache

from . import formula
from .paths import LAYOUT
from .pdf import Page, school_header

STROKE, BOX, BAND, LETTER, SOFT = "#555555", "#5f5f5f", "#e6e6e6", "#a8a8a8", "#6b7280"
TEXT = {
    "ar": {"name": "الاسم", "class": "الفصل:", "code": "الرمز:", "id": "رقم الطالب", "key": "مفتاح الإجابة", "correct": "صحيح", "wrong": "خطأ",
           "rules": ("ظلّل دائرة واحدة لكل سؤال", "تظليلًا كاملًا بقلم رصاص داكن", "أو أزرق، وامسح الخطأ جيدًا."), "choices": "أبجد"},
    "en": {"name": "Name", "class": "Class:", "code": "Code:", "id": "Student ID", "key": "ANSWER KEY", "correct": "Correct", "wrong": "Wrong",
           "rules": ("Fill one circle per question", "completely with a dark pencil", "or blue pen. Erase mistakes."), "choices": "ABCD"},
}


@lru_cache(maxsize=1)
def layout() -> dict:
    return json.loads(LAYOUT.read_text(encoding="utf-8"))


def crc6(value: int, nbits: int, poly: int = 0x03) -> int:
    crc = 0
    for i in range(nbits - 1, -1, -1):
        top = (crc >> 5) & 1
        crc = (crc << 1) & 0x3F
        if top ^ ((value >> i) & 1):
            crc ^= poly
    return crc


def barcode(code: int, version: int = 0) -> list[int]:
    b = layout()["barcode"]
    if not (0 <= code < 1 << b["codeBits"] and 0 <= version < 1 << b["versionBits"]):
        raise ValueError("code out of range")
    payload = (code << b["versionBits"]) | version
    word = (payload << b["crcBits"]) | crc6(payload, b["codeBits"] + b["versionBits"], b["crcPoly"])
    return [(word >> (b["bits"] - 1 - i)) & 1 for i in range(b["bits"])]


def _black(p: Page, x, y, w, h) -> None:
    p.set_fill_color("#000000")
    p.rect(x - w / 2, y - h / 2, w, h, "F")


def _bubble(p: Page, x, y, r, filled=False, letter="", size=2.1) -> None:
    if filled:
        p.set_fill_color("#000000")
        p.ellipse(x - r, y - r, 2 * r, 2 * r, "F")
        return
    p.set_draw_color(STROKE)
    p.set_line_width(0.2)
    p.ellipse(x - r, y - r, 2 * r, 2 * r, "D")
    if letter:
        p.put(x, y, letter, size, "middle", color=LETTER)


def _cross(p: Page, x, y, kind) -> None:
    """The three wrong ways to mark, drawn: a tick, a cross and a dot."""
    p.set_draw_color("#000000")
    p.set_line_width(0.35)
    if kind == 0:
        p.line(x - 1, y, x - 0.3, y + 0.9)
        p.line(x - 0.3, y + 0.9, x + 1.1, y - 1)
    elif kind == 1:
        p.line(x - 0.9, y - 0.9, x + 0.9, y + 0.9)
        p.line(x - 0.9, y + 0.9, x + 0.9, y - 0.9)
    else:
        p.set_fill_color("#000000")
        p.ellipse(x - 0.5, y - 0.5, 1, 1, "F")


def draw(p: Page, quiz: dict, settings: dict, name: str = "", number: str = "", class_name: str = "", key: bool = False) -> None:
    L, T, rtl = layout(), TEXT["ar" if quiz.get("language") == "ar" else "en"], quiz.get("language") == "ar"
    P, r = L["print"], L["bubbleDiameterMm"] / 2
    p.add_page()
    school_header(p, P["headerBox"], settings, quiz)

    for x, y in L["markers"]["centers"]:
        _black(p, x, y, L["markers"]["sizeMm"], L["markers"]["sizeMm"])
    _black(p, *L["orientationMark"]["center"], L["orientationMark"]["sizeMm"], L["orientationMark"]["sizeMm"])
    for bit, (x, y) in zip(barcode(int(quiz["code"])), L["barcode"]["cells"]):
        if bit:
            _black(p, x, y, *L["barcode"]["cellMm"])

    nx0, ny0, nx1, ny1 = P["nameBox"]
    p.set_draw_color("#000000")
    p.set_line_width(0.3)
    p.rect(nx0, ny0, nx1 - nx0, ny1 - ny0)
    p.put(nx1 - 1.5 if rtl else nx0 + 1.5, ny0 + 2.6, T["name"], 2.3, "end" if rtl else "start", color=SOFT)
    p.put((nx0 + nx1) / 2, ny0 + (ny1 - ny0) * 0.62, T["key"] if key else name, 4.2, "middle", True, fit=nx1 - nx0 - 4)
    ix, iy = P["infoAt"]
    x, anchor = (ix + 30, "end") if rtl else (ix, "start")
    if class_name and rtl:
        p.put(x, iy - 4, f"{T['class']} {class_name}", 2.9, anchor, True, fit=32, rtl=True)
    elif class_name:                                     # the label and an Arabic class name must not mix
        p.put(x, iy - 4, T["class"], 2.9, anchor, True)
        p.put(x + 10.6, iy - 4, class_name, 2.9, anchor, fit=21.5)
    p.put(x, iy + 1.5, f"{T['code']} {quiz['code']}", 2.6, anchor, color=SOFT, rtl=rtl)
    p.put(x, iy + 6.3, formula.shown(quiz.get("name") or ""), 2.5, anchor, color=SOFT, fit=32)

    p.put(*P["idLabelAt"], T["id"], 2.8, "middle", True)
    by0, by1 = P["idBoxesY"]
    digits = "".join(c for c in str(number) if c in "0123456789")[:L["idDigits"]]
    for d, column in enumerate(L["idBubbles"]):
        cx = column[0][0]
        p.set_draw_color("#000000")
        p.set_line_width(0.25)
        p.rect(cx - 2.6, by0, 5.2, by1 - by0)
        if d < len(digits):
            p.put(cx, (by0 + by1) / 2, digits[d], 3.6, "middle", True)
        for v, (x, y) in enumerate(column):
            _bubble(p, x, y, r, d < len(digits) and int(digits[d]) == v, str(v), 2.0)

    tx, anchor = (190.0, "end") if rtl else (159.5, "start")
    top = L["idBubbles"][0][-1][1] + 11
    for i, line in enumerate(T["rules"]):
        p.put(tx, top + i * 4.2, line, 2.5, anchor)
    ey, sx = top + len(T["rules"]) * 4.2 + 3.5, 163.0 if rtl else 175.5
    p.put(tx, ey, T["correct"], 2.7, anchor, True)
    _bubble(p, sx, ey, r, True)
    p.put(tx, ey + 6, T["wrong"], 2.7, anchor, True)
    for k in range(3):
        _bubble(p, sx + k * 5.4, ey + 6, r)
        _cross(p, sx + k * 5.4, ey + 6, k)

    sheet = quiz["sheet"]
    for column in sheet["columns"]:
        for b in column["boxes"]:
            w = b["x1"] - b["x0"]
            p.set_fill_color(BAND)
            p.rect(b["x0"], b["y0"], w, b["titleY1"] - b["y0"], "F", round_corners=("TOP_LEFT", "TOP_RIGHT"), corner_radius=1.5)
            p.set_draw_color(BOX)
            p.set_line_width(0.25)
            p.line(b["x0"], b["titleY1"], b["x1"], b["titleY1"])
            p.set_line_width(0.3)
            p.rect(b["x0"], b["y0"], w, b["y1"] - b["y0"], "D", round_corners=True, corner_radius=1.5)
            p.put((b["x0"] + b["x1"]) / 2, (b["y0"] + b["titleY1"]) / 2, b["title"], 2.8, "middle", True, fit=w - 2)
            for q in range(b["from"], b["to"] + 1):
                row = sheet["questionBubbles"][q - 1]
                p.put(b["numberX"], row[0][1], q, 2.8, "start" if b["numberAnchorStart"] else "end", True)
                right = quiz["key"][q - 1] if key and q <= len(quiz["key"]) else ""
                for c, (x, y) in enumerate(row):
                    _bubble(p, x, y, r, L["choices"][c] in right, T["choices"][c])


def make(quiz: dict, settings: dict, people: list[dict], blanks: int = 0) -> bytes:
    """One page per person ({name, number, className}), then `blanks` pages to fill by hand."""
    p = Page(quiz.get("name") or "Gradal", quiz.get("language") == "ar")
    for one in people:
        draw(p, quiz, settings, one["name"], one["number"], one["className"])
    for _ in range(blanks if people or blanks else 1):
        draw(p, quiz, settings)
    return p.data()


def key_sheet(quiz: dict, settings: dict) -> bytes:
    p = Page(quiz.get("name") or "Gradal", quiz.get("language") == "ar")
    draw(p, quiz, settings, key=True)
    return p.data()
