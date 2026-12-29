"""The three grade reports of a test, as Excel files and as PDFs: each section with the total, the total alone, and each
question with the total. A student with no paper keeps an empty row, never a zero.
"""
from __future__ import annotations

import io
import re

from . import formula, grading, roster
from .lang import tr
from .pdf import Page

KINDS = ("sections", "total", "questions")


def title_of(kind: str) -> str:
    return {"sections": tr("درجات الأقسام", "Grades by section"), "total": tr("المجموع", "Totals"),
            "questions": tr("درجات الأسئلة", "Grades by question")}[kind]


def quiz_classes(store, quiz: dict) -> list[dict]:
    """The test's classes; when none was chosen, every class with a student who has a paper."""
    classes = [c for c in store.all("classes") if c["id"] in (quiz.get("classIds") or [])]
    if not classes:
        sids = {s.get("studentId") for s in store.scans_of(quiz["id"])}
        ids = {c for st in store.all("students") if st["id"] in sids for c in st["classIds"]}
        classes = [c for c in store.all("classes") if c["id"] in ids]
    return sorted(classes, key=lambda c: (c.get("prefix") or 0, c["name"]))


def papers(store, quiz: dict) -> dict[str, dict]:
    return {s["studentId"]: s for s in grading.counted(store.scans_of(quiz["id"])) if s.get("studentId")}


def data(store, quiz: dict) -> dict:
    """What the reports are drawn from."""
    n, by = int(quiz["questionCount"]), papers(store, quiz)
    sections = [s for s in quiz.get("sections") or [] if 1 <= s["from"] <= s["to"] <= n]
    top = grading.question_max(quiz)

    def part(points, s):
        return grading.num(sum(points[s["from"] - 1:s["to"]]))
    classes = []
    for c in quiz_classes(store, quiz):
        rows = []
        for st in roster.students_of(store, c):
            points = grading.question_points(quiz, by[st["id"]]) if st["id"] in by else None
            rows.append({"id": st["id"], "number": st["gradalId"], "name": st["name"], "points": points,
                         "sections": [part(points, s) for s in sections] if points else None,
                         "total": grading.num(sum(points)) if points is not None else None})
        classes.append({"id": c["id"], "name": c["name"], "students": rows})
    return {"name": quiz["name"], "code": quiz["code"], "max": grading.num(sum(top)), "questions": n, "classes": classes,
            "sections": [{"name": s["name"], "max": part(top, s)} for s in sections]}


def rows(d: dict, kind: str, cls: dict) -> list[list]:
    middle = {"sections": [f"{s['name']} ({s['max']})" for s in d["sections"]], "total": [], "questions": list(range(1, d["questions"] + 1))}[kind]
    out = [[tr("الرقم", "ID"), tr("اسم الطالب", "Student"), *middle, f"{tr('المجموع', 'Total')} ({d['max']})"]]
    for s in cls["students"]:
        values = {"sections": s["sections"], "total": [], "questions": s["points"]}[kind]
        out.append([int(s["number"]) if s["number"].isdigit() else s["number"], s["name"],
                    *(values if values is not None else [None] * len(middle)), s["total"]])
    return out


def excel(d: dict, kind: str) -> bytes:
    """Plain numbers, not formulas: a phone's preview does not calculate. It prints on A4 as it is."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    book, used = Workbook(), set()
    book.remove(book.active)
    side = Side(style="thin", color="999999")
    for cls in d["classes"] or [{"name": d["name"], "students": []}]:
        base = re.sub(r"[\[\]:*?/\\]", "-", cls["name"]).strip(" '")[:28] or "Sheet"
        name, k = base, 2
        while name.lower() in used:
            name, k = f"{base[:25]} {k}", k + 1
        used.add(name.lower())
        ws = book.create_sheet(name)
        ws.sheet_view.rightToLeft = tr("ar", "en") == "ar"
        for i, row in enumerate(rows(d, kind, cls), 1):
            for j, value in enumerate(row, 1):
                cell = ws.cell(i, j, value)
                if isinstance(value, str) and value[:1] in "=+-@":
                    cell.data_type = "s"                 # a name is text, never a formula
                cell.font = Font(name="Arial", size=11, bold=i == 1 or j == len(row))
                cell.alignment = Alignment(horizontal="center", vertical="center")
                cell.border = Border(left=side, right=side, top=side, bottom=side)
                if i == 1:
                    cell.fill = PatternFill("solid", fgColor="E8EDF4")
        last = ws.max_column
        for col in range(1, last + 1):
            ws.column_dimensions[ws.cell(1, col).column_letter].width = \
                8 if col == 1 else 34 if col == 2 else 14 if col == last else 5 if kind == "questions" else 18
        ws.freeze_panes = "C2"
        ws.page_setup.paperSize, ws.page_setup.orientation = 9, "landscape" if kind == "questions" else "portrait"
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = "1:1"
        ws.oddHeader.center.text = f"{d['name']} - {cls['name']} - {title_of(kind)}".replace("&", "&&")
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def pdf(d: dict, kind: str) -> bytes:
    rtl, wide = tr("ar", "en") == "ar", kind == "questions"
    p = Page(f"{d['name']} - {title_of(kind)}", rtl, wide)
    W, H, M, ROW = (297, 210, 10, 6.4) if wide else (210, 297, 12, 7.2)
    for cls in d["classes"] or [{"name": "", "students": []}]:
        table = rows(d, kind, cls)
        n = len(table[0]) - 3
        total = 24 if not wide else 19
        name = {"sections": max(48, W - 2 * M - 14 - total - 30 * n), "total": 110, "questions": 52}[kind]
        middle = (W - 2 * M - 14 - total - name) / n if n else 0
        widths = [14, name] + [middle] * n + [total]
        full = sum(widths)
        per = int((H - 2 * M - 14 - 9) // ROW)
        body = table[1:]
        pages = [body[i:i + per] for i in range(0, len(body), per)] or [[]]
        for number, chunk in enumerate(pages, 1):
            p.add_page()
            p.put(W / 2, M + 3, formula.shown(f"{d['name']} ({d['code']})"), 4.6, "middle", True, fit=W - 2 * M)
            sub = f"{cls['name']} — {title_of(kind)}" + (f" — {number}/{len(pages)}" if len(pages) > 1 else "")
            p.put(W / 2, M + 9, sub, 3.4, "middle", color="#444444", fit=W - 2 * M)
            y = M + 14
            for i, row in enumerate([table[0], *chunk]):
                h = 9 if i == 0 else ROW
                x = (W + full) / 2 if rtl else (W - full) / 2
                for j, (value, w) in enumerate(zip(row, widths)):
                    left = x - w if rtl else x
                    p.set_draw_color("#999999")
                    p.set_line_width(0.15)
                    p.set_fill_color("#e8edf4" if i == 0 else "#ffffff")
                    p.rect(left, y, w, h, "DF")
                    if value is not None:
                        size = 2.4 if wide and 2 <= j < len(row) - 1 else 3.2
                        p.put(left + w / 2, y + h / 2, value, size, "middle", i == 0 or j == len(row) - 1, fit=w - (0.4 if wide else 2))
                    x = left if rtl else x + w
                y += h
    return p.data()
