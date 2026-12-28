"""The corrected copy of a paper: its photo with the accepted answers ringed in green, the wrong ones in red, each
question's points and the mark. For the screen and as one PDF for a class."""
from __future__ import annotations

import io

from PIL import Image

from . import grading, graded_paper, sheets
from .lang import tr
from .pdf import Page

GREEN, RED, GREY = "#009e3d", "#db1414", "#737373"
W, H = 210.0, 297.0
POINTS_X = 201.0                           # in a question paper's margin, right of the corner markers


def sheet_of(quiz: dict, scan: dict) -> dict | None:
    """The printed layout of a question paper; None for an answer sheet."""
    code = scan.get("paperCode")
    return next((s for s in quiz.get("paperSheets") or [] if code and s["code"] == code), None)


def _photo(data: bytes | None, page: int, pages: int) -> bytes | None:
    """One page of a paper's photo; the pages of a question paper are under each other in it."""
    if not data or pages == 1:
        return data
    with Image.open(io.BytesIO(data)) as im:
        h, out = im.height // pages, io.BytesIO()
        im.crop((0, page * h, im.width, (page + 1) * h)).save(out, "JPEG", quality=85)
        return out.getvalue()


def _ring(p: Page, x: float, y: float, r: float, color: str) -> None:
    p.set_draw_color(color)
    p.set_line_width(0.5)
    p.ellipse(x - r, y - r, 2 * r, 2 * r, "D")


def draw(p: Page, quiz: dict, scan: dict, photo: bytes | None) -> int:
    """Adds the paper's page or pages; returns how many."""
    paper = sheet_of(quiz, scan)
    pages = paper["pages"] if paper else 1
    count, points = int(quiz["questionCount"]), grading.question_points(quiz, scan)
    r = (graded_paper if paper else sheets).layout()["bubbleDiameterMm"] / 2
    for n in range(pages):
        p.add_page()
        picture = _photo(photo, n, pages)
        if picture:
            p.image(io.BytesIO(picture), 0, 0, W, H)
        else:
            p.put(W / 2, 120, tr("صورة هذه الورقة غير متاحة", "No photo of this paper"), 4, "middle", color=GREY)
        rows = [(i, q["bubbles"]) for i, q in enumerate(paper["questions"]) if q["page"] == n + 1 and i < count] if paper else \
            list(enumerate(quiz["sheet"]["questionBubbles"][:count]))
        for i, bubbles in rows:
            key, answer = grading.key_at(quiz, i), grading.answer_at(scan, i)
            if key:
                for letter, (x, y) in zip(grading.LETTERS, bubbles):
                    if letter in key or letter in answer:
                        _ring(p, x, y, r + 0.85, GREEN if letter in key else RED)
            first, last = bubbles[0], bubbles[-1]
            x, y = (POINTS_X, first[1]) if paper else (last[0] + (1 if last[0] >= first[0] else -1) * (r + 2.1), last[1])
            p.put(x, y, points[i] if key else "—", 2.6, "middle", True, GREY if not key else GREEN if points[i] else RED)
        if n:
            continue
        earned, possible = grading.grade(quiz, scan)
        x, y, w, h = (86.0, 6.0, 38.0, 26.0) if paper else (157.0, 162.0, 38.0, 26.0)
        p.set_fill_color("#ffffff")
        p.set_draw_color(RED)
        p.set_line_width(0.6)
        p.rect(x, y, w, h, "DF", round_corners=True, corner_radius=2)
        p.put(x + w / 2, y + 4.5, "الدرجة" if quiz.get("language") == "ar" else "Score", 3.2, "middle", True, RED)
        p.put(x + w / 2, y + 12.8, f"{earned} / {possible}", 7, "middle", True, RED, fit=w - 3, rtl=False)
        p.put(x + w / 2, y + 21.2, f"{round(grading.percent(earned, possible))}%", 3.6, "middle", color=RED, rtl=False)
    return pages


def make(quiz: dict, papers: list[tuple[dict, bytes | None]]) -> bytes:
    p = Page(quiz["name"], quiz.get("language") == "ar")
    for scan, photo in papers:
        draw(p, quiz, scan, photo)
    return p.data()
