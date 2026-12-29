import base64
import io
import json
import random
import urllib.error

import pytest

from conftest import question
from gd import books, exam, graded_paper, grading, keys, lang, reports, roster, sheet_layout, sheets, skills
from gd.lang import UserError
from gd.pdf import Page
from gd.store import Store, parse_time


def book_pdf(pages=3, text="The cell wall protects the plant cell and the chloroplast makes its food from light. " * 6):
    p = Page()
    for _ in range(pages):
        p.add_page()
        for i, line in enumerate(p.lines(text, 170, 4)):
            p.put(20, 20 + i * 6, line, 4)
    return p.data()


# ---------- the store ----------
def test_store_counts_changes_and_survives_a_restart(tmp_path):
    s = Store(tmp_path)
    r = s.put("classes", {"id": "a" * 8, "name": "x"})
    first = r["updatedAt"], r["rev"]
    s.touch(r)
    assert parse_time(r["updatedAt"]) > parse_time(first[0]) and r["rev"] == first[1] + 1
    s.save()
    assert Store(tmp_path).get("classes", "a" * 8)["name"] == "x"
    assert not s.merge("classes", {"id": "a" * 8, "name": "old", "updatedAt": "2020-01-01T00:00:00Z"})
    assert s.merge("classes", {"id": "a" * 8, "name": "new", "updatedAt": "2099-01-01T00:00:00Z"})


# ---------- class lists ----------
def test_roster_keeps_numbers_for_good(service):
    service.do_roster_paste({"className": "ثاني ١", "text": "1- أحمد علي\n2- سعد خالد\n3- فهد ماجد"})
    before = {s["name"]: s["gradalId"] for s in service.store.current("students")}
    assert before == {"أحمد علي": "101", "سعد خالد": "102", "فهد ماجد": "103"}
    out = service.do_roster_paste({"className": "ثاني ١", "text": "فهد ماجد\nاحمد علي\nناصر عمر"})["classes"][0]
    assert (out["added"], out["inactive"]) == (1, 1)
    now = {s["name"]: s["gradalId"] for s in service.store.current("students") if s["active"]}
    assert now == {"فهد ماجد": "103", "احمد علي": "101", "ناصر عمر": "104"}


def test_roster_reads_excel_html_csv_and_pdf():
    from openpyxl import Workbook
    wb = Workbook()
    for row in (["كشف", None, None], ["م", "اسم الطالب", "الفصل", "رقم الهوية"], [1, "أحمد علي سالم", "أ", 1012345678], [2, "سعد خالد", "ب", 1012345679]):
        wb.active.append(row)
    out = io.BytesIO()
    wb.save(out)
    got = roster.read_file(out.getvalue())
    assert [c["name"] for c in got] == ["أ", "ب"] and got[0]["students"][0] == {"name": "أحمد علي سالم", "nationalId": "1012345678"}
    html = "<html><table><tr><td>Student name</td></tr><tr><td>Omar Hassan</td></tr></table>".encode()
    assert roster.read_file(html, "8/1")[0]["students"][0]["name"] == "Omar Hassan"
    assert roster.read_file("name,class\nOmar Hassan,8/2\n".encode())[0]["name"] == "8/2"
    p = Page()
    p.add_page()
    for i, n in enumerate(["أحمد علي سالم", "سعد خالد فهد", "ماجد عمر حسن"]):
        p.put(180, 20 + i * 8, n, 4, "end")
    names = [s["name"] for s in roster.read_file(p.data(), "أ")[0]["students"]]
    assert names == ["أحمد علي سالم", "سعد خالد فهد", "ماجد عمر حسن"]
    with pytest.raises(UserError):
        roster.read_file(b"\x00\x01nothing")


def test_new_year_keeps_old_records_and_frees_numbers(school):
    service, cls, quiz = school
    st = roster.students_of(service.store, cls)[0]
    service.do_scan_save({"quizId": quiz["id"], "studentId": st["id"], "answers": list("ABCDABCDAB")})
    service.do_year_new({"label": "2025-2026"})
    state = service.do_state()
    assert state["classes"] == [] and state["quizzes"][0]["year"] == "2025-2026"
    assert len(reports.data(service.store, quiz)["classes"][0]["students"]) == 8
    service.do_roster_paste({"className": "8/1", "text": "New Student"})
    assert service.store.current("students")[0]["gradalId"] == "101"


