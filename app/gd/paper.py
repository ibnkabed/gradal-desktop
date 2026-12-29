"""The question paper, its answer model, and the follow-up paper of a group: A4 PDFs that need no Word."""
from __future__ import annotations

import re

from . import formula, lessons
from .pdf import Page, school_header

LEFT, RIGHT, TOP, BOTTOM = 12.0, 198.0, 12.0, 283.0
BODY, LEAD = 4.05, 1.45                    # 11.5 pt; line height
TEXT = {
    "ar": {"name": "اسم الطالب:", "class": "الفصل:", "note": "أجب في ورقة الإجابة بتظليل دائرة واحدة لكل سؤال.", "model": "نموذج الإجابة",
           "end": "انتهت الأسئلة، بالتوفيق", "letters": "أبجد", "tf": ("صح", "خطأ"), "teacher": "نسخة المعلم", "mistake": "الخطأ المتكرر:",
           "activity": f"نشاط {lessons.MINUTES} دقائق", "exercises": "التمارين", "answer": "الإجابة:", "quiz": "اختبار المتابعة"},
    "en": {"name": "Student's name:", "class": "Class:", "note": "Answer on the answer sheet: fill one circle per question.", "model": "Answer key",
           "end": "End of the questions. Good luck!", "letters": "ABCD", "tf": ("True", "False"), "teacher": "Teacher's copy", "mistake": "Repeated mistake:",
           "activity": f"{lessons.MINUTES}-minute activity", "exercises": "Exercises", "answer": "Answer:", "quiz": "Follow-up quiz"},
}


class Flow:
    """Writes down the page and starts a new one when a block does not fit. x runs from the reading side."""

    def __init__(self, title: str, rtl: bool):
        self.p, self.rtl, self.y = Page(title, rtl), rtl, TOP
        self.p.add_page()

    def room(self, h: float) -> None:
        if self.y + h > BOTTOM:
            self.p.add_page()
            self.y = TOP

    def text(self, value: str, indent: float = 0, width: float = 0, mm: float = BODY, bold: bool = False, y: float | None = None,
             color: str = "#000000") -> float:
        """A wrapped paragraph `indent` from the reading side; returns its height without moving down."""
        width = width or RIGHT - LEFT - indent
        at = self.y if y is None else y
        x, anchor = (RIGHT - indent, "end") if self.rtl else (LEFT + indent, "start")
        n = 0
        for part in str(value).split("\n"):
            lines = [line.strip() for line in self.p.lines(part, width, mm, bold, self.rtl)]
            for line in formula.shown_lines(part, lines) if self.rtl and not re.fullmatch(r"\d+\.", part) else lines:
                self.p.put(x, at + mm * LEAD * (n + 0.5), line, mm, anchor, bold, color, rtl=self.rtl)
                n += 1
        return n * mm * LEAD

    def height(self, value: str, width: float, mm: float = BODY, bold: bool = False) -> float:
        return sum(len(self.p.lines(part, width, mm, bold, self.rtl)) for part in str(value).split("\n")) * mm * LEAD

    def note(self, value: str, bold: bool = False) -> None:
        h = self.height(value, RIGHT - LEFT - 6, 3.5, bold) + 2.6
        self.room(h + 3)
        self.p.set_draw_color("#000000")
        self.p.set_fill_color("#f2f2f2")
        self.p.set_line_width(0.25)
        self.p.rect(LEFT, self.y, RIGHT - LEFT, h, "DF", round_corners=True, corner_radius=2)
        self.text(value, 3, RIGHT - LEFT - 6, 3.5, bold, self.y + 1.3)
        self.y += h + 3

    def title(self, value: str, keep: float = 22) -> None:
        self.room(keep)                                  # never alone at the foot of a page
        self.y += 1.5
        self.p.set_fill_color("#e6e6e6")
        self.p.rect(LEFT, self.y, RIGHT - LEFT, 7.6, "F", round_corners=True, corner_radius=1.5)
        self.text(value, 2, 0, 4.05, True, self.y + 0.9)
        self.y += 9.6

    def student_line(self, with_class: bool, T: dict) -> None:
        parts = [(T["name"], 0.0, 126.0)] + ([(T["class"], 132.0, 54.0)] if with_class else [])
        for label, start, w in parts:
            self.text(label, start, w, 3.7)
            a = RIGHT - start - w if self.rtl else LEFT + start
            self.p.set_draw_color("#000000")
            self.p.set_line_width(0.2)
            self.p.set_dash_pattern(0.4, 0.8)
            self.p.line(a, self.y + 6, a + w, self.y + 6)
            self.p.set_dash_pattern()
        self.y += 9

    def question(self, n: int, q: dict, T: dict, mark: bool) -> None:
        options = q["options"] if q["kind"] == "mcq" else list(T["tf"])
        wide = RIGHT - LEFT - 8
        longest = max(self.p.width(f"{o}", BODY, True, self.rtl) for o in options) + 8
        columns = 4 if longest <= wide / 4 - 3 else 2 if longest <= wide / 2 - 3 else 1
        cell = wide / columns
        rows = [options[i:i + columns] for i in range(0, len(options), columns)]
        heights = [max(self.height(o, cell - 9, bold=True) for o in row) for row in rows]
        head = self.height(q["text"], wide, bold=True)
        self.room(head + sum(heights) + 5)
        self.text(f"{n}.", 0, 8, bold=True)
        self.y += self.text(q["text"], 8, wide, bold=True) + 0.8
        i = 0
        for row, h in zip(rows, heights):
            for k, option in enumerate(row):
                right = mark and i == q["answer"]
                at = 8 + k * cell
                self.text(f"{T['letters'][i]})", at, 6, bold=True)
                used = self.text(option, at + 6, cell - 9, bold=right)
                if right:
                    a = RIGHT - at - cell + 2 if self.rtl else LEFT + at - 1.5
                    self.p.set_draw_color("#000000")
                    self.p.set_line_width(0.4)
                    self.p.rect(a, self.y - 0.2, cell - 0.5, used + 0.4, "D", round_corners=True, corner_radius=1.2)
                i += 1
            self.y += h
        self.y += 1.8
        self.p.set_draw_color("#dddddd")
        self.p.set_line_width(0.2)
        self.p.line(LEFT, self.y, RIGHT, self.y)
        self.y += 1.8


