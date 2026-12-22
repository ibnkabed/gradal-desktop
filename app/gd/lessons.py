"""The next lesson of one group: a 10-minute activity, two exercises and a 5-question follow-up quiz, from the teacher's
own provider. Only the skill, the mistake, the group's size, the grade and the subject are sent: never a name, a number
or an answer.
"""
from __future__ import annotations

import re

from . import exam
from .lang import UserError, tr
from .skills import norm

MINUTES, EXERCISES, QUIZ = 10, 2, 5
SHAPE = ('{"activity":"...","exercises":[{"text":"...","answer":"..."},{"text":"...","answer":"..."}],'
         '"quiz":[{"type":"mcq","text":"...","options":["...","...","...","..."],"answer":0}]}')


def messages(skill: str, mistake: str, size: int, grade: str, subject: str, language: str) -> list[dict]:
    if language == "ar":
        system = ("أنت معلم خبير تجهّز جزءًا قصيرًا من الحصة القادمة لمجموعة طلاب تحتاج إلى تعزيز مهارة واحدة، بالعربية الفصحى السليمة "
                  f"وبما يناسب الصف والمادة. اكتب: نشاطًا واحدًا مدته {MINUTES} دقائق بخطوات قصيرة مرقّمة كل خطوة في سطر، بأدوات الصف المعتادة، "
                  "ويعالج الخطأ إن ذُكر؛ وتمرينين متدرجين مع إجابة كل منهما؛ "
                  f"واختبار متابعة من {QUIZ} أسئلة اختيار من متعدد مختلفة، لكل سؤال أربعة بدائل مختلفة وقصيرة واحد منها فقط صحيح، "
                  "ولا «جميع ما سبق» ولا «لا شيء مما سبق». تحقّق من صحة كل إجابة قبل كتابتها. "
                  "أعد JSON فقط بهذا الشكل: " + SHAPE + " حيث answer في quiz رقم البديل الصحيح من 0 إلى 3.")
        user = f"المادة: {subject or '-'}. الصف: {grade or '-'}. عدد طلاب المجموعة: {size}.\nالمهارة: {skill or '-'}"
        user += f"\nالخطأ المتكرر: {mistake}" if mistake else ""
    else:
        system = ("You are an experienced school teacher preparing a short part of the next lesson for a group of students who need to "
                  "strengthen one skill, in clear correct English that suits the grade and the subject. Write: one "
                  f"{MINUTES}-minute activity in short numbered steps, one step per line, with ordinary classroom tools, treating the mistake "
                  "if one is given; two graded exercises, each with its answer; and a follow-up quiz of "
                  f"{QUIZ} different multiple-choice questions, each with four different, short options and exactly one correct, never "
                  "'all/none of the above'. Check every answer before you write it. Return JSON only, shaped: " + SHAPE +
                  " where answer in quiz is the index 0-3 of the correct option.")
        user = f"Subject: {subject or '-'}. Grade: {grade or '-'}. Students in the group: {size}.\nSkill: {skill or '-'}"
        user += f"\nRepeated mistake: {mistake}" if mistake else ""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def plain(v) -> str:
    s = "\n".join(str(x) for x in v) if isinstance(v, list) else "" if v is None or isinstance(v, dict) else str(v)
    s = re.sub(r"[ \t]+", " ", re.sub(r"\*\*|__|`", "", s))
    return re.sub(r"\n{3,}", "\n\n", s).strip()[:2000]


def add(reply: str, draft: dict) -> dict:
    """The draft with what this reply adds; a second reply fills what the first missed."""
    d = exam.parse_json(reply)
    draft["activity"] = draft["activity"] or plain(d.get("activity"))
    if len(draft["exercises"]) < EXERCISES:
        read = [{"text": plain(e.get("text")), "answer": plain(e.get("answer"))} for e in d.get("exercises") or [] if isinstance(e, dict)]
        read = [e for e in read if e["text"]][:EXERCISES]
        draft["exercises"] = max(draft["exercises"], read, key=len)
    seen = {norm(q["text"]) for q in draft["quiz"]}
    for raw in d.get("quiz") or []:
        q = exam.clean({**raw, "type": "mcq"}) if isinstance(raw, dict) else None
        if q and len(draft["quiz"]) < QUIZ and norm(q["text"]) not in seen:
            seen.add(norm(q["text"]))
            q["reasons"] = []
            draft["quiz"].append(q)
    return draft


def make(ai, group: dict, quiz: dict) -> dict:
    header = quiz.get("header") or {}
    ask = messages(group["skill"], group["mistake"], len(group["students"]), header.get("grade", ""), header.get("subject", ""), quiz["language"])
    draft = {"activity": "", "exercises": [], "quiz": []}
    for _ in range(3):
        add(ai.chat(ask)[0], draft)
        if draft["activity"] and len(draft["exercises"]) == EXERCISES and len(draft["quiz"]) == QUIZ:
            exam.balance(draft["quiz"])
            return draft
    raise UserError(tr("لم يصل نشاط كامل. جرّب مرة أخرى أو مزوّدًا آخر.", "No complete activity arrived. Try again or use another provider."))


def title(lesson: dict, language: str) -> str:
    """Printed on the students' paper too, so it names the skill and never the mistake."""
    name = "ورقة متابعة" if language == "ar" else "Follow-up"
    return f"{name}: {lesson['skill']}" if lesson.get("skill") else name