# ---------- grading and reports ----------
def test_results_reports_and_a_missing_student(school):
    service, cls, quiz = school
    people = roster.students_of(service.store, cls)
    for i, st in enumerate(people[:7]):
        answers = ["" if k < i else a for k, a in enumerate("ABCDABCDAB")]
        answers[9] = "AB"                                # two marked bubbles never earn
        service.do_scan_save({"quizId": quiz["id"], "studentId": st["id"], "answers": answers})
    r = service.do_results({"quizId": quiz["id"]})
    assert r["stats"]["count"] == 7 and r["stats"]["high"] == 90 and [m["name"] for m in r["missing"]] == ["Student NumberH"]
    assert r["questions"][9]["counts"]["multi"] == 7 and r["questions"][9]["right"] == 0
    assert [s["skill"] for s in r["skills"]] == ["Cells", "Energy"]
    d = reports.data(service.store, quiz)
    rows = reports.rows(d, "sections", d["classes"][0])
    assert rows[0] == ["ID", "Student", "Part 1 (6)", "Part 2 (4)", "Total (10)"]
    assert rows[1] == [101, "Student NumberA", 6, 3, 9] and rows[8] == [108, "Student NumberH", None, None, None]
    for kind in reports.KINDS:
        for ext, magic in (("pdf", b"%PDF"), ("xlsx", b"PK")):
            name, data = service.build({"quizId": quiz["id"], "kind": f"report-{kind}-{ext}"})
            assert data[:4].startswith(magic)
    assert service.do_file({"quizId": quiz["id"], "kind": "report-total-pdf"})["path"].endswith("Totals.pdf")


def test_changing_the_key_regrades_and_an_empty_key_is_not_counted(school):
    service, cls, quiz = school
    st = roster.students_of(service.store, cls)[0]
    service.do_scan_save({"quizId": quiz["id"], "studentId": st["id"], "answers": list("ABCDABCDAC")})
    service.do_quiz_save({"id": quiz["id"], "key": list("ABCDABCDA") + ["BC"], "points": [2] + [1] * 9})
    q = service.store.get("quizzes", quiz["id"])
    assert grading.grade(q, service.store.scans_of(q["id"])[0]) == (11, 11)
    service.do_quiz_save({"id": quiz["id"], "key": [""] + list("BCDABCDAC")})
    assert service.do_results({"quizId": q["id"]})["papers"][0]["possible"] == 9
    with pytest.raises(UserError):
        service.do_quiz_save({"id": quiz["id"], "questionCount": 12})


def test_groups_and_priority(school):
    service, cls, quiz = school
    people = roster.students_of(service.store, cls)
    for i, st in enumerate(people):
        service.do_scan_save({"quizId": quiz["id"], "studentId": st["id"], "answers": list("ABCDA" + ("AAAAA" if i < 4 else "BCDAB"))})
    second = service.do_quiz_copy({"quizId": quiz["id"]})["id"]
    for i, st in enumerate(people[:7]):
        service.do_scan_save({"quizId": second, "studentId": st["id"], "answers": list("ABCDA" + ("AAAAA" if i < 1 else "BCDAB"))})
    groups = service.do_results({"quizId": quiz["id"]})["groups"]
    assert groups[0]["skill"] == "Energy" and groups[0]["classWide"] and len(groups[0]["students"]) == 4
    out = service.do_priority({"classId": cls["id"]})
    assert out["ranked"][0]["name"] == "Student NumberA" and "in a row" in out["ranked"][0]["reasons"][0]
    assert out["unranked"][0]["name"] == "Student NumberH"


