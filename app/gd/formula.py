"""Formulas inside Arabic text, as they are drawn.

A formula with Latin digits or letters is read from the left also inside an Arabic sentence: without this 12 − 5 shows as
5 − 12, and the point (−1, 5) with its sides swapped. A point, vector, set or matrix is one piece with its commas. The arrow
← stays outside: it is written between items read from the right. Only what is drawn passes through here; the stored text never
changes. The page (static/app.js) holds the same patterns and the same cases (tests/formulas.json).
"""
from __future__ import annotations

import re

PIECE = re.compile(r"""[⁻⁺][²³¹⁰⁴-⁹]+|(?:[(\[⟨\{](?=[^()\[\]⟨⟩\{\}]*[,،;]|[\[(])(?:[^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]|[(\[⟨\{][^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]*[)\]⟩\}])*[)\]⟩\}]|\|[^|\n\u0600-\u06ff←]*;[^|\n\u0600-\u06ff←]*\||[A-Za-z0-9½⅓⅔¼¾⅕-⅞√∛∜∫∑Σπσα∠~ℓ(\[|]|[²³¹⁰⁴-⁹₀-₉]+(?=[A-Za-z√])|[\-−+](?=[A-Za-z0-9(√]))(?:[(\[⟨\{](?=[^()\[\]⟨⟩\{\}]*[,،;]|[\[(])(?:[^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]|[(\[⟨\{][^()\[\]⟨⟩\{\}\n\u0600-\u060b\u060d-\u06ff←]*[)\]⟩\}])*[)\]⟩\}]|\|[^|\n\u0600-\u06ff←]*;[^|\n\u0600-\u06ff←]*\||[A-Za-z0-9√∛∜∫∑Σ∞πθλµμσαΩΔ∠∘≅∥→⇌~ℓ′`_)\]−+\-*×÷·=<>≤≥≠^°%/ ²³¹⁰⁴-⁹⁻⁺ⁿ₀-₉₋ₓᵢᵣᴬ½⅓⅔¼¾⅕-⅞\u200e]+|[(\[|]|(?<=[0-9])[.,:](?=[0-9]))*""")
SIGNS = re.compile(r"""[\-−+*×÷=<>≤≥≠^√∛∜∫∑Σ∠∘≅∥→⇌′`_/|⁺⁻ⁿ½⅓⅔¼¾⅕-⅞⟨\{]|°[CFK]|[(\[].*[,،;]""")
LEAD = re.compile(r"""^(?:[ =<>≤≥≠+×÷*·^/→⇌]|[\-−]\s)+""")
TRAIL = re.compile(r"""[ =<>≤≥≠+\-−*×÷·^/→⇌]+$""")
ARABIC, LATIN, WORD = re.compile("[\u0600-\u06ff]"), re.compile("[A-Za-z]"), re.compile("[A-Za-z0-9½⅓⅔¼¾⅕-⅞²³¹⁰⁴-⁹]")
RELATION, LETTER = re.compile("[=<>≤≥≠]"), re.compile("(?:^|[^\u0621-\u064a])[\u0621-\u064a][²³¹⁰⁴-⁹]*$")
# inside an equation read from the right, a number keeps its own sign, root, fraction and power
SIGNED = re.compile(r"""([=<>≤≥≠×÷*·(] ?)([\-−+](?:[0-9]*√[0-9]+|[0-9]+[½⅓⅔¼¾⅕-⅞]|[0-9]+[⁻⁺][²³¹⁰⁴-⁹]+|[0-9]+(?:[.,][0-9]+)?))(?![0-9]*[\u0621-\u064a])|([0-9]*√[0-9]+|[0-9]+[½⅓⅔¼¾⅕-⅞]|[0-9]+[⁻⁺][²³¹⁰⁴-⁹]+)""")
START, END, RTL = "\u2066", "\u2069", "\u200f"


def _right_to_left(f: str, before: str, after: str) -> bool:
    """Whether a run of numbers is a part of an equation with Arabic letters, which is read from the right: س + 5 = 6. Taken out of
    it, 5 = 6 would read as س + 6 = 5. After an equals sign, س = 12 − 5, the run is a whole of its own."""
    if LATIN.search(f):
        return False
    edges = (before[-1:], after[:1])
    relation = bool(RELATION.search(f))
    return any(e and (e in "+-−×÷*·/^" or relation and RELATION.match(e)) for e in edges) or relation and bool(LETTER.search(before)) and f[0] in "+-−"


def _numbers(f: str, before: str) -> str:
    edge = before[-1:] if before[-1:] in tuple("=<>≤≥≠×÷*·(") else ""
    return SIGNED.sub(rf"\1{START}\2\3{END}", edge + f)[len(edge):]


def _wrap(run: str, before: str, after: str) -> str:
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
        return _wrap(run[:c], before, run[c:] + after) + run[c] + _wrap(run[c + 1:], before + run[:c + 1], after)
    f = LEAD.sub("", TRAIL.sub("", run))
    if not WORD.search(f) or not SIGNS.search(f):
        return run
    at = run.index(f)
    end = at + len(f)
    if _right_to_left(f, (before + run[:at]).rstrip(" "), (run[end:] + after).lstrip(" ")):
        return run[:at] + _numbers(f, (before + run[:at]).rstrip(" ")) + run[end:]
    return run[:at] + START + f + END + run[end:]


def isolate(text: str) -> str:
    def one(m: re.Match) -> str:
        run, before, after = m[0], text[:m.start()], text[m.end():]
        # 10 + 2م stays as written: its last number belongs to the Arabic letter
        if not LATIN.search(run) and re.search("[0-9]$", run) and re.match("[\u0621-\u064a]", after):
            return _numbers(run, before.rstrip(" "))
        if run[0] in "⁻⁺":                    # the power of an Arabic letter, س⁻¹
            return START + run + END
        return _wrap(run, before, after)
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
