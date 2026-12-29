import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

from gd import formula, graded_paper, pdf

CASES = json.loads(Path(__file__).with_name("formulas.json").read_text("utf-8"))


def test_formulas_are_read_from_the_left():
    for text, want in CASES.items():
        assert formula.isolate(text).replace("\u2066", "⟦").replace("\u2069", "⟧") == want
    assert formula.shown("−5") == "\u2066−5\u2069"


@pytest.mark.skipif(not shutil.which("node"), reason="the page's script runs in Node here")
def test_the_page_follows_the_same_cases():
    done = subprocess.run(["node", str(Path(__file__).with_name("formulas.js"))], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_formula_broken_between_two_lines_stays_one_in_both():
    text = "وفق المعادلة N₂ + 3H₂ ⇌ 2NH₃ عند الاتزان"
    for cut in [m.start() for m in re.finditer(" ", text)]:
        rows = formula.shown_lines(text, [text[:cut], text[cut + 1:]])
        assert [re.sub("[\u200f\u2066\u2069]", "", r) for r in rows] == [text[:cut], text[cut + 1:]]
        assert all(r.startswith("\u200f") and r.count("\u2066") == r.count("\u2069") for r in rows)
    first, second = formula.shown_lines(text, ["وفق المعادلة N₂ + 3H₂", "⇌ 2NH₃ عند الاتزان"])
    assert first.endswith("\u2066N₂ + 3H₂\u2069") and second.startswith("\u200f\u2066⇌ 2NH₃\u2069")


def test_the_marks_move_nothing_and_every_sign_has_a_glyph():
    p = pdf.Page()
    p.add_page()
    for text in CASES:
        assert abs(p.width(text, 4, True, True) - p.width(formula.shown(text), 4, True, True)) < 0.4
    fonts = [TTFont(f, lazy=True).getBestCmap() for f in pdf.FONTS.glob("*.ttf")]
    assert not [c for c in "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ₀₁₂₃₄₅₆₇₈₉₊₋₌ₓₙᵢ→←⇌≤≥≠±×÷√∞π∠°½¼℃" if not any(ord(c) in f for f in fonts)]


def test_a_test_with_charges_is_laid_out_again_only_if_its_bubbles_moved():
    quiz = {"name": "كيمياء", "code": 7, "language": "ar", "header": {}, "sections": [],
            "paper": {"questions": [{"kind": "mcq", "text": "ما شحنة NH₄⁺؟", "options": ["+1", "−1", "+2", "0"], "answer": 0} for _ in range(3)]}}
    assert graded_paper.has_signs(quiz)
    asked = quiz["paper"]["questions"]
    sheets = graded_paper.sheets_of(quiz, None, [], lambda: 41)
    assert graded_paper.sheets_of(quiz, asked, sheets, lambda: 42) is sheets
    moved = json.loads(json.dumps(sheets))
    moved[0]["questions"][2]["bubbles"][0][1] += 5
    again = graded_paper.sheets_of(quiz, asked, moved, lambda: 42)
    assert [s["code"] for s in again] == [41, 42]