# ---------- sheets: what is printed is what the phone reads ----------
@pytest.mark.parametrize("language,count,sections", [("ar", 20, [(1, 15), (16, 20)]), ("en", 60, []), ("ar", 47, [(1, 30), (31, 47)]), ("en", 5, [])])
def test_printed_sheet_reads_back(language, count, sections):
    import cv2
    import numpy as np

    import omr
    quiz = {"name": "Test اختبار", "code": 7342, "language": language, "questionCount": count, "key": ["A"] * count, "header": {},
            "sections": [{"name": f"Part {i}", "from": a, "to": b} for i, (a, b) in enumerate(sections, 1)]}
    quiz["sheet"] = sheet_layout.compute(quiz, sheets.layout())
    settings = {"schoolLines": ["المملكة", "وزارة التعليم"], "ministryLogo": True, "schoolName": "School", "teacher": "T"}
    pdf = sheets.make(quiz, settings, [{"name": "أحمد محمد", "number": "307", "className": "ثاني 1"}])
    img = cv2.imdecode(np.frombuffer(books.page_png(pdf, 0, 1680), np.uint8), cv2.IMREAD_GRAYSCALE)
    k, rng = 1680 / 210, random.Random(count)
    truth = [rng.choice("ABCD") for _ in range(count)]
    truth[2] = ""
    for i, a in enumerate(truth):
        if a:
            x, y = quiz["sheet"]["questionBubbles"][i]["ABCD".index(a)]
            cv2.circle(img, (int(x * k), int(y * k)), int(1.9 * k), 40, -1)
    h, w = img.shape
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[90, 60], [w - 30, 110], [w - 80, h - 40], [40, h - 100]])
    photo = cv2.GaussianBlur(cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=120), (5, 5), 0)
    got = omr.read_sheet(photo, sheets.layout(), count, quiz["sheet"]["questionBubbles"])
    assert got.quiz_code == 7342 and got.student_id == "307" and list(got.answers) == truth


@pytest.mark.parametrize("language,count", [("ar", 22), ("en", 10), ("en", 60)])
def test_self_grading_paper_reads_back(language, count):
    import cv2
    import numpy as np

    import omr
    ar = language == "ar"
    asked = [exam.clean(question(i, ar)) for i in range(count - 4)] + [exam.clean(question(900 + i, ar, "tf")) for i in range(4)]
    asked[1]["options"][2] = ("خيار طويل " if ar else "a long option ") * 6
    quiz = {"name": "Test اختبار", "code": 7342, "language": language, "questionCount": count, "key": ["A"] * count, "header": {}, "paper": {"questions": asked},
            "sections": [{"name": "Part 1", "from": 1, "to": count - 4}, {"name": "Part 2", "from": count - 3, "to": count}]}
    pdf, sheet = graded_paper.make(quiz, {"schoolLines": ["المملكة"], "ministryLogo": True}, 4321)
    assert sheet["pages"] == books.page_count(pdf) <= (2 if count < 60 else 4) and [len(q["bubbles"]) for q in sheet["questions"]] == [4] * (count - 4) + [2] * 4
    k, rng, layout = 1680 / 210, random.Random(count), graded_paper.layout()
    truth = [rng.choice("ABCD" if i < count - 4 else "AB") for i in range(count)]
    truth[2] = ""
    for n in range(sheet["pages"]):
        img = cv2.imdecode(np.frombuffer(books.page_png(pdf, n, 1680), np.uint8), cv2.IMREAD_GRAYSCALE)
        mine = [i for i, q in enumerate(sheet["questions"]) if q["page"] == n + 1]
        for i in mine:
            if truth[i]:
                x, y = sheet["questions"][i]["bubbles"]["ABCD".index(truth[i])]
                cv2.circle(img, (int(x * k), int(y * k)), int(1.9 * k), 40, -1)
        h, w = img.shape
        dst = np.float32([[90, 60], [w - 30, 110], [w - 80, h - 40], [40, h - 100]])
        photo = cv2.GaussianBlur(cv2.warpPerspective(img, cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), dst), (w, h), borderValue=120), (5, 5), 0)
        got = omr.read_sheet(photo, layout, len(mine), [sheet["questions"][i]["bubbles"] for i in mine])
        assert got.quiz_code == 4321 and got.version == n and list(got.answers) == [truth[i] for i in mine]
        assert omr.read_sheet(photo, sheets.layout(), count) is None         # never taken for an answer sheet


