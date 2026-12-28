"""Invented classes, tests and grades (no real student, school or book) for pictures and for the phones' tests."""
import io
import random

from gd import ai, books, graded_paper, sheets
from gd.pdf import Page
from gd.store import iso, new_id, now_dt

NAMES = {"ar": ["أحمد سالم العمري", "إبراهيم خالد الحربي", "بدر ماجد الشهري", "تركي فهد الدوسري", "حسن علي الغامدي", "خالد عمر الزهراني", "راشد ناصر القحطاني",
                "زياد سعد المطيري", "سلطان محمد العتيبي", "صالح يوسف البلوي", "طارق عادل الجهني", "غسان فيصل السبيعي", "عمر حمد الرشيدي", "فارس وليد العنزي",
                "ماجد سامي السهلي", "نواف طلال المالكي", "هاني جابر الثقفي", "ياسر منصور الخالدي"],
         "en": ["Adam Reed", "Ben Carter", "Caleb Stone", "Daniel Brooks", "Ethan Cole", "Felix Gray", "George Hall", "Henry Ward", "Isaac Lane", "Jack Turner",
                "Kevin Moss", "Leo Grant", "Mason Clark", "Noah Price", "Owen Blake", "Peter Shaw", "Ryan Fox", "Sam Wells"]}
Q = {"ar": [("الخلية النباتية", "أي جزء من الخلية النباتية يصنع الغذاء باستخدام الضوء؟", ["البلاستيدة الخضراء", "النواة", "الفجوة العصارية", "الجدار الخلوي"]),
            ("الخلية النباتية", "ما الجزء الذي يحيط بالخلية النباتية ويعطيها شكلها الثابت؟", ["الجدار الخلوي", "الغشاء النووي", "السيتوبلازم", "الميتوكندريا"]),
            ("حالات المادة", "ماذا يحدث للماء السائل عند تبريده إلى الصفر المئوي؟", ["يتجمد", "يتبخر", "يغلي", "يتكثف"]),
            ("حالات المادة", "أي حالات المادة ليس لها شكل ثابت ولا حجم ثابت؟", ["الغازية", "الصلبة", "السائلة", "المتجمدة"]),
            ("القوة والحركة", "أي قوة تجذب الأجسام نحو مركز الأرض؟", ["الجاذبية", "الاحتكاك", "المغناطيسية", "الدفع"]),
            ("القوة والحركة", "أي قوة تعيق حركة جسم ينزلق على سطح خشن؟", ["الاحتكاك", "الجاذبية", "الطفو", "المرونة"]),
            ("الطاقة", "أي مصدر من مصادر الطاقة التالية متجدد؟", ["الرياح", "الفحم", "النفط", "الغاز الطبيعي"]),
            ("الطاقة", "إلى أي شكل يحول المصباح الطاقة الكهربائية؟", ["ضوء وحرارة", "طاقة كيميائية", "صوت فقط", "طاقة نووية"])],
     "en": [("Plant cells", "Which part of a plant cell makes food using light?", ["Chloroplast", "Nucleus", "Vacuole", "Cell wall"]),
            ("Plant cells", "Which part gives a plant cell its fixed shape?", ["Cell wall", "Nuclear membrane", "Cytoplasm", "Mitochondrion"]),
            ("States of matter", "What happens to liquid water when it is cooled to 0 °C?", ["It freezes", "It evaporates", "It boils", "It condenses"]),
            ("States of matter", "Which state of matter has no fixed shape and no fixed volume?", ["Gas", "Solid", "Liquid", "Ice"]),
            ("Forces and motion", "Which force pulls objects toward the centre of the Earth?", ["Gravity", "Friction", "Magnetism", "Thrust"]),
            ("Forces and motion", "Which force slows an object sliding on a rough surface?", ["Friction", "Gravity", "Buoyancy", "Elasticity"]),
            ("Energy", "Which of these energy sources is renewable?", ["Wind", "Coal", "Oil", "Natural gas"]),
            ("Energy", "What does a lamp turn electrical energy into?", ["Light and heat", "Chemical energy", "Sound only", "Nuclear energy"])]}
TF = {"ar": [("الخلية النباتية", "النواة هي مركز التحكم في الخلية.", 0), ("الطاقة", "الفحم مصدر طاقة متجدد.", 1)],
      "en": [("Plant cells", "The nucleus controls the activities of the cell.", 0), ("Energy", "Coal is a renewable energy source.", 1)]}


def people(language: str, group: int) -> list[str]:
    """Fifteen names for a class; the second class mixes other family names, so nobody is in both."""
    names = [n.split(" ") for n in NAMES[language]]
    return [" ".join(n if not group else names[(i + 3) % 18][:-1] + names[(i + 11) % 18][-1:]) for i, n in enumerate(names[:15])]


def questions(language: str) -> list[dict]:
    out = []
    for i, (skill, text, options) in enumerate(Q[language]):
        at, mixed = (i * 3 + 1) % 4, options[1:]
        mixed.insert(at, options[0])
        out.append({"kind": "mcq", "text": text, "options": mixed, "answer": at, "skill": skill})
    return out + [{"kind": "tf", "text": text, "answer": a, "skill": skill} for skill, text, a in TF[language]]


