"""Grading, statistics and question analysis: fixed code, no AI."""
from __future__ import annotations

import statistics

from .store import parse_time

LETTERS = "ABCD"
ARABIC_LETTERS = "أبجد"


def num(x: float):
    return int(x) if float(x).is_integer() else round(float(x), 2)


def key_at(quiz: dict, i: int) -> str:
    key = quiz.get("key") or []
    return key[i] if i < len(key) else ""


def points_at(quiz: dict, i: int) -> float:
    points = quiz.get("points") or []
    return points[i] if i < len(points) else 1


def is_correct(key: str, answer: str) -> bool:
    """One letter that the key accepts. Two marked bubbles never earn."""
    return bool(key) and len(answer or "") == 1 and answer in key


def answer_at(scan: dict, i: int) -> str:
    answers = scan.get("answers") or []
    return answers[i] if i < len(answers) else ""


def question_points(quiz: dict, scan: dict) -> list:
    return [num(points_at(quiz, i)) if is_correct(key_at(quiz, i), answer_at(scan, i)) else 0
            for i in range(int(quiz.get("questionCount") or 0))]


def question_max(quiz: dict) -> list:
    """What each question is worth; 0 when it is not counted (an empty key)."""
    return [num(points_at(quiz, i)) if key_at(quiz, i) else 0 for i in range(int(quiz.get("questionCount") or 0))]


def grade(quiz: dict, scan: dict) -> tuple:
    return num(sum(question_points(quiz, scan))), num(sum(question_max(quiz)))


def percent(earned, possible) -> float:
    return round(100.0 * earned / possible, 1) if possible else 0.0


def counted(scans: list[dict]) -> list[dict]:
    """The newest paper of each student, plus every paper whose student is not known."""
    best, unknown = {}, []
    for s in scans:
        if s.get("deleted"):
            continue
        sid = s.get("studentId")
        if not sid:
            unknown.append(s)
        elif sid not in best or parse_time(s.get("scannedAt")) > parse_time(best[sid].get("scannedAt")):
            best[sid] = s
    return list(best.values()) + unknown


def stats(quiz: dict, scans: list[dict]) -> dict:
    percents = [percent(*grade(quiz, s)) for s in scans]
    bars = [0] * 10
    for p in percents:
        bars[min(9, int(p // 10))] += 1
    if not percents:
        return {"count": 0, "mean": None, "median": None, "high": None, "low": None, "passed": None, "bars": bars}
    return {"count": len(percents), "mean": round(statistics.fmean(percents), 1), "median": round(statistics.median(percents), 1),
            "high": max(percents), "low": min(percents),
            "passed": round(100 * sum(p >= 60 for p in percents) / len(percents)), "bars": bars}


def questions(quiz: dict, scans: list[dict]) -> list[dict]:
    """Each question: the share who got it right, how many chose each letter, and how well it tells strong students
    from weak ones (the top 27% minus the bottom 27%)."""
    ranked = sorted(scans, key=lambda s: grade(quiz, s)[0])
    group = max(1, round(len(ranked) * 0.27)) if ranked else 0
    low, high = ranked[:group], ranked[len(ranked) - group:]
    out = []
    for i in range(int(quiz.get("questionCount") or 0)):
        key = key_at(quiz, i)
        counts = {c: 0 for c in LETTERS} | {"blank": 0, "multi": 0}
        for s in scans:
            a = answer_at(s, i)
            counts["blank" if not a else "multi" if len(a) > 1 else a if a in LETTERS else "blank"] += 1

        def share(papers):
            return sum(is_correct(key, answer_at(s, i)) for s in papers) / len(papers)

        out.append({"question": i + 1, "key": key, "counts": counts,
                    "right": round(100 * share(scans)) if scans and key else None,
                    "tells": round(share(high) - share(low), 2) if len(scans) >= 4 and key else None})
    return out
