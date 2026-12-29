"""Formulas inside Arabic text, as they are drawn.

A formula with Latin digits or letters is read from the left also inside an Arabic sentence: without this 12 − 5 shows as
5 − 12, and the point (−1, 5) with its sides swapped. A point, vector, set or matrix is one piece with its commas. The arrow
← stays outside: it is written between items read from the right. Only what is drawn passes through here; the stored text never
changes. The page (static/app.js) holds the same patterns and the same cases (tests/formulas.json).
"""
from __future__ import annotations

import re

PIECE = re.compile(r"""(?:[(\[⟨\{](?=[^()\[\]⟨⟩\{\}]*[,،;]|[\[(])(?:[^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]|[(\[⟨\{][^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]*[)\]⟩\}])*[)\]⟩\}]|\|[^|\n\u0600-\u06ff←]*;[^|\n\u0600-\u06ff←]*\||[A-Za-z0-9½⅓⅔¼¾⅕-⅞√∛∜∫∑Σπσα∠~ℓ(\[|]|[²³¹⁰⁴-⁹₀-₉]+(?=[A-Za-z√])|[\-−+](?=[A-Za-z0-9(√]))(?:[(\[⟨\{](?=[^()\[\]⟨⟩\{\}]*[,،;]|[\[(])(?:[^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]|[(\[⟨\{][^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]*[)\]⟩\}])*[)\]⟩\}]|\|[^|\n\u0600-\u06ff←]*;[^|\n\u0600-\u06ff←]*\||[A-Za-z0-9√∛∜∫∑Σ∞πθλµμσαΩΔ∠∘≅∥→⇌~ℓ′`_)\]−+\-*×÷·=<>≤≥≠^°%/ ²³¹⁰⁴-⁹⁻⁺ⁿ₀-₉₋ₓᵢᵣᴬ½⅓⅔¼¾⅕-⅞\u200e]+|[(\[|]|(?<=[0-9])[.,:](?=[0-9]))*""")
SIGNS = re.compile(r"""[\-−+*×÷=<>≤≥≠^√∛∜∫∑Σ∠∘≅∥→⇌′`_/|⁺⁻ⁿ½⅓⅔¼¾⅕-⅞⟨\{]|[(\[].*[,،;]""")
LEAD = re.compile(r"""^(?:[ =<>≤≥≠+×÷*·^/→⇌]|[\-−]\s)+""")
TRAIL = re.compile(r"""[ =<>≤≥≠+\-−*×÷·^/→⇌]+$""")
ARABIC, LATIN, WORD = re.compile("[\u0600-\u06ff]"), re.compile("[A-Za-z]"), re.compile("[A-Za-z0-9½⅓⅔¼¾⅕-⅞]")
START, END, RTL = "\u2066", "\u2069", "\u200f"


def _wrap(run: str) -> str:
    opened, cut = [], None
    for i, c in enumerate(run):
        if c in "([":
            opened.append(i)
        elif c in ")]":
            if not opened:
                cut = i
                break
            opened.pop()
    cuts = [x for x in (cut, opened[0] if opened else None) if x is not None]
    if cuts:                                  # a bracket whose partner is outside stays outside
        c = min(cuts)
        return _wrap(run[:c]) + run[c] + _wrap(run[c + 1:])
    f = LEAD.sub("", TRAIL.sub("", run))
    if not WORD.search(f) or not SIGNS.search(f):
        return run
    at = run.index(f)
    return run[:at] + START + f + END + run[at + len(f):]


def isolate(text: str) -> str:
    def one(m: re.Match) -> str:
        run, after = m[0], text[m.end():m.end() + 1]
        # 10 + 2م stays as written: its last number belongs to the Arabic letter
        return run if not LATIN.search(run) and re.search("[0-9]$", run) and re.match("[\u0621-\u064a]", after) else _wrap(run)
    return PIECE.sub(one, text)


def shown(text: str) -> str:
    """One line of an Arabic page as it is drawn: Arabic with its formulas kept whole, or a line with no Arabic read from the left."""
    if not text.strip():
        return text
    return RTL + isolate(text) if ARABIC.search(text) else START + text + END


def shown_lines(text: str, lines: list[str]) -> list[str]:
    """The lines `text` was broken into, each as it is drawn: a formula broken between two lines stays a formula in both.
    The marks have no width, so nothing moves."""
    marked, i, inside, out = shown(text), 0, False, []
    for line in lines:
        row = (RTL if marked[:1] == RTL else "") + (START if inside else "")
        for c in line:
            while i < len(marked) and marked[i] != c:
                if marked[i] in (START, END):
                    inside = marked[i] == START
                    row += marked[i]
                i += 1                         # a space the line was broken at
            row, i = row + c, i + 1
        if inside and marked[i:i + 1] == END:
            i, inside, row = i + 1, False, row + END
        out.append(row + (END if inside else ""))
    return out