def _start(title: str, quiz: dict, settings: dict) -> tuple[Flow, dict]:
    rtl = quiz.get("language") == "ar"
    f = Flow(title, rtl)
    school_header(f.p, (LEFT, TOP, RIGHT, TOP + 23), settings, quiz)
    f.y = TOP + 26
    if rtl:
        f.p.put((LEFT + RIGHT) / 2, f.y + 2.5, formula.shown(title), 4.4, "middle", True, fit=RIGHT - LEFT)
        f.y += 8
    return f, TEXT["ar" if rtl else "en"]


def make(quiz: dict, settings: dict, mark: bool = False) -> bytes:
    """The question paper, or the answer model when `mark`."""
    f, T = _start(quiz["name"], quiz, settings)
    if mark:
        f.note(f"{T['model']} — {quiz['name']} ({quiz['code']})", True)
    else:
        f.student_line(True, T)
        f.note(T["note"])
    names = {s["from"]: s["name"] for s in quiz.get("sections") or []}
    for n, q in enumerate(quiz["paper"]["questions"], 1):
        if n in names:
            f.title(names[n])
        f.question(n, q, T, mark)
    f.room(8)
    f.p.put((LEFT + RIGHT) / 2, f.y + 4, T["end"], 3.9, "middle", True)
    return f.p.data()


def lesson(record: dict, quiz: dict, settings: dict, teacher: bool) -> bytes:
    """A group's paper. The students' copy has the exercises and the quiz, without the answers or the mistake; the
    teacher's adds the activity and the answers. Neither names a student."""
    name = lessons.title(record, quiz["language"])
    f, T = _start(name, {**quiz, "name": name}, settings)
    if teacher:
        f.note(T["teacher"] + (f" — {T['mistake']} {record['mistake']}" if record.get("mistake") else ""), True)
        f.title(T["activity"])
        for line in record["activity"].split("\n"):
            f.room(f.height(line, RIGHT - LEFT))
            f.y += f.text(line)
    else:
        f.student_line(False, T)
    f.title(T["exercises"], 40)
    for n, e in enumerate(record["exercises"], 1):
        f.room(f.height(e["text"], RIGHT - LEFT - 8) + 24)
        f.text(f"{n}.", 0, 8, bold=True)
        f.y += f.text(e["text"], 8) + 1
        if teacher:
            f.y += f.text(f"{T['answer']} {e['answer']}", 8, bold=True) + 2
        else:
            f.y += 22
    f.title(T["quiz"])
    for n, q in enumerate(record["quiz"], 1):
        f.question(n, q, T, teacher)
    return f.p.data()
