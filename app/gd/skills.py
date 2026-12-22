"""The skills to strengthen and the groups of the next lesson: fixed code on the scanned answers, no AI."""
from __future__ import annotations

import re
import unicodedata

from .grading import LETTERS, answer_at, is_correct, key_at

PASS = 60                # percent: below it a student is weak in the skill
ENOUGH = 3               # fewer questions than this are too few to judge a skill by
MAX_SKILL, MAX_REASON = 60, 140
CLASS_SHARE, CLASS_SHARES, CLASS_MIN = 40, (30, 40, 50, 60), 3
_SAME = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي", "ـ": None})


def half_up(x: float) -> int:
    return int(x + 0.5)


def percent(right: int, of: int) -> int:
    return half_up(100 * right / of) if of > 0 else 0


def norm(s: str) -> str:
    return re.sub(r"\W+", " ", str(s or "").lower()).strip()


def squash(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def key_of(s: str) -> str:
    """The same skill however it is spelled: no diacritics, one alef, no punctuation."""
    bare = "".join(c for c in str(s or "") if not unicodedata.category(c).startswith("M"))
    return norm(bare.translate(_SAME))


def canonical(text: str, known: list[str]) -> str:
    k = key_of(text)
    return next((x for x in known if key_of(x) == k), text)


def distinct(texts) -> list[str]:
    seen, out = set(), []
    for t in texts:
        k = key_of(t)
        if k and k not in seen:
            seen.add(k)
            out.append(t)
    return out


def items(quiz: dict) -> list[dict]:
    """Each question's skill, key and the reasons behind its wrong options: from the written questions, else from the
    teacher's ranges."""
    written = (quiz.get("paper") or {}).get("questions") or []
    out = []
    for i in range(int(quiz.get("questionCount") or 0)):
        one = {"skill": "", "key": key_at(quiz, i), "reasons": []}
        if written:
            if i < len(written):
                one.update(skill=written[i].get("skill") or "", reasons=written[i].get("reasons") or [])
        else:
            one["skill"] = next((r["name"] for r in quiz.get("skills") or [] if r["from"] <= i + 1 <= r["to"]), "")
        out.append(one)
    return out


def clean_ranges(ranges, count: int) -> list[dict]:
    out = []
    for r in ranges or []:
        name = squash(r.get("name"))[:MAX_SKILL]
        try:
            a, b = max(1, int(r.get("from") or 0)), min(count, int(r.get("to") or 0))
        except (TypeError, ValueError):
            continue
        if name and a <= b:
            out.append({"name": name, "from": a, "to": b})
    return sorted(out, key=lambda r: r["from"])


def overlap(ranges: list[dict]) -> tuple | None:
    """The first question that is in two ranges: (question, name, name)."""
    for a, b in zip(ranges, ranges[1:]):
        if b["from"] <= a["to"]:
            return b["from"], a["name"], b["name"]
    return None


def results(items_: list[dict], papers: list[dict]) -> list[dict]:
    """Each skill over the papers, weakest first; questions without a skill or not counted are left out."""
    if not papers:
        return []
    out = []
    for name in distinct(i["skill"] for i in items_ if i["key"]):
        k = key_of(name)
        asked = [n for n, i in enumerate(items_) if i["key"] and key_of(i["skill"]) == k]
        students = []
        for p in papers:
            answers = [answer_at(p, n) for n in asked]
            right = sum(is_correct(items_[n]["key"], a) for n, a in zip(asked, answers))
            students.append({"id": p["id"], "name": p["name"], "right": right, "questions": len(asked),
                             "blank": sum(not a for a in answers), "percent": percent(right, len(asked))})
        students.sort(key=lambda s: s["percent"])
        below = [s for s in students if s["percent"] < PASS]
        out.append({"skill": name, "key": k, "questions": len(asked), "students": students, "below": below,
                    "blank": sum(s["blank"] for s in students), "early": len(asked) < ENOUGH,
                    "percent": percent(sum(s["right"] for s in students), len(asked) * len(students))})
    return sorted(out, key=lambda r: r["percent"])


def class_wide(result: dict, share: int = CLASS_SHARE) -> bool:
    """A weakness of the class, to teach again to everyone: enough different students below the pass mark."""
    n = len(result["below"])
    return n >= CLASS_MIN and n * 100 >= share * len(result["students"])


def reason(item: dict, answer: str) -> str:
    if not item["key"] or len(answer) != 1 or answer in item["key"] or answer not in LETTERS:
        return ""
    i = LETTERS.index(answer)
    text = item["reasons"][i] if i < len(item["reasons"]) else ""
    return text if key_of(text) else ""


def groups(items_: list[dict], papers: list[dict], share: int = CLASS_SHARE) -> list[dict]:
    """The next lesson's groups: one per skill with students below the pass mark, weakest skill first, then one per
    mistake the same students made in two questions or more, largest group first."""
    out = [{"id": "s:" + r["key"], "skill": r["skill"], "mistake": "", "questions": r["questions"], "early": r["early"],
            "classWide": class_wide(r, share), "students": [{"id": s["id"], "name": s["name"]} for s in r["below"]]}
           for r in results(items_, papers) if r["below"]]
    made: dict[str, dict[str, set]] = {}
    for p in papers:
        for n, item in enumerate(items_):
            text = reason(item, answer_at(p, n))
            if text:
                made.setdefault(key_of(text), {}).setdefault(p["id"], set()).add(n)
    mistakes = []
    for text in distinct(t for i in items_ for t in i["reasons"]):
        repeated = {pid: q for pid, q in made.get(key_of(text), {}).items() if len(q) >= 2}
        if not repeated:
            continue
        asked = sorted(set().union(*repeated.values()))
        skills = [items_[n]["skill"] for n in asked if items_[n]["skill"]]
        names = distinct(skills)
        skill = max(names, key=lambda x: sum(key_of(s) == key_of(x) for s in skills)) if names else ""
        mistakes.append({"id": "m:" + key_of(text), "skill": skill, "mistake": text, "questions": len(asked), "early": False,
                         "classWide": False, "students": [{"id": p["id"], "name": p["name"]} for p in papers if p["id"] in repeated]})
    return out + sorted(mistakes, key=lambda g: -len(g["students"]))
