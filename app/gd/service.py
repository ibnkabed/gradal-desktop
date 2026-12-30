"""Everything the window and the phones ask for. Each public `do_...` method is one command of the window (server.py
calls it by name with the JSON it was sent) and returns JSON."""
from __future__ import annotations

import base64
import io
import json
import logging
import os
import re
import subprocess
import sys
import threading
import zipfile
from datetime import date, timedelta
from pathlib import Path

from . import books, corrected, exam, graded_paper, grading, lang, lessons, paper, paths, priority, reports, roster, sheet_layout, sheets, skills
from .ai import AI, PROVIDERS
from .lang import UserError, tr
from .store import Store, iso, new_id, now_dt, now_iso, parse_time, valid_id
from .sync import Sync

log = logging.getLogger("gd.service")
MAX_IMAGE = 4 << 20


def _int(v, default=0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def safe_name(text: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", str(text or "")).strip(" .")[:80].strip(" .") or "Gradal"


class Service:
    def __init__(self, store: Store, ai: AI | None = None, documents: Path | None = None):
        self.store, self.ai = store, ai or AI(store)
        self.documents = documents or paths.documents()
        self.window = None                                # the window: file dialogs, show, hide
        self.wanted = ""                                  # what the tray asked the window to open
        self.new_papers, self.on_change = 0, None         # papers phones brought that were not looked at yet
        self.autostart = None                             # turns opening at sign-in on or off
        self.opens = True                                 # tests write files without opening them
        self.job = {"running": False, "text": "", "error": "", "quizId": ""}
        self.job_stop = False
        if not store.settings["language"]:
            store.settings["language"] = lang.system_language()
            if store.settings["language"] != "ar":           # the Saudi header is only a start for Arabic computers
                store.settings.update(schoolLines=[""] * 4, ministryLogo=False)
            store.save()
        lang.set_language(store.settings["language"])
        self._lay_out_papers()
        self.sync = Sync(self)

    # ---------- helpers ----------
    def _quiz(self, body: dict) -> dict:
        quiz = self.store.get("quizzes", body.get("quizId") or body.get("id"))
        if not quiz:
            raise UserError(tr("الاختبار غير موجود", "The test was not found"))
        return quiz

    def _saved(self, **extra) -> dict:
        self.store.save()
        return {"ok": True, **extra}

    def _new_code(self) -> int:
        import secrets
        used = {q.get("code") for q in self.store.data["quizzes"]} | {s["code"] for q in self.store.data["quizzes"] for s in q.get("paperSheets") or []}
        while True:
            code = 1000 + secrets.randbelow(9000)
            if code not in used or len(used) >= 8900:
                return code

    def _lay_out_papers(self) -> None:
        """Tests written before the self-grading paper, or printed in an older layout, get today's."""
        changed = False
        for q in self.store.all("quizzes"):
            asked = (q.get("paper") or {}).get("questions")
            sheets_now = q.get("paperSheets") or []
            if asked and ("paperSheets" not in q or (sheets_now and (sheets_now[-1]["version"] != graded_paper.layout()["version"] or graded_paper.has_signs(q)))):
                made = graded_paper.sheets_of(q, asked, sheets_now, self._new_code)
                if made != q.get("paperSheets"):
                    q["paperSheets"] = made
                    self.store.touch(q)
                    changed = True
        if changed:
            self.store.save()

    def _class_names(self, quiz: dict) -> list[str]:
        by = {c["id"]: c["name"] for c in self.store.all("classes")}
        return [by[c] for c in quiz.get("classIds") or [] if c in by]

    def _year_of(self, quiz: dict) -> str:
        """The past year a test belongs to: the one its classes were all closed in; "" for a running one."""
        classes = [c for c in self.store.all("classes") if c["id"] in (quiz.get("classIds") or [])]
        return classes[0]["archived"] if classes and all(c.get("archived") for c in classes) else ""

    def _papers(self, quiz: dict, class_id: str = "") -> list[dict]:
        """The counted papers with their students; with a class, only its students'."""
        students = {s["id"]: s for s in self.store.all("students")}
        out = []
        for scan in grading.counted(self.store.scans_of(quiz["id"])):
            st = students.get(scan.get("studentId"))
            if class_id and (not st or class_id not in st["classIds"]):
                continue
            out.append({"scan": scan, "student": st})
        return out

    def _skill_papers(self, quiz: dict, class_id: str = "") -> list[dict]:
        return [{"id": p["student"]["id"], "name": p["student"]["name"], "answers": p["scan"].get("answers") or []}
                for p in self._papers(quiz, class_id) if p["student"]]

    # ---------- the window's picture of everything ----------
    def do_state(self, _body=None) -> dict:
        s = self.store
        students = s.all("students")
        active = [x for x in students if x.get("active") and not x.get("archived")]
        by_quiz: dict[str, list] = {}
        for scan in s.all("scans"):
            by_quiz.setdefault(scan.get("quizId"), []).append(scan)
        quizzes = []
        for q in s.all("quizzes"):
            papers = grading.counted(by_quiz.get(q["id"], []))
            ids = set(q.get("classIds") or [])
            quizzes.append({"id": q["id"], "code": q["code"], "name": q["name"], "date": q["date"], "language": q["language"],
                            "folder": q.get("folder") or "", "questions": q["questionCount"], "draft": bool(q.get("draft")),
                            "written": bool(q.get("paper")), "selfGraded": bool(q.get("paperSheets")), "classes": self._class_names(q), "classIds": q.get("classIds") or [],
                            "papers": len(papers), "unknown": sum(not p.get("studentId") for p in papers),
                            "students": sum(bool(ids & set(x["classIds"])) for x in active), "year": self._year_of(q),
                            "createdAt": q.get("createdAt") or ""})
        quizzes.sort(key=lambda q: (not q["draft"], q["date"], q["createdAt"]), reverse=False)
        quizzes = [q for q in quizzes if q["draft"]] + sorted((q for q in quizzes if not q["draft"]), key=lambda q: (q["date"], q["createdAt"]), reverse=True)
        classes = [{"id": c["id"], "name": c["name"], "prefix": c["prefix"],
                    "students": [{"id": x["id"], "name": x["name"], "number": x["gradalId"]} for x in roster.students_of(s, c)]}
                   for c in sorted(s.current("classes"), key=lambda c: c["prefix"])]
        years = sorted({c["archived"] for c in s.all("classes") if c.get("archived")}, key=lambda y: y.split("·")[-1], reverse=True)
        return {"version": paths.VERSION, "os": "mac" if sys.platform == "darwin" else "win", "settings": s.settings, "quizzes": quizzes,
                "classes": classes, "years": years, "books": sorted(s.all("books"), key=lambda b: b["addedAt"], reverse=True),
                "ai": self.ai.view(), "phone": self.sync.view(), "job": self.job, "classShares": skills.CLASS_SHARES,
                "limits": {"min": exam.MIN_QUESTIONS, "max": exam.MAX_QUESTIONS, "pages": books.MAX_PAGES},
                "documents": str(self.documents), "fullApp": paths.FULL_APP_REPO, "repo": paths.REPO}

    # ---------- tests ----------
    def do_quiz(self, body: dict) -> dict:
        q = self._quiz(body)
        return {"quiz": {k: v for k, v in q.items() if k not in ("sheet", "paperSheets")}}

    def clean_quiz(self, raw: dict, old: dict | None) -> dict:
        """A test as the window sends it, checked, with its sheet computed. Its papers keep their meaning: once one is
        scanned, the number of questions and the language stay."""
        old = old or {}
        name = skills.squash(raw.get("name", old.get("name")))[:80]
        if not name:
            raise UserError(tr("اكتب اسم الاختبار", "Write the test's name"))
        language = "ar" if raw.get("language", old.get("language")) == "ar" else "en"
        questions = None
        written = raw.get("questions", (old.get("paper") or {}).get("questions"))
        if written:
            questions = []
            for i, one in enumerate(written, 1):
                try:
                    answer = _int(one.get("answer"), -1)
                    q = exam.clean({"type": one.get("kind"), "text": one.get("text"), "options": one.get("options"), "skill": one.get("skill") or "",
                                    "answer": answer == 0 if one.get("kind") == "tf" else answer, "why": one.get("reasons")})
                except AttributeError:
                    q = None
                if not q:
                    raise UserError(tr(f"السؤال {i} غير مكتمل: نص من 5 أحرف، وأربعة بدائل مختلفة قصيرة، وإجابة واحدة",
                                       f"Question {i} is incomplete: a text of 5 letters or more, four different short options, and one answer"))
                questions.append(q)
            if raw.get("questions") is not None:
                questions = [q for k in ("mcq", "tf") for q in questions if q["kind"] == k]
        count = len(questions) if questions else _int(raw.get("questionCount", old.get("questionCount")))
        if not exam.MIN_QUESTIONS <= count <= exam.MAX_QUESTIONS:
            raise UserError(tr(f"عدد الأسئلة من {exam.MIN_QUESTIONS} إلى {exam.MAX_QUESTIONS}", f"A test has {exam.MIN_QUESTIONS} to {exam.MAX_QUESTIONS} questions"))
        if old and self.store.scans_of(old["id"]) and (count != old["questionCount"] or language != old["language"]):
            raise UserError(tr("لهذا الاختبار أوراق مصححة، فلا يتغير عدد أسئلته ولا لغته. انسخه إلى اختبار جديد.",
                               "This test has graded papers, so its number of questions and language cannot change. Copy it to a new test."))
        key = raw.get("key", old.get("key")) or []
        if questions and raw.get("questions") is not None and raw.get("key") is None:
            key = ["ABCD"[q["answer"]] for q in questions]
        key = ["".join(c for c in "ABCD" if c in str(k or "").upper()) for k in key][:count]
        key += [""] * (count - len(key))
        points = []
        for i in range(count):
            given = raw.get("points", old.get("points")) or []
            try:
                p = float(given[i]) if i < len(given) else 1.0
            except (TypeError, ValueError):
                p = 1.0
            points.append(grading.num(min(max(p, 0.0), 100.0)))
        if questions:
            n = sum(q["kind"] == "mcq" for q in questions)
            names = exam.SECTION_NAMES[language]
            sections = [{"name": names[k], "from": a, "to": b} for k, a, b in (("mcq", 1, n), ("tf", n + 1, count)) if a <= b]
        else:
            sections = skills.clean_ranges(raw.get("sections", old.get("sections")), count)
        for ranges in (sections, skills.clean_ranges(raw.get("skills", old.get("skills")), count)):
            clash = skills.overlap(ranges)
            if clash:
                raise UserError(tr(f"السؤال {clash[0]} في قسمين: «{clash[1]}» و«{clash[2]}»", f"Question {clash[0]} is in two parts: “{clash[1]}” and “{clash[2]}”"))
        header = {**(old.get("header") or {}), **(raw.get("header") or {})}
        known = {c["id"] for c in self.store.all("classes")}
        day = str(raw.get("date", old.get("date")) or "")
        quiz = {"id": old.get("id") or new_id(), "code": old.get("code") or self._new_code(), "name": name,
                "date": day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else date.today().isoformat(), "createdAt": old.get("createdAt") or now_iso(),
                "classIds": [c for c in raw.get("classIds", old.get("classIds")) or [] if c in known], "language": language, "questionCount": count,
                "key": key, "points": points, "sections": sections,
                "skills": [] if questions else skills.clean_ranges(raw.get("skills", old.get("skills")), count),
                "header": {k: skills.squash(header.get(k))[:60] for k in ("subject", "title", "grade", "extra")},
                "folder": skills.squash(raw.get("folder", old.get("folder")))[:40], "deleted": False}
        if questions:
            quiz["paper"] = {**(old.get("paper") or {}), "questions": questions}
            quiz["paperSheets"] = graded_paper.sheets_of(quiz, (old.get("paper") or {}).get("questions"), old.get("paperSheets") or [], self._new_code)
        if old.get("draft"):
            quiz["draft"] = True
        if old.get("updatedAt"):
            quiz["updatedAt"] = old["updatedAt"]
        try:
            quiz["sheet"] = sheet_layout.compute(quiz, sheets.layout())
        except sheet_layout.LayoutError:
            raise UserError(tr("لا تتسع ورقة الإجابة لهذه الأقسام: اجعلها أقل", "The answer sheet has no room for these sections: use fewer")) from None
        return quiz

    def do_quiz_save(self, body: dict) -> dict:
        with self.store.lock:
            old = self.store.get("quizzes", body.get("id"))
            quiz = self.clean_quiz(body, old)
            if body.get("approve"):
                quiz.pop("draft", None)
            self.store.put("quizzes", quiz)
            return self._saved(id=quiz["id"])

    def do_quiz_delete(self, body: dict) -> dict:
        self.store.delete("quizzes", self._quiz(body)["id"])
        return self._saved()

    def do_quiz_copy(self, body: dict) -> dict:
        q = self._quiz(body)
        raw = {k: json.loads(json.dumps(q[k])) for k in ("language", "questionCount", "key", "points", "sections", "skills", "header", "folder", "classIds")}
        if q.get("paper"):
            raw["questions"] = json.loads(json.dumps(q["paper"]["questions"]))
        raw["name"] = f"{q['name'][:70]} ({tr('نسخة', 'copy')})"
        with self.store.lock:
            quiz = self.store.put("quizzes", self.clean_quiz(raw, None))
            return self._saved(id=quiz["id"])

    def do_quiz_folder(self, body: dict) -> dict:
        q = self._quiz(body)
        q["folder"] = skills.squash(body.get("folder"))[:40]
        self.store.touch(q)
        return self._saved()

    def do_folder_save(self, body: dict) -> dict:
        """A new folder, a new name for one, or (to = "") its removal; its tests stay."""
        name, to = skills.squash(body.get("name"))[:40], skills.squash(body.get("to"))[:40]
        with self.store.lock:
            folders = self.store.settings["folders"]
            if body.get("new"):
                if to and to not in folders:
                    folders.append(to)
            else:
                self.store.settings["folders"] = list(dict.fromkeys(f for f in (to if f == name else f for f in folders) if f))
                for q in self.store.all("quizzes"):
                    if q.get("folder") == name:
                        q["folder"] = to
                        self.store.touch(q)
            return self._saved()

    # ---------- writing with AI ----------
    def do_write(self, body: dict) -> dict:
        if self.job["running"]:
            raise UserError(tr("اختبار آخر يُكتب الآن، انتظره", "Another test is being written, wait for it"))
        if not self.ai.linked:
            raise UserError(tr("اربط مزوّد ذكاء اصطناعي من الإعدادات أولًا", "Link an AI provider in the settings first"))
        self.job_stop = False

        def progress(text):
            self.job["text"] = text
        writer = exam.Writer(self.store, self.ai, body, progress, lambda: self.job_stop)
        self.job = {"running": True, "text": "", "error": "", "quizId": ""}
        threading.Thread(target=self._write, args=(writer,), name="writer", daemon=True).start()
        return {"ok": True}

    def _write(self, writer) -> None:
        try:
            done = writer.run()
            r = done["request"]
            with self.store.lock:
                quiz = self.clean_quiz({"name": r["name"], "language": r["language"], "classIds": r["classIds"], "questions": done["questions"],
                                        "header": {"subject": r["subject"], "grade": r["grade"]}}, None)
                quiz["draft"] = True
                quiz["paper"].update(book=writer.book["name"], pages=[r["pageFrom"], r["pageTo"]], bookId=r["bookId"], notes=r["notes"], providers=done["providers"])
                self.store.put("quizzes", quiz)
                self.store.save()
            text = tr(f"نقص {done['short']}: أضفها بنفسك أو اطلبها", f"{done['short']} missing: add them yourself or ask for more") if done["short"] else ""
            self.job = {"running": False, "text": text, "error": "", "quizId": quiz["id"]}
            if self.window:
                self.window.show()                        # it may have been hidden meanwhile
        except UserError as error:
            self.job = {"running": False, "text": "", "error": str(error), "quizId": ""}
        except Exception:  # noqa: BLE001
            log.exception("writing")
            self.job = {"running": False, "text": "", "error": tr("خطأ غير متوقع أثناء كتابة الأسئلة", "Unexpected error while writing the questions"), "quizId": ""}

    def do_write_stop(self, _body) -> dict:
        self.job_stop = True
        return {"ok": True}

    def do_job(self, _body) -> dict:
        return {"job": self.job}

    def do_job_seen(self, _body) -> dict:
        if not self.job["running"]:
            self.job = {"running": False, "text": "", "error": "", "quizId": ""}
        return {"ok": True}

    def do_question_new(self, body: dict) -> dict:
        """Another question of the same kind from the same pages, in place of one the teacher does not like."""
        q = self._quiz(body)
        source, kind = q.get("paper") or {}, "tf" if body.get("kind") == "tf" else "mcq"
        if not source.get("bookId"):
            raise UserError(tr("لم يُكتب هذا الاختبار من كتاب", "This test was not written from a book"))
        writer = exam.Writer(self.store, self.ai, {"name": q["name"], "language": q["language"], "subject": q["header"]["subject"], "grade": q["header"]["grade"],
                                                   "notes": source.get("notes"), "bookId": source["bookId"], "pageFrom": source["pages"][0],
                                                   "pageTo": source["pages"][1], "mcq": exam.MIN_QUESTIONS})
        text = writer._source()
        have = [x for x in body.get("questions") or source["questions"] if isinstance(x, dict) and x.get("text")]
        have = [{**x, "reasons": x.get("reasons") or [], "skill": x.get("skill") or ""} for x in have]
        made = writer._round(text, {"mcq": int(kind == "mcq"), "tf": int(kind == "tf")}, have)
        if not made:
            raise UserError(tr("لم يصل سؤال صالح، جرّب مرة أخرى", "No valid question arrived, try again"))
        exam.balance(made)
        return {"question": made[0]}

    def do_bank(self, body: dict) -> dict:
        """The archive: every question written before, once, newest first."""
        seen, out, find = set(), [], skills.key_of(body.get("find") or "")
        for q in sorted(self.store.all("quizzes"), key=lambda q: q.get("createdAt") or "", reverse=True):
            if q["language"] != body.get("language") or q.get("draft"):
                continue
            for one in (q.get("paper") or {}).get("questions") or []:
                k = skills.norm(one["text"])
                if k in seen or (find and find not in skills.key_of(" ".join([one["text"], one.get("skill") or "", q["header"]["subject"], q["name"]]))):
                    continue
                seen.add(k)
                out.append({**one, "from": q["name"], "subject": q["header"]["subject"]})
        return {"questions": out[:400], "total": len(out)}

    # ---------- books ----------
    def _pick(self, kind: str, body: dict) -> list[tuple[str, bytes]]:
        """Files chosen in the window's own dialog, or sent by the page (drag and drop)."""
        if body.get("data"):
            return [(str(body.get("name") or ""), base64.b64decode(body["data"]))]
        picked = self.window.pick(kind) if self.window else []
        return [(Path(p).name, Path(p).read_bytes()) for p in picked or []]

    def do_book_add(self, body: dict) -> dict:
        added = [books.add(self.store, name, data) for name, data in self._pick("pdf", body)]
        return {"ok": True, "added": [b["id"] for b in added]}

    def do_book_remove(self, body: dict) -> dict:
        books.remove(self.store, body.get("id"))
        return {"ok": True}

    # ---------- classes and students ----------
    def do_roster_file(self, body: dict) -> dict:
        found = [c for _, data in self._pick("list", body) for c in roster.read_file(data, str(body.get("className") or ""))]
        return {"ok": True, "classes": roster.merge(self.store, found) if found else []}

    def do_roster_paste(self, body: dict) -> dict:
        return {"ok": True, "classes": roster.merge(self.store, roster.read_pasted(body.get("text"), body.get("className") or ""))}

    def _class(self, cid) -> dict:
        c = next((c for c in self.store.current("classes") if c["id"] == cid), None)
        if not c:
            raise UserError(tr("الفصل غير موجود", "The class was not found"))
        return c

    def do_class_save(self, body: dict) -> dict:
        name = roster.clean_name(body.get("name"))
        if not name:
            raise UserError(tr("اكتب اسم الفصل", "Write the class name"))
        with self.store.lock:
            if any(roster.normal(c["name"]) == roster.normal(name) and c["id"] != body.get("id") for c in self.store.current("classes")):
                raise UserError(tr("يوجد فصل بهذا الاسم", "There is already a class with this name"))
            if body.get("id"):
                c = self._class(body["id"])
                c["name"] = name
                self.store.touch(c)
            else:
                c = roster.new_class(self.store, name)
            return self._saved(id=c["id"])

    def do_class_close(self, body: dict) -> dict:
        roster.archive(self.store, [self._class(body.get("id"))["id"]])
        return {"ok": True}

    def do_year_new(self, body: dict) -> dict:
        return {"ok": True, "label": roster.archive(self.store, None, str(body.get("label") or ""))}

    def do_student_save(self, body: dict) -> dict:
        name = roster.clean_name(body.get("name"))
        if not name:
            raise UserError(tr("اكتب اسم الطالب", "Write the student's name"))
        with self.store.lock:
            if body.get("id"):
                st = self.store.get("students", body["id"])
                if not st:
                    raise UserError(tr("الطالب غير موجود", "The student was not found"))
                st["name"] = name
                self.store.touch(st)
            else:
                st = roster.new_student(self.store, self._class(body.get("classId")), name)
            return self._saved(id=st["id"], number=st["gradalId"])

    def do_student_remove(self, body: dict) -> dict:
        """He leaves the lists; his papers and his number stay his."""
        st = self.store.get("students", body.get("id"))
        if st:
            st["active"] = False
            self.store.touch(st)
        return self._saved()

    # ---------- results ----------
    def do_results(self, body: dict) -> dict:
        self._papers_changed(0)
        q, cid = self._quiz(body), str(body.get("classId") or "")
        share = self.store.settings.get("classShare", skills.CLASS_SHARE)
        papers = self._papers(q, cid)
        scans, items, by = [p["scan"] for p in papers], skills.items(q), self._skill_papers(q, cid)
        classes = {c["id"]: c["name"] for c in self.store.all("classes")}
        rows = []
        for p in papers:
            earned, possible = grading.grade(q, p["scan"])
            rows.append({"id": p["scan"]["id"], "name": p["student"]["name"] if p["student"] else "", "number": p["scan"].get("gradalId") or "",
                         "className": ", ".join(classes.get(c, "") for c in p["student"]["classIds"]) if p["student"] else "", "earned": earned,
                         "possible": possible, "percent": grading.percent(earned, possible), "image": bool(p["scan"].get("hasImage")),
                         "scannedAt": p["scan"].get("scannedAt"), "studentId": p["student"]["id"] if p["student"] else ""})
        rows.sort(key=lambda r: (bool(r["studentId"]), -r["percent"], r["name"]))
        listed = reports.quiz_classes(self.store, q)
        have = {r["studentId"] for r in rows}
        missing = [{"id": s["id"], "name": s["name"], "number": s["gradalId"], "className": c["name"]} for c in listed if not cid or c["id"] == cid
                   for s in roster.students_of(self.store, c) if s["id"] not in have]
        done = {(x["classId"], x["groupId"]) for x in self.store.all("lessons") if x["quizId"] == q["id"]}
        groups = [{**g, "ready": (cid, g["id"]) in done} for g in skills.groups(items, by, share)]
        return {"stats": grading.stats(q, scans), "papers": rows, "missing": missing, "questions": grading.questions(q, scans),
                "skills": [{k: v for k, v in r.items()} for r in skills.results(items, by)], "groups": groups,
                "hasSkills": any(i["skill"] for i in items), "classes": [{"id": c["id"], "name": c["name"]} for c in listed]}

    def do_priority(self, body: dict) -> dict:
        cls = self.store.get("classes", body.get("classId"))
        if not cls:
            raise UserError(tr("الفصل غير موجود", "The class was not found"))
        people = [{"id": s["id"], "name": s["name"]} for s in roster.students_of(self.store, cls)]
        ids, tests = {p["id"] for p in people}, []
        for q in sorted(self.store.all("quizzes"), key=lambda q: (q["date"], q.get("createdAt") or "")):
            if cls["id"] not in (q.get("classIds") or []) or q.get("draft"):
                continue
            papers = [p for p in self._papers(q, cls["id"]) if p["student"]["id"] in ids]
            if papers:
                tests.append({"items": skills.items(q),
                              "papers": [{"id": p["student"]["id"], "name": p["student"]["name"], "answers": p["scan"].get("answers") or []} for p in papers],
                              "percents": {p["student"]["id"]: skills.half_up(grading.percent(*grading.grade(q, p["scan"]))) for p in papers}})
        return priority.report(people, tests)

    def _scan(self, sid) -> dict:
        scan = self.store.get("scans", sid)
        if not scan:
            raise UserError(tr("الورقة غير موجودة", "The paper was not found"))
        return scan

    def do_scan(self, body: dict) -> dict:
        scan = self._scan(body.get("id"))
        q = self._quiz({"id": scan["quizId"]})
        path = self.store.image_path(scan["id"])
        image, pages = "", 0
        if scan.get("hasImage") and path.exists():
            data = corrected.make(q, [(scan, path.read_bytes())])
            pages = books.page_count(data)
            image = base64.b64encode(books.page_png(data, _int(body.get("page")), 1100)).decode()
        earned, possible = grading.grade(q, scan)
        return {"scan": {k: v for k, v in scan.items() if k != "rev"}, "image": image, "pages": pages, "key": q["key"], "language": q["language"], "earned": earned, "possible": possible}

    def do_scan_save(self, body: dict) -> dict:
        """Corrected answers or another student for a paper, or a new paper typed by hand (no id)."""
        with self.store.lock:
            if body.get("id"):
                scan = self._scan(body["id"])
                q = self._quiz({"id": scan["quizId"]})
            else:
                q = self._quiz(body)
                scan = {"id": new_id(), "quizId": q["id"], "studentId": None, "gradalId": "", "answers": [], "scannedAt": now_iso(),
                        "edited": True, "hasImage": False, "deleted": False}
            if "studentId" in body:
                st = self.store.get("students", body["studentId"]) if body["studentId"] else None
                if not st and not body.get("id"):
                    raise UserError(tr("اختر الطالب", "Choose the student"))
                scan["studentId"], scan["gradalId"] = (st["id"], st["gradalId"]) if st else (None, scan.get("gradalId") or "")
            if "answers" in body:
                scan["answers"] = self._answers(body["answers"], q["questionCount"])
                scan["edited"] = True
            self.store.put("scans", scan)
            return self._saved(id=scan["id"])

    @staticmethod
    def _answers(raw, count: int) -> list[str]:
        out = ["".join(c for c in "ABCD" if c in str(a or "").upper()) for a in (raw if isinstance(raw, list) else [])][:count]
        return out + [""] * (count - len(out))

    def do_scan_delete(self, body: dict) -> dict:
        self.store.delete("scans", self._scan(body.get("id"))["id"])
        return self._saved()

    # ---------- the next lesson ----------
    def _lesson(self, body: dict) -> dict | None:
        return next((x for x in self.store.all("lessons") if (x["quizId"], x["classId"], x["groupId"]) ==
                     (body.get("quizId"), body.get("classId") or "", body.get("groupId"))), None)

    def do_lesson(self, body: dict) -> dict:
        return {"lesson": self._lesson(body)}

    def do_lesson_make(self, body: dict) -> dict:
        q, cid = self._quiz(body), str(body.get("classId") or "")
        group = next((g for g in skills.groups(skills.items(q), self._skill_papers(q, cid), self.store.settings["classShare"]) if g["id"] == body.get("groupId")), None)
        if not group:
            raise UserError(tr("المجموعة لم تعد موجودة", "The group no longer exists"))
        made = lessons.make(self.ai, group, q)
        with self.store.lock:
            old = self._lesson(body)
            self.store.put("lessons", {"id": old["id"] if old else new_id(), "quizId": q["id"], "classId": cid, "groupId": group["id"], "skill": group["skill"],
                                       "mistake": group["mistake"], "size": len(group["students"]), "createdAt": now_iso(), "deleted": False, **made})
            self._saved()
        return {"lesson": self._lesson(body)}

    # ---------- printing and files ----------
    def build(self, body: dict) -> tuple[str, bytes]:
        """(file name, contents) of anything that can be printed or shared."""
        q, kind, settings = self._quiz(body), str(body.get("kind") or ""), self.store.settings
        if kind == "sheets":
            cid, people = str(body.get("classId") or ""), []
            for c in reports.quiz_classes(self.store, q) if q.get("classIds") else []:
                if not cid or c["id"] == cid:
                    people += [{"name": s["name"], "number": s["gradalId"], "className": c["name"]} for s in roster.students_of(self.store, c)]
            blanks = min(max(_int(body.get("blanks")), 0), 100)
            if body.get("preview"):
                people, blanks = people[:1], 0 if people else 1
            return tr("أوراق الإجابة", "Answer sheets") + ".pdf", sheets.make(q, settings, people, blanks)
        if kind == "graded":
            code = ((q.get("paperSheets") or [None])[-1] or {}).get("code")
            made = graded_paper.make(q, settings, code) if code else None
            if not made:
                raise UserError(tr("لا تتسع ورقة الأسئلة للتصحيح لهذا الاختبار: اطبع الأسئلة وورقة الإجابة", "This test is too long for the self-grading paper: print the questions and the answer sheets"))
            return tr("ورقة الأسئلة للتصحيح", "Self-grading question paper") + ".pdf", made[0]
        if kind == "corrected":
            papers = [p for p in self._papers(q, str(body.get("classId") or ""))]
            papers.sort(key=lambda p: (not p["student"], (p["student"] or {}).get("gradalId") or "", (p["student"] or {}).get("name") or ""))
            if not papers:
                raise UserError(tr("لا أوراق مصححة بعد", "No graded papers yet"))
            photos = ((p["scan"], self.store.image_path(p["scan"]["id"])) for p in papers)
            return tr("الأوراق المصححة", "Corrected papers") + ".pdf", corrected.make(q, [(s, f.read_bytes() if s.get("hasImage") and f.exists() else None) for s, f in photos])
        if kind == "key":
            return tr("مفتاح الإجابة", "Answer key sheet") + ".pdf", sheets.key_sheet(q, settings)
        if kind in ("paper", "model"):
            if not q.get("paper"):
                raise UserError(tr("لا أسئلة مكتوبة في هذا الاختبار", "This test has no written questions"))
            return (tr("ورقة الأسئلة", "Question paper") if kind == "paper" else tr("نموذج الإجابة", "Answer model")) + ".pdf", paper.make(q, settings, kind == "model")
        if kind in ("lesson", "lesson-teacher"):
            record = self._lesson(body)
            if not record:
                raise UserError(tr("لم يُجهَّز نشاط هذه المجموعة بعد", "This group's activity is not ready yet"))
            name = safe_name(lessons.title(record, q["language"]))
            return name + (tr(" - نسخة المعلم", " - teacher") if kind == "lesson-teacher" else "") + ".pdf", paper.lesson(record, q, settings, kind == "lesson-teacher")
        match = re.fullmatch(r"report-(sections|total|questions)-(pdf|xlsx)", kind)
        if match:
            d = reports.data(self.store, q)
            if body.get("classId"):
                d["classes"] = [c for c in d["classes"] if c["id"] == body["classId"]]
            if not d["classes"]:
                raise UserError(tr("لا فصول لهذا الاختبار بعد", "This test has no classes yet"))
            return f"{reports.title_of(match[1])}.{match[2]}", (reports.pdf if match[2] == "pdf" else reports.excel)(d, match[1])
        raise UserError(tr("ملف غير معروف", "Unknown file"))

    def do_file(self, body: dict) -> dict:
        """Writes the file to Documents/Gradal Desktop/<test>/ and opens it in the computer's own viewer, to print or share."""
        q = self._quiz(body)
        name, data = self.build(body)
        folder = self.documents / f"{safe_name(q['name'])} ({q['code']})"
        folder.mkdir(parents=True, exist_ok=True)
        path, k = folder / name, 2
        while True:
            try:
                path.write_bytes(data)
                break
            except PermissionError:                       # it is open in Excel or a viewer: a new copy beside it
                path, k = folder / f"{Path(name).stem} {k}{Path(name).suffix}", k + 1
                if k > 20:
                    raise
        if self.opens:
            self.open_path(folder if body.get("folder") else path)
        return {"ok": True, "path": str(path)}

    def do_preview(self, body: dict) -> dict:
        _, data = self.build({**body, "preview": True})
        page = _int(body.get("page"))
        return {"image": base64.b64encode(books.page_png(data, page, 820)).decode(), "pages": books.page_count(data)}

    @staticmethod
    def open_path(path: Path | str) -> None:
        if sys.platform == "win32":
            os.startfile(str(path))                       # noqa: S606 - a file this app has just written
        else:
            subprocess.Popen(["open", str(path)])         # noqa: S603, S607

    def do_open(self, body: dict) -> dict:
        """The teacher's folder, or one of the app's own links."""
        if body.get("what") == "documents":
            self.documents.mkdir(parents=True, exist_ok=True)
            self.open_path(self.documents)
        elif body.get("what") == "support":
            import webbrowser
            webbrowser.open(paths.support(self.store.settings["language"]))
        elif body.get("url") in {p["keyUrl"] for p in PROVIDERS} | {paths.REPO, paths.FULL_APP_REPO, paths.REPO + "/releases/latest"}:
            import webbrowser
            webbrowser.open(body["url"])
        return {"ok": True}

    # ---------- settings ----------
    def do_settings(self, body: dict) -> dict:
        s = self.store.settings
        with self.store.lock:
            if body.get("language") in ("ar", "en"):
                s["language"] = body["language"]
                lang.set_language(s["language"])
                if self.on_change:
                    self.on_change(self.new_papers)
            for k in ("schoolName", "teacher"):
                if k in body:
                    s[k] = skills.squash(body[k])[:60]
            if isinstance(body.get("schoolLines"), list):
                s["schoolLines"] = ([skills.squash(x)[:60] for x in body["schoolLines"]] + [""] * 4)[:4]
            if "ministryLogo" in body:
                s["ministryLogo"] = bool(body["ministryLogo"])
            if _int(body.get("classShare")) in skills.CLASS_SHARES:
                s["classShare"] = int(body["classShare"])
            if "autostart" in body:
                s["autostart"] = bool(body["autostart"])
                if self.autostart:
                    self.autostart(s["autostart"])
            return self._saved()

    def do_logo(self, body: dict) -> dict:
        if body.get("remove"):
            self.store.settings["logo"] = ""
            return self._saved()
        for _, data in self._pick("image", body)[:1]:
            from PIL import Image
            try:
                im = Image.open(io.BytesIO(data)).convert("RGBA")
            except Exception:  # noqa: BLE001
                raise UserError(tr("تعذّر فتح الصورة", "Could not open the picture")) from None
            im.thumbnail((900, 600))
            out = io.BytesIO()
            im.save(out, "PNG", optimize=True)
            self.store.settings["logo"] = "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
        return self._saved()

    def do_ai_link(self, body: dict) -> dict:
        return {"ok": True, "model": self.ai.link(str(body.get("id")), str(body.get("key") or ""))}

    def do_ai_unlink(self, body: dict) -> dict:
        self.ai.unlink(str(body.get("id")))
        return {"ok": True}

    # ---------- backup ----------
    def do_backup(self, body: dict) -> dict:
        """One file with everything except the AI keys and the linked phones."""
        path = body.get("path") if not self.window else self.window.save(f"Gradal {date.today().isoformat()}.gradal")
        if not path:
            return {"ok": False}
        with self.store.lock:
            kept = {**self.store.data, "devices": [], "ai": []}
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("gradal.json", json.dumps(kept, ensure_ascii=False))
                for folder in ("pages", "books"):
                    for f in sorted((self.store.folder / folder).glob("*.*")):
                        z.write(f, f"{folder}/{f.name}", zipfile.ZIP_STORED)
        return {"ok": True, "path": str(path)}

    def do_restore(self, body: dict) -> dict:
        """Replaces the data with a backup's. The present data is kept beside it as gradal-before-restore.json."""
        path = body.get("path") if not self.window else next(iter(self.window.pick("backup") or []), None)
        if not path:
            return {"ok": False}
        bad = UserError(tr("هذا الملف ليس نسخة احتياطية من Gradal Desktop", "This file is not a Gradal Desktop backup"))
        try:
            with zipfile.ZipFile(path) as z:
                data = json.loads(z.read("gradal.json"))
                if not isinstance(data, dict) or data.get("format") != 1 or not isinstance(data.get("quizzes"), list):
                    raise bad
                with self.store.lock:
                    self.store.save()
                    (self.store.folder / "gradal-before-restore.json").write_bytes(self.store.path.read_bytes())
                    for info in z.infolist():
                        match = re.fullmatch(r"(pages|books)/([0-9a-f-]{8,64}\.(?:jpg|pdf))", info.filename)
                        if match:
                            target = self.store.folder / match[1] / match[2]
                            target.parent.mkdir(parents=True, exist_ok=True)
                            target.write_bytes(z.read(info))
                    keep = {k: self.store.data[k] for k in ("devices", "ai")}
                    fresh = self.store._empty()
                    settings = {**fresh["settings"], **(data.get("settings") or {}), "phoneSync": self.store.settings["phoneSync"]}
                    fresh.update({k: v for k, v in data.items() if k in fresh})
                    # another count: the linked phones then ask for everything again
                    fresh.update(keep, settings=settings, computerId=self.store.data["computerId"], rev=max(self.store.data["rev"], fresh["rev"]) + 1, epoch=new_id())
                    self.store.data = fresh
                    self.store.save()
        except (zipfile.BadZipFile, KeyError, ValueError, OSError) as error:
            if isinstance(error, UserError):
                raise
            raise bad from None
        lang.set_language(self.store.settings["language"])
        return {"ok": True}

    # ---------- phones ----------
    def do_phone_link(self, _body) -> dict:
        if not self.sync.start():
            raise UserError(tr("المنفذ مشغول ببرنامج آخر، أعد تشغيل الكمبيوتر", "The port is used by another program, restart the computer"))
        self.store.settings["phoneSync"] = True
        self.sync.new_code()
        return self._saved()

    def do_phone_cancel(self, _body) -> dict:
        self.sync.end_code()
        return {"ok": True}

    def do_phone(self, _body) -> dict:
        return {"phone": self.sync.view()}

    def do_wanted(self, _body) -> dict:
        """Asked when the window appears: what the tray wants open, and what changed meanwhile."""
        wanted, self.wanted = self.wanted, ""
        return {"wanted": wanted, "rev": self.store.data["rev"], "job": self.job}

    def _papers_changed(self, count: int) -> None:
        if count != self.new_papers:
            self.new_papers = count
            if self.on_change:
                self.on_change(count)

    def do_phone_remove(self, body: dict) -> dict:
        self.sync.remove(str(body.get("id")))
        if not self.store.data["devices"]:
            self.store.settings["phoneSync"] = False
            self.sync.stop()
        return self._saved()

    def _link_student(self, scan: dict, quiz: dict) -> None:
        """A paper whose number the phone did not know: the test's own classes first, then this year's lists."""
        if scan.get("studentId") or not scan.get("gradalId"):
            return
        same = [s for s in self.store.all("students") if s["gradalId"] == scan["gradalId"]]
        mine = [s for s in same if set(s["classIds"]) & set(quiz.get("classIds") or [])] or [s for s in same if not s.get("archived")]
        if mine:
            scan["studentId"] = sorted(mine, key=lambda s: not s.get("active"))[0]["id"]

    def phone_sync(self, device: dict, asked: dict) -> dict:
        accepted, refused, fresh, latest = [], [], 0, now_dt() + timedelta(seconds=1)
        ahead = parse_time(asked["now"]) - now_dt() if asked.get("now") else timedelta(0)
        if abs(ahead) < timedelta(seconds=30):            # a phone whose clock is wrong: its times are read by this clock
            ahead = timedelta(0)

        def time_of(text) -> str:
            t = parse_time(text)
            return iso(min(t - ahead if t.year > 1971 else t, latest))
        with self.store.lock:
            for raw in (asked.get("scans") or [])[:20]:
                if not isinstance(raw, dict) or not valid_id(raw.get("id")):
                    continue
                quiz = self.store.get("quizzes", raw.get("quizId"), deleted=True)
                if not quiz:
                    refused.append(raw["id"])
                    continue
                student = self.store.get("students", raw.get("studentId"), deleted=True) if raw.get("studentId") else None
                old = self.store.get("scans", raw["id"], deleted=True)
                scan = {"id": raw["id"], "quizId": quiz["id"], "studentId": student["id"] if student else None,
                        "gradalId": "".join(c for c in str(raw.get("gradalId") or "") if c in "0123456789")[:3],
                        "answers": self._answers(raw.get("answers"), quiz["questionCount"]), "scannedAt": time_of(raw.get("scannedAt")),
                        "edited": bool(raw.get("edited")), "hasImage": bool((old or {}).get("hasImage")), "deleted": bool(raw.get("deleted")),
                        "updatedAt": time_of(raw.get("updatedAt")), "device": device["id"]}
                printed = _int(raw.get("paperCode")) or (old or {}).get("paperCode")
                if printed:                               # a question paper: which printed layout its photo shows
                    scan["paperCode"] = printed
                if not scan["deleted"]:
                    self._link_student(scan, quiz)
                if raw.get("image"):
                    try:
                        image = base64.b64decode(raw["image"])
                    except ValueError:
                        image = b""
                    if image[:3] == b"\xff\xd8\xff" and len(image) <= MAX_IMAGE:
                        path = self.store.image_path(scan["id"])
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(image)
                        scan["hasImage"] = True
                        if old:
                            old["hasImage"] = True
                if self.store.merge("scans", scan) and not old:
                    fresh += 1
                accepted.append(raw["id"])
            epoch = self.store.data.get("epoch", "")
            since = _int(asked.get("since")) if asked.get("epoch", "") == epoch else 0
            device["lastSync"] = now_iso()
            self.store.save()
            if fresh:
                self._papers_changed(self.new_papers + fresh)
            drop = ("rev", "paper", "folder", "createdAt", "device")
            records = {kind: [{k: v for k, v in r.items() if k not in drop} for r in self.store.data[kind] if r.get("rev", 0) > since and not r.get("draft")]
                       for kind in ("classes", "students", "quizzes", "scans")}
            for s in records["students"]:
                s.pop("nationalId", None)                 # the phone has no need of it
            return {"accepted": accepted, "refused": refused, "rev": self.store.data["rev"], "epoch": epoch, "full": since == 0, "records": records,
                    "school": {k: self.store.settings[k] for k in ("schoolName", "teacher")}}

    def phone_image(self, asked: dict) -> dict:
        scan = self.store.get("scans", asked.get("scanId"))
        path = self.store.image_path(scan["id"]) if scan else None
        return {"image": base64.b64encode(path.read_bytes()).decode() if path and path.exists() else ""}

    # ---------- the window ----------
    def do_show(self, _body) -> dict:
        if self.window:
            self.window.show()
        return {"ok": True}

    def do_quit(self, _body) -> dict:
        """`--quit` closes the running copy (before an update, or in a test)."""
        if self.window:
            threading.Timer(0.3, self.window.quit).start()
        return {"ok": True}

    def do_hide(self, _body) -> dict:
        if self.window:
            self.window.hide()
        return {"ok": True}