def test_printed_papers_stay_readable_after_an_edit(service):
    asked = [exam.clean(question(i)) for i in range(12)]
    qid = service.do_quiz_save({"name": "Test", "language": "en", "questions": asked})["id"]
    first = service.store.get("quizzes", qid)["paperSheets"]
    assert len(first) == 1 and first[0]["code"] != service.store.get("quizzes", qid)["code"]
    service.do_quiz_save({"id": qid, "name": "Test", "points": [2] * 12})
    assert service.store.get("quizzes", qid)["paperSheets"] == first       # the bubbles did not move
    longer = json.loads(json.dumps(asked))
    longer[0]["text"] = longer[0]["text"] + " Choose the one answer that fits it best of all of the four answers given below this question."
    service.do_quiz_save({"id": qid, "questions": longer})
    both = service.store.get("quizzes", qid)["paperSheets"]
    assert len(both) == 2 and both[0] == first[0] and both[1]["code"] != both[0]["code"]
    longer[0]["options"].reverse()
    service.do_quiz_save({"id": qid, "questions": longer})
    assert len(service.store.get("quizzes", qid)["paperSheets"]) == 1      # B would mean another option on the old copies
    del service.store.get("quizzes", qid)["paperSheets"]                   # a test from version 1.0
    service._lay_out_papers()
    assert service.store.get("quizzes", qid)["paperSheets"][0]["questions"][0]["bubbles"]


def test_corrected_copies(service):
    from PIL import Image
    service.do_roster_paste({"className": "8 A", "text": "Adam Reed\nBen Stone"})
    cls = service.store.current("classes")[0]
    qid = service.do_quiz_save({"name": "Test", "language": "en", "classIds": [cls["id"]], "questions": [exam.clean(question(i)) for i in range(30)]})["id"]
    quiz, people = service.store.get("quizzes", qid), roster.students_of(service.store, cls)
    pages = quiz["paperSheets"][-1]["pages"]
    assert pages == 2
    for st, more in zip(people, ({"paperCode": quiz["paperSheets"][-1]["code"], "hasImage": True}, {})):
        sid = service.do_scan_save({"quizId": qid, "studentId": st["id"], "answers": ["A"] * 30})["id"]
        service.store.get("scans", sid).update(more)
        if more:
            path = service.store.image_path(sid)
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("L", (840, 1188 * pages), 255).save(path, "JPEG")
            seen = service.do_scan({"id": sid, "page": 1})
            assert seen["pages"] == 2 and seen["image"]
    assert books.page_count(service.build({"quizId": qid, "kind": "corrected"})[1]) == 3
    assert books.page_count(service.build({"quizId": qid, "kind": "graded"})[1]) == pages


def test_sheets_paper_and_model_for_the_whole_class(service, provider):
    service.do_roster_paste({"className": "ثاني ١", "text": "\n".join(f"طالب اسم{c}" for c in "ابتث")})
    cls = service.store.current("classes")[0]
    qs = [exam.clean(question(i, True)) for i in range(18)] + [exam.clean(question(50 + i, True, "tf")) for i in range(4)]
    qs[0]["text"] = "ما ناتج 3/4 + 1/2 إذا كان س ≤ 2²؟ " * 4
    qid = service.do_quiz_save({"name": "اختبار", "language": "ar", "classIds": [cls["id"]], "questions": qs})["id"]
    for kind, pages in (("sheets", 4), ("key", 1)):
        assert books.page_count(service.build({"quizId": qid, "kind": kind})[1]) == pages
    for kind in ("paper", "model"):
        text = books._open(service.build({"quizId": qid, "kind": kind})[1])
        assert 1 <= len(text) <= 3
        text.close()
    assert service.do_preview({"quizId": qid, "kind": "sheets"})["pages"] == 1
    assert len(service.do_bank({"language": "ar"})["questions"]) == 22


