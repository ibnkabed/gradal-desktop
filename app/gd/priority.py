"""Which students need the teacher first: fixed code on the class's papers, no AI.

Five signals, each with a cap so that none decides the order alone; the caps add up to 100.
"""
from __future__ import annotations

from . import skills
from .lang import tr
from .skills import half_up

WINDOW = 5                 # the class's latest tests looked at (a weak skill is followed further back)
MIN_TESTS = 2              # tests of the class, and papers of the student, needed to rank
COVERAGE = 50              # percent of the class graded before a test can count as missed


def tests_word(n: int, obj: bool = False) -> str:
    ar = ("اختبارًا واحدًا" if obj else "اختبار واحد") if n == 1 else "اختبارين" if n == 2 else \
        f"{n} اختبارات" if n <= 10 else f"{n} اختبارًا"
    return tr(ar, "one test" if n == 1 else f"{n} tests")


def in_a_row(n: int) -> str:
    return tr("اختبارين متتاليين" if n == 2 else f"{n} اختبارات متتالية" if n <= 10 else f"{n} اختبارًا متتاليًا",
              f"{n} tests in a row")


def papers_word(n: int) -> str:
    return tr("ورقة واحدة" if n == 1 else "ورقتين" if n == 2 else f"{n} أوراق", "one paper" if n == 1 else f"{n} papers")


def trend(percents: list) -> tuple[float, float]:
    """(how far the straight line through the percents falls, how far they lie from it on average)."""
    n = len(percents)
    if n < 2:
        return 0.0, 0.0
    middle, mean = (n - 1) / 2, sum(percents) / n
    slope = sum((i - middle) * (p - mean) for i, p in enumerate(percents)) / sum((i - middle) ** 2 for i in range(n))
    away = sum(abs(p - mean - slope * (i - middle)) for i, p in enumerate(percents)) / n
    return -slope * (n - 1), away


def longest_run(sid: str, tests: list[dict]) -> tuple | None:
    """The skill he has been weak in for the most tests in a row, up to the last test that asked it."""
    runs: dict[str, list] = {}
    for t in tests:
        paper = next((p for p in t["papers"] if p["id"] == sid), None)
        if not paper:
            continue
        for r in skills.results(t["items"], [paper]):
            run = runs.setdefault(r["key"], [r["skill"], 0, 0])
            if r["below"]:
                run[1], run[2] = run[1] + 1, run[2] + r["questions"]
            else:
                run[1] = run[2] = 0
    long = [r for r in runs.values() if r[1] >= 2 and r[2] >= skills.ENOUGH]
    return max(long, key=lambda r: r[1]) if long else None


def report(roster: list[dict], tests: list[dict]) -> dict:
    """tests, oldest first: {"items", "papers", "percents": {student id: percent}}."""
    out = {"tests": len(tests), "enough": len(tests) >= MIN_TESTS, "ranked": [], "steady": [], "unranked": []}
    complete = [bool(roster) and len(t["papers"]) * 100 >= COVERAGE * len(roster) for t in tests]
    start = max(0, len(tests) - WINDOW)
    for s in roster:
        sid = s["id"]
        taken = [i for i, t in enumerate(tests) if sid in t["percents"]]
        if len(taken) < MIN_TESTS or not out["enough"]:
            missed = sum(complete)
            why = (tr("لا ورقة له في ", "No paper in ") + tests_word(missed) if missed else tr("لم تُمسح له ورقة بعد", "No paper scanned yet")) \
                if not taken else tr(f"{papers_word(len(taken))} فقط", f"Only {papers_word(len(taken))}")
            out["unranked"].append({**s, "why": why})
            continue
        signals = []
        run = longest_run(sid, tests)
        if run:
            signals.append((min(35.0, run[1] * 10.0), tr(f"ضعيف في «{run[0]}» في {in_a_row(run[1])}", f"Weak in “{run[0]}” in {in_a_row(run[1])}")))
        recent = [tests[i]["percents"][sid] for i in taken if i >= start]
        n = papers_word(len(recent))
        fall, swing = trend(recent)
        if len(recent) >= 3 and fall >= 10 and recent[-1] < recent[0]:
            signals.append((min(20.0, fall * 0.8), tr(f"درجاته تنخفض: من {recent[0]}٪ إلى {recent[-1]}٪ في آخر {n} له",
                                                      f"Falling: from {recent[0]}% to {recent[-1]}% over the last {n}")))
        average = half_up(sum(recent) / len(recent)) if recent else 100
        if len(recent) >= MIN_TESTS and average < skills.PASS:
            signals.append((min(20.0, (skills.PASS - average) * 0.5), tr(f"متوسطه {average}٪ في آخر {n} له", f"Averages {average}% over the last {n}")))
        # tests held before his first paper are not his: he may have joined later
        missed = sum(1 for i in range(len(tests)) if i >= start and i > taken[0] and complete[i] and sid not in tests[i]["percents"])
        if missed:
            last = tests_word(len(tests) - start)
            signals.append((min(15.0, missed * 5.0), tr(f"لم يُسلّم {tests_word(missed, True)} من آخر {last}", f"Missed {tests_word(missed)} of the last {last}")))
        if len(recent) >= 4 and swing >= 10:
            signals.append((min(10.0, swing * 0.5), tr(f"درجاته متذبذبة: بين {min(recent)}٪ و{max(recent)}٪ في آخر {n} له",
                                                       f"Unsteady: between {min(recent)}% and {max(recent)}% over the last {n}")))
        if not signals:
            out["steady"].append(s)
            continue
        signals.sort(key=lambda x: -x[0])
        out["ranked"].append({**s, "score": round(sum(p for p, _ in signals), 1), "average": average, "reasons": [t for _, t in signals]})
    out["ranked"].sort(key=lambda r: (-r["score"], r["average"]))
    return out