def page_image(service, quiz, student, class_name, answers) -> bytes:
    """A paper as the phone's camera sends it: the printed sheet with the student's bubbles filled."""
    from PIL import Image, ImageDraw
    pdf = sheets.make(quiz, service.store.settings, [{"name": student["name"], "number": student["gradalId"], "className": class_name}])
    image = Image.open(io.BytesIO(books.page_png(pdf, 0, 1000))).convert("RGB")
    draw, k = ImageDraw.Draw(image), 1000 / 210
    for i, a in enumerate(answers):
        for c in a:
            x, y = quiz["sheet"]["questionBubbles"][i]["ABCD".index(c)]
            draw.ellipse([(x - 1.9) * k, (y - 1.9) * k, (x + 1.9) * k, (y + 1.9) * k], fill=(45, 50, 66))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=70)
    return out.getvalue()


def paper_image(service, quiz, answers) -> bytes:
    """A question paper as the phone sends it: its pages under each other, the student's circles filled."""
    from PIL import Image, ImageDraw
    sheet = quiz["paperSheets"][-1]
    pdf, _ = graded_paper.make(quiz, service.store.settings, sheet["code"])
    pages = [Image.open(io.BytesIO(books.page_png(pdf, n, 1000))).convert("RGB") for n in range(sheet["pages"])]
    k = 1000 / 210
    for q, a in zip(sheet["questions"], answers):
        for c in a:
            x, y = q["bubbles"]["ABCD".index(c)]
            ImageDraw.Draw(pages[q["page"] - 1]).ellipse([(x - 1.9) * k, (y - 1.9) * k, (x + 1.9) * k, (y + 1.9) * k], fill=(45, 50, 66))
    tall = Image.new("RGB", (pages[0].width, sum(i.height for i in pages)))
    for n, i in enumerate(pages):
        tall.paste(i, (0, n * i.height))
    out = io.BytesIO()
    tall.save(out, "JPEG", quality=70)
    return out.getvalue()


def book(language: str) -> bytes:
    p = Page()
    for i in range(24):
        p.add_page()
        p.put(105, 30, ("العلوم" if language == "ar" else "Science") + f" {i + 1}", 8, "middle", True)
        for k, (_, text, _) in enumerate(Q[language]):
            p.put(190 if language == "ar" else 20, 60 + k * 12, text, 4, "end" if language == "ar" else "start")
    return p.data()


def fill(service, language: str = "ar", graded: bool = True) -> dict:
    ar, s = language == "ar", service.store
    service.do_settings({"schoolName": "مدرسة الأمل" if ar else "Hope School", "teacher": "أ. سامي الراشد" if ar else "Mr. Sam Reed"})
    for i, name in enumerate(["ثاني متوسط أ", "ثاني متوسط ب"] if ar else ["Grade 8 A", "Grade 8 B"]):
        service.do_roster_paste({"className": name, "text": "\n".join(people(language, i))})
    classes = s.current("classes")
    import base64
    service.do_book_add({"name": ("العلوم - الفصل الأول" if ar else "Science - Term 1") + ".pdf", "data": base64.b64encode(book(language)).decode()})
    s.data["ai"] = [{"id": "gemini", "model": "gemini-3.8-flash", "error": ""}]
    from gd import keys
    keys.put("gemini", "demo")
    head = {"subject": "العلوم" if ar else "Science", "grade": "ثاني متوسط" if ar else "Grade 8"}
    ids = {}
    for k, (name, day, which) in enumerate([("اختبار قصير: الخلية" if ar else "Quiz: Plant Cells", "2026-11-15", 0), ("اختبار الفترة الأولى" if ar else "Term 1 Test", "2026-12-06", 0),
                                            ("اختبار الوحدة الثانية" if ar else "Unit 2 Test", "2026-12-20", 1)]):
        qid = service.do_quiz_save({"name": name, "language": language, "date": day, "classIds": [c["id"] for c in classes[: 2 if k else 1]], "questions": questions(language), "header": head,
                                    "folder": ("الفصل الأول" if ar else "Term 1") if k < 2 else ""})["id"]
        ids[which] = qid
        quiz = s.get("quizzes", qid)
        if not graded or k == 2:
            continue
        for c in classes[: 2 if k else 1]:
            for i, st in enumerate(x for x in s.all("students") if c["id"] in x["classIds"]):
                if i == 14:
                    continue                              # one absent student
                weak = .45 if i % 5 == 0 else .82 if i % 3 else .95
                answers = [a if random.random() < (weak - (.35 if q["skill"] in ("الطاقة", "Energy") else 0)) else random.choice([x for x in ("AB" if q["kind"] == "tf" else "ABCD") if x != a])
                           for a, q in zip(quiz["key"], quiz["paper"]["questions"])]
                scan = {"id": new_id(), "quizId": qid, "studentId": st["id"], "gradalId": st["gradalId"], "answers": answers, "scannedAt": iso(now_dt()), "edited": False, "hasImage": i < 3, "deleted": False}
                if i < 3:
                    path = s.image_path(scan["id"])
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if k:                                 # the term's test is graded on its question paper
                        scan["paperCode"] = quiz["paperSheets"][-1]["code"]
                    path.write_bytes(paper_image(service, quiz, answers) if k else page_image(service, quiz, st, c["name"], answers))
                s.put("scans", scan)
    s.save()
    return ids


assert ai                                                 # the providers' list must load before the demo links one