# ---------- books and AI ----------
def test_book_text_and_scans(service):
    service.do_book_add({"name": "Science.pdf", "data": base64.b64encode(book_pdf()).decode()})
    book = service.store.all("books")[0]
    assert book["name"] == "Science" and book["pages"] == 3
    text, readable = books.pages_text(service.store, book, 1, 2)
    assert readable and "chloroplast" in text
    assert books.page_count(books.pages_pdf(service.store, book, 2, 3)) == 2
    with pytest.raises(UserError):
        books.pages_text(service.store, book, 3, 9)
    assert books.fix_arabic("\n".join(w[::-1] for w in ["في البيت من", "على هذا إلى", "التي كان"])).split()[-1] in ("كان", "التي")


def test_writing_a_test_end_to_end(service, provider):
    service.do_ai_link({"id": "gemini", "key": "test-key-gemini"})
    service.do_ai_link({"id": "groq", "key": "test-key-groq"})
    assert [e["model"] for e in service.ai.linked] == ["gemini-3.8-flash", "gpt-oss-120b"]
    assert "test-key" not in json.dumps(service.do_state()) and "test-key" not in service.store.path.read_text(encoding="utf-8")
    service.do_book_add({"name": "b", "data": base64.b64encode(book_pdf()).decode()})
    provider.bad = [{"n": 2, "why": "wrong"}, {"n": "3"}]
    writer = exam.Writer(service.store, service.ai, {"name": "Unit 1", "language": "en", "bookId": service.store.all("books")[0]["id"], "pageFrom": 1, "pageTo": 3,
                                                     "mcq": 20, "tf": 5, "subject": "Science", "grade": "8"})
    service._write(writer)
    assert not service.job["error"], service.job
    quiz = service.store.get("quizzes", service.job["quizId"])
    qs = quiz["paper"]["questions"]
    assert quiz["draft"] and len(qs) == 25 and [q["kind"] for q in qs] == ["mcq"] * 20 + ["tf"] * 5
    assert all(q["options"][q["answer"]].startswith("right") and q["reasons"][q["answer"]] == "" for q in qs[:20])
    letters = [q["answer"] for q in qs[:20]]
    assert all(letters.count(i) == 5 for i in range(4))
    assert quiz["key"] == ["ABCD"[q["answer"]] for q in qs]
    assert service.do_question_new({"quizId": quiz["id"], "kind": "tf"})["question"]["kind"] == "tf"
    service.do_quiz_save({"id": quiz["id"], "approve": True})
    assert "draft" not in service.store.get("quizzes", quiz["id"])


def test_provider_errors(service, provider):
    for pid in ("gemini", "groq"):
        service.do_ai_link({"id": pid, "key": "test-key-" + pid})
    provider.fail = {"generativelanguage": urllib.error.HTTPError("u", 429, "", {}, None)}
    assert service.ai.chat([{"role": "system", "content": ""}, {"role": "user", "content": "1 multiple-choice"}])[1] == "groq"
    assert "quota" in service.ai.view()[0]["error"]
    provider.fail["groq"] = urllib.error.HTTPError("u", 401, "", {}, None)
    with pytest.raises(UserError, match="wrong"):
        service.ai.chat([{"role": "system", "content": ""}, {"role": "user", "content": "x"}])
    service.do_ai_unlink({"id": "groq"})
    assert keys.get("groq") == ""


def test_replies_are_checked():
    assert exam.clean(question(1)) and not exam.clean({**question(1), "options": ["a", "a", "b", "c"]})
    assert not exam.clean({**question(1), "options": ["a", "b", "c", "All of the above"]}) and not exam.clean({**question(1), "answer": 4})
    assert exam.clean({**question(1), "answer": "C"})["answer"] == 2 and exam.clean({**question(1), "answer": "٣"})["answer"] == 3
    assert exam.clean({"type": "tf", "text": "الماء سائل", "answer": "خطأ"})["answer"] == 1
    for t in ("ما هو موضوع الدرس الثاني في الفصل الثاني وفق الفهرس؟", "ما عنوان الوحدة الأولى؟", "ما اسم الوحدة الثالثة؟", "كم عدد دروس هذه الوحدة؟",
              "وفقًا للفهرس، ماذا يأتي بعد الخلية؟", "في أي درس نتعلم انقسام الخلايا؟", "What is the title of the second lesson?", "Which chapter is about cells?"):
        assert not exam.clean({**question(1), "text": t}), t
    for t in ("ما وحدة قياس القوة؟", "ما اسم الوحدة البنائية للبروتين؟", "في أي فصل تتساقط أوراق الأشجار؟", "ما الدرس المستفاد من القصة؟",
              "ما وظيفة الفهرس في قاعدة البيانات؟", "كم عدد فصول السنة؟", "What is the name of the unit of force?"):
        assert exam.clean({**question(1), "text": t}), t
    assert not exam.clean({"type": "tf", "text": "يتناول الدرس الثاني الوراثة", "answer": True})
    cut = '{"questions":[' + json.dumps(question(1)) + "," + json.dumps(question(2)) + ',{"type":"mcq","te'
    assert len(exam.question_list(cut)) == 2
    assert skills.key_of("القِراءة") == skills.key_of("القراءه")


def test_lesson_sends_no_student(school, provider):
    service, cls, quiz = school
    service.do_ai_link({"id": "gemini", "key": "test-key-gemini"})
    for st in roster.students_of(service.store, cls)[:4]:
        service.do_scan_save({"quizId": quiz["id"], "studentId": st["id"], "answers": ["D"] * 10})
    gid = service.do_results({"quizId": quiz["id"]})["groups"][0]["id"]
    made = service.do_lesson_make({"quizId": quiz["id"], "groupId": gid})["lesson"]
    assert len(made["quiz"]) == 5 and made["exercises"][1]["answer"] == "0"
    sent = json.dumps(provider.calls[-1][1])
    assert "NumberA" not in sent and "101" not in sent
    for kind in ("lesson", "lesson-teacher"):
        assert service.build({"quizId": quiz["id"], "groupId": gid, "kind": kind})[1][:4] == b"%PDF"


def test_backup_and_restore(school, tmp_path):
    service, cls, quiz = school
    path = tmp_path / "b.gradal"
    service.do_ai_link({"id": "gemini", "key": "test-key-gemini"})
    assert service.do_backup({"path": str(path)})["ok"]
    service.do_quiz_delete({"quizId": quiz["id"]})
    assert service.do_restore({"path": str(path)})["ok"] and service.store.get("quizzes", quiz["id"])
    assert service.ai.linked
    (tmp_path / "x.gradal").write_bytes(b"no")
    with pytest.raises(UserError):
        service.do_restore({"path": str(tmp_path / "x.gradal")})


def test_every_message_has_both_languages(service):
    lang.set_language("ar")
    with pytest.raises(UserError, match="اكتب اسم الاختبار"):
        service.do_quiz_save({"questionCount": 10})
    lang.set_language("en")
    with pytest.raises(UserError, match="Write the test's name"):
        service.do_quiz_save({"questionCount": 10})


def test_window_module_loads_on_a_mac():
    """mac/main.py takes file_types from gd.flyout, so nothing Windows-only may run when it is imported."""
    import subprocess
    import sys
    code = ("import ctypes, sys; sys.platform = 'darwin'; ctypes.__dict__.pop('WinDLL', None); "
            "from gd.flyout import file_types; assert file_types('pdf') == ('PDF (*.pdf)',)")
    subprocess.run([sys.executable, "-c", code], check=True)


def test_the_window_is_whole_on_every_screen():
    """The page keeps its own size at every display scale, and is drawn smaller where the screen is too short for it."""
    from gd.flyout import HEIGHT, WIDTH, fit
    assert fit((0, 0, 1920, 1032), 1) == (WIDTH, HEIGHT, 1.0)
    assert fit((0, 0, 1920, 1008), 1.5) == (round(WIDTH * 1.5), round(HEIGHT * 1.5), 1.0)
    for room, scale in ((996, 1.75), (708, 1.25), (696, 1.5)):
        width, height, zoom = fit((0, 0, 1366, room), scale)
        assert height <= room and zoom < 1
        assert abs(height / (scale * zoom) - HEIGHT) < 1 and abs(width / (scale * zoom) - WIDTH) < 1
