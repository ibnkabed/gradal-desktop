"""Writes a test from a book's pages: one provider writes the questions as JSON, fixed code checks each one, a second
linked provider reviews them against the text and the faulty ones are written again, then the right letters are spread
evenly. The teacher reviews the draft before anything is printed.
"""
from __future__ import annotations

import json
import random
import re
import unicodedata

from . import books, skills
from .lang import UserError, tr
from .skills import norm, squash

MAX_TEXT = 60000
PER_CALL, EXTRA_CALLS = 12, 2      # twelve questions stay under the 4096 tokens a free model may stop at
MIN_QUESTIONS, MAX_QUESTIONS = 5, 60
SECTION_NAMES = {"ar": {"mcq": "اختيار من متعدد", "tf": "صح أو خطأ"}, "en": {"mcq": "Multiple Choice", "tf": "True or False"}}
TRANSCRIBE = ("Transcribe all the text of these pages faithfully, in their original language and reading order. "
              "Plain text only, no commentary.")
BANNED = re.compile(r"all of the above|none of the above|جميع ما سبق|كل ما سبق|لا شيء مما سبق|جميع الإجابات", re.I)
OUTLINE = re.compile(
    r"(وفق|حسب)[ًا]*\s+ل?(ل|ال)?(فهرس|جدول\s+المحتويات|محتويات\s+(الكتاب|الوحدة|الفصل))|(ورد|جاء|ذكر|يظهر|المذكور|الوارد)\S*\s+في\s+(ال)?فهرس"
    r"|(عنوان|موضوع)\s+(هذا\s+|هذه\s+)?(الدرس|الوحدة|الفصل|الباب)(?!\w|\s+(الوطنية|العربية|الإسلامية))"
    r"|(الدرس|الوحدة|الفصل|الباب)\s+(الأولى?|الاولى?|الثانية?|الثالثة?|الرابعة?|الخامسة?|السادسة?|السابعة?|الثامنة?|التاسعة?|العاشرة?|\d+)(?!\w)\s+((في|من)\s+(الدرس|الوحدة|الفصل|الباب|الكتاب|المقرر|المنهج|الجزء)|[يت]تناول|عنوان|بعنوان)"
    r"|(اسم|[يت]تناول(ه|ها)?|[يت]تحدث\s+(عنه|عنها))\s+(الدرس|الوحدة|الفصل|الباب)\s+(الأولى?|الاولى?|الثانية?|الثالثة?|الرابعة?|الخامسة?|السادسة?|السابعة?|الثامنة?|التاسعة?|العاشرة?|\d+)(?!\w)"
    r"|عدد\s+(دروس|وحدات|فصول|أبواب)\s+(هذا\s+|هذه\s+)?(الكتاب|الوحدة|الفصل|الباب|المقرر|المنهج)(?!\w)|كم\s+درس[ًا]*\s|في\s+أي\s+(درس|صفحة)(?!\w)"
    r"|\b(according\s+to|per|listed\s+in|shown\s+in)\s+the\s+table\s+of\s+contents\b|\b(title|topic)\s+of\s+(the\s+|this\s+)?((first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+)?(unit|lesson|chapter)\b"
    r"|\bname\s+of\s+(the\s+)?((first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+(unit|lesson|chapter)|(unit|lesson|chapter)\s+\d+)\b|\bwhich\s+(lesson|chapter|page)\b|\bhow\s+many\s+(lessons|chapters)\b", re.I)
SHAPE = ('{"questions":[{"type":"mcq","text":"...","options":["...","...","...","..."],"answer":0,"skill":"...",'
         '"why":["","...","...","..."]},{"type":"tf","text":"...","answer":true,"skill":"..."}]}')


# ---------- prompts ----------
def system_prompt(language: str) -> str:
    if language == "ar":
        return ("أنت معلم خبير يكتب أسئلة اختبار مدرسي من صفحات الكتاب المعطاة فقط، بالعربية الفصحى السليمة. "
                "القواعد: كل سؤال يُجاب من النص وحده؛ اسأل عن المادة العلمية نفسها لا عن الكتاب: لا تسأل عن الفهرس ولا عن أسماء الوحدات والفصول والدروس أو موضوعاتها أو ترتيبها أو عددها، ولا عن الغلاف أو المؤلفين أو قائمة الأهداف، وتجاهل هذه الأجزاء إن وردت في النص؛ لا تكرار في المعنى؛ عبارة السؤال قصيرة وواضحة (لا تتجاوز 150 حرفًا)؛ "
                "في الاختيار من متعدد أربعة بدائل مختلفة ومعقولة وقصيرة، واحد منها فقط صحيح، ولا «جميع ما سبق» ولا «لا شيء مما سبق»؛ "
                "في الصح والخطأ عبارة واحدة صحيحة تمامًا أو خاطئة تمامًا بحسب النص، بلا نفي مزدوج؛ "
                "لكل سؤال skill: اسم قصير للمهارة التي يقيسها (كلمتان إلى خمس)، ومهارات الاختبار كله من 3 إلى 6 تتكرر بالكلمات نفسها حرفيًا؛ "
                "وفي الاختيار من متعدد why: لكل بديل خاطئ الفهم الخاطئ الذي يجعل الطالب يختاره في عشر كلمات على الأكثر، بلا ذكر حرف البديل أو رقمه، "
                "وبالكلمات نفسها إن تكرر الخطأ نفسه في سؤال آخر، ونص فارغ للبديل الصحيح. "
                "أعد JSON فقط بهذا الشكل: " + SHAPE + " حيث answer في الاختيار رقم البديل الصحيح من 0 إلى 3، وعناصر why بترتيب البدائل.")
    return ("You are an experienced school teacher writing a classroom test only from the given textbook pages, in clear correct "
            "English. Rules: every question is answerable from the text alone; ask about the subject itself, never about the book: nothing on the table of contents, the names, topics, order or number of units, chapters and lessons, the cover, the authors or the list of objectives, and ignore those parts of the text; no two questions test the same point; stems are short "
            "and clear (max 150 characters); multiple choice has four different, plausible, short options with exactly one correct, "
            "never 'all/none of the above'; true/false statements are fully true or fully false according to the text, no double "
            "negatives; every question has a skill: a short name (two to five words) of the skill it measures, with 3 to 6 skills for "
            "the whole test, repeated word for word; multiple choice also has why: for each wrong option the misunderstanding that "
            "leads a student to choose it, ten words at most, never naming an option's letter or number, in the same words when "
            "another question has the same mistake, and an empty text for the correct option. Return JSON only, shaped: " + SHAPE +
            " where a multiple-choice answer is the index 0-3 of the correct option and why follows the order of the options.")


def user_prompt(request: dict, text: str, need: dict, avoid: list[str], known: list[str], mistakes: list[str]) -> str:
    ar = request["language"] == "ar"
    asks = []
    if need["mcq"]:
        asks.append(f"{need['mcq']} " + ("سؤال اختيار من متعدد" if ar else "multiple-choice questions"))
    if need["tf"]:
        asks.append(f"{need['tf']} " + ("عبارة صح أو خطأ" if ar else "true/false statements"))
    subject, grade = request["subject"] or "-", request["grade"] or "-"
    head = (f"المادة: {subject}. الصف: {grade}. اكتب {' و'.join(asks)}، موزعة على النص كله." if ar else
            f"Subject: {subject}. Grade: {grade}. Write {' and '.join(asks)}, spread over the whole text.")
    if request["notes"]:
        head += ("\nملاحظة المعلم: " if ar else "\nTeacher's note: ") + request["notes"]
    if avoid:
        head += ("\nلا تكرر هذه الأسئلة الموجودة:\n" if ar else "\nDo not repeat these existing questions:\n") + \
            "\n".join(f"- {t}" for t in avoid[:60])
    if known:
        head += ("\nالمهارات المستعملة في هذا الاختبار، فاستعمل أسماءها حرفيًا ولا تتجاوز 6 مهارات للاختبار كله: " if ar else
                 "\nSkills already used in this test; use these names word for word, and at most 6 skills in the whole test: ") + \
            ("؛ " if ar else "; ").join(known)
    if mistakes:
        head += ("\nأخطاء كُتبت من قبل، فإن تكرر أحدها فاكتبه بكلماته نفسها:\n" if ar else
                 "\nMistakes already described; when one comes again, use the same words:\n") + "\n".join(f"- {t}" for t in mistakes[:60])
    return head + ("\n\nنص الصفحات:\n" if ar else "\n\nThe pages:\n") + text


def review_messages(request: dict, text: str, questions: list[dict]) -> list[dict]:
    ar = request["language"] == "ar"
    system = ("أنت مراجع أسئلة دقيق. افحص كل سؤال على النص: هل الإجابة المعلّمة صحيحة يقينًا من النص؟ هل يوجد بديل آخر صحيح أيضًا؟ "
              'هل اللغة سليمة والسؤال واضح؟ هل يسأل عن المادة العلمية نفسها لا عن فهرس الكتاب أو أسماء وحداته ودروسه؟ أعد JSON فقط: {"bad":[{"n":رقم,"why":"السبب"}]} ولا تذكر السليم.' if ar else
              "You are a strict question reviewer. Check each question against the text: is the marked answer certainly correct from the "
              "text? Is another option also correct? Is the language correct and the stem clear? Does it ask about the subject itself, not about the table of contents or the names of units and lessons? Return JSON only: "
              '{"bad":[{"n":number,"why":"reason"}]} listing only the faulty ones.')
    shown = [{"n": i + 1, "type": q["kind"], "text": q["text"], **({"options": q["options"], "answer": q["answer"]} if q["kind"] == "mcq"
                                                                    else {"answer": q["answer"] == 0})} for i, q in enumerate(questions)]
    return [{"role": "system", "content": system},
            {"role": "user", "content": ("الأسئلة:\n" if ar else "Questions:\n") + json.dumps(shown, ensure_ascii=False)
             + ("\n\nالنص:\n" if ar else "\n\nThe text:\n") + text}]


# ---------- reading a reply ----------
def parse_json(reply: str) -> dict:
    """The reply as an object: without ``` fences, else the outermost {...}, else {}."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(reply or "").strip())
    for candidate in (text, (re.search(r"\{.*\}", text, re.S) or [""])[0]):
        try:
            out = json.loads(candidate)
            return out if isinstance(out, dict) else {}
        except ValueError:
            continue
    return {}


def question_list(reply: str) -> list:
    """The questions of a reply; one cut short by the model's limit still gives its complete ones."""
    whole = parse_json(reply).get("questions")
    if isinstance(whole, list):
        return whole
    out, decoder, at = [], json.JSONDecoder(), reply.find("[") + 1
    while at > 0:
        at = reply.find("{", at)
        if at < 0:
            break
        try:
            one, at = decoder.raw_decode(reply, at)
            out.append(one)
        except ValueError:
            break
    return out


def _decimal(s: str) -> int | None:
    s = s.strip()
    return int("".join(str(unicodedata.decimal(c)) for c in s)) if 0 < len(s) <= 6 and all(unicodedata.decimal(c, None) is not None for c in s) else None


def _text(v) -> str:
    return "" if v is None or isinstance(v, (dict, list)) else str(v)


def clean_reasons(value, answer: int) -> list[str]:
    if not isinstance(value, list) or len(value) not in (3, 4):
        return []
    out = [squash(v)[:skills.MAX_REASON] if isinstance(v, str) and skills.key_of(v) else "" for v in value]
    if len(out) == 3:
        out.insert(answer, "")
    out[answer] = ""
    return out if any(out) else []


def asks_outline(text: str) -> bool:
    """Whether a stem asks about the book's outline (its contents page, the names or order of its units), not its subject."""
    return OUTLINE.search(text) is not None


def clean(raw) -> dict | None:
    """One question that passes the local checks, or None."""
    if not isinstance(raw, dict):
        return None
    kind, text = _text(raw.get("type")).lower(), squash(_text(raw.get("text")))
    if kind not in ("mcq", "tf") or not 5 <= len(text) <= 220 or asks_outline(text):
        return None
    skill = squash(raw["skill"]) if isinstance(raw.get("skill"), str) else ""
    skill = skill if len(skill) <= skills.MAX_SKILL and skills.key_of(skill) else ""
    answer = raw.get("answer")
    if kind == "tf":
        if isinstance(answer, str):
            word = answer.strip().lower()
            answer = True if word in ("true", "صح", "صحيح", "t", "1") else False if word in ("false", "خطأ", "خاطئ", "f", "0") else None
        if not isinstance(answer, bool):
            return None
        return {"kind": "tf", "text": text, "options": [], "answer": 0 if answer else 1, "skill": skill, "reasons": []}
    options = raw.get("options")
    options = [squash(_text(o)) for o in options] if isinstance(options, list) else []
    if len(options) != 4 or any(not o or len(o) > 90 or BANNED.search(o) for o in options) or len({squash(o).lower() for o in options}) != 4:
        return None
    if isinstance(answer, str):
        word = answer.strip().upper()
        answer = "ABCD".index(word) if len(word) == 1 and word in "ABCD" else _decimal(word)
    if isinstance(answer, bool) or not isinstance(answer, int) or not 0 <= answer <= 3:
        return None
    return {"kind": "mcq", "text": text, "options": options, "answer": answer, "skill": skill, "reasons": clean_reasons(raw.get("why"), answer)}


def balance(questions: list[dict], rng: random.Random | None = None) -> None:
    """Shuffles each question's options so that the right letters are spread evenly, never three alike in a row."""
    rng = rng or random.Random()
    mcq = [q for q in questions if q["kind"] == "mcq"]
    pool = [i % 4 for i in range(len(mcq))]
    for _ in range(200):
        rng.shuffle(pool)
        if not any(a == b == c for a, b, c in zip(pool, pool[1:], pool[2:])):
            break
    for q, target in zip(mcq, pool):
        order = [i for i in range(4) if i != q["answer"]]
        rng.shuffle(order)
        order.insert(target, q["answer"])
        q["options"] = [q["options"][i] for i in order]
        if q["reasons"]:
            q["reasons"] = [q["reasons"][i] for i in order]
        q["answer"] = target


# ---------- the job ----------
def normalise(raw: dict) -> dict:
    def cut(key, n):
        return squash(raw.get(key))[:n]

    def count(key):
        try:
            return max(0, int(raw.get(key) or 0))
        except (TypeError, ValueError):
            return 0
    out = {"name": cut("name", 80), "subject": cut("subject", 60), "grade": cut("grade", 60), "notes": str(raw.get("notes") or "").strip()[:500],
           "language": "ar" if raw.get("language") == "ar" else "en", "bookId": str(raw.get("bookId") or ""),
           "pageFrom": raw.get("pageFrom"), "pageTo": raw.get("pageTo"), "mcq": count("mcq"), "tf": count("tf"),
           "classIds": [c for c in raw.get("classIds") or [] if isinstance(c, str)]}
    if not out["name"]:
        raise UserError(tr("اكتب اسم الاختبار", "Write the test's name"))
    if not MIN_QUESTIONS <= out["mcq"] + out["tf"] <= MAX_QUESTIONS:
        raise UserError(tr(f"مجموع الأسئلة من {MIN_QUESTIONS} إلى {MAX_QUESTIONS}", f"The questions must total {MIN_QUESTIONS} to {MAX_QUESTIONS}"))
    return out


class Writer:
    def __init__(self, store, ai, request: dict, progress=lambda text: None, stopped=lambda: False):
        self.store, self.ai, self.progress, self.stopped = store, ai, progress, stopped
        self.request = normalise(request)
        self.book = store.get("books", self.request["bookId"])
        if not self.book:
            raise UserError(tr("اختر الكتاب", "Choose the book"))
        self.request["pageFrom"], self.request["pageTo"] = books.check_range(self.book, self.request["pageFrom"], self.request["pageTo"])
        self.used: list[str] = []

    def _source(self) -> str:
        r = self.request
        text, readable = books.pages_text(self.store, self.book, r["pageFrom"], r["pageTo"])
        if not readable:
            self.progress(tr("صفحات الكتاب صور: يقرؤها Gemini…", "The pages are images: Gemini is reading them…"))
            text = self.ai.read_pdf(books.pages_pdf(self.store, self.book, r["pageFrom"], r["pageTo"]), TRANSCRIBE).strip()
            if len(text) < 200:
                raise UserError(tr("لم يُستخرج نص كافٍ من هذه الصفحات", "Not enough text could be read from these pages"))
        return text[:MAX_TEXT]

    def _missing(self, have: list[dict]) -> dict:
        return {k: self.request[k] - sum(q["kind"] == k for q in have) for k in ("mcq", "tf")}

    @staticmethod
    def _batch(missing: dict) -> dict:
        mcq = min(max(missing["mcq"], 0), PER_CALL)
        return {"mcq": mcq, "tf": min(max(missing["tf"], 0), PER_CALL - mcq)}

    def _round(self, text: str, need: dict, have: list[dict]) -> list[dict]:
        known = skills.distinct(q["skill"] for q in have)
        prompt = user_prompt(self.request, text, need, [q["text"] for q in have], known, skills.distinct(t for q in have for t in q["reasons"]))
        reply, pid = self.ai.chat([{"role": "system", "content": system_prompt(self.request["language"])}, {"role": "user", "content": prompt}])
        self.used.append(pid)
        seen, out = {norm(q["text"]) for q in have}, []
        for raw in question_list(reply):
            q = clean(raw)
            if not q or norm(q["text"]) in seen or sum(x["kind"] == q["kind"] for x in out) >= need[q["kind"]]:
                continue
            q["skill"] = skills.canonical(q["skill"], known)
            if q["skill"] and q["skill"] not in known:
                known.append(q["skill"])
            seen.add(norm(q["text"]))
            out.append(q)
        return out

    def run(self) -> dict:
        from .ai import AIError
        r, total = self.request, self.request["mcq"] + self.request["tf"]
        self.progress(tr("أقرأ صفحات الكتاب…", "Reading the pages…"))
        text, items = self._source(), []
        for call in range(-(-total // PER_CALL) + EXTRA_CALLS):
            need = self._batch(self._missing(items))
            if not any(need.values()) or self.stopped():
                break
            self.progress(tr("أكتب الأسئلة…", "Writing the questions…") if call == 0 else
                          tr(f"كُتب {len(items)} من {total}، أكمل الباقي…", f"{len(items)} of {total} written, continuing…"))
            try:
                items += self._round(text, need, items)
            except AIError:
                if not items:
                    raise
                break                                      # what is written already is kept for the teacher
        if self.stopped():
            raise UserError(tr("أُلغيت الكتابة", "Cancelled"))
        items = self._review(text, items)
        items = [q for k in ("mcq", "tf") for q in items if q["kind"] == k]
        if not items:
            raise UserError(tr("لم يُكتب أي سؤال صالح. جرّب صفحات أخرى أو مزوّدًا آخر.", "No valid question was written. Try other pages or another provider."))
        balance(items)
        return {"request": r, "questions": items, "providers": sorted(set(self.used)), "short": total - len(items)}

    def _review(self, text: str, items: list[dict]) -> list[dict]:
        from .ai import AIError
        writer = self.used[0] if self.used else ""
        if not items or not any(e["id"] != writer for e in self.ai.linked):
            return items
        self.progress(tr("مزوّد ثانٍ يراجع الأسئلة على النص…", "A second provider is checking the questions against the text…"))
        try:
            reply, pid = self.ai.chat(review_messages(self.request, text, items), 0.1, exclude=(writer,))
            self.used.append(pid)
            bad = set()
            for one in parse_json(reply).get("bad") or []:
                n = one.get("n") if isinstance(one, dict) else None
                n = _decimal(n) if isinstance(n, str) else n
                if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= len(items):
                    bad.add(n - 1)
            if not bad:
                return items
            self.progress(tr(f"أعيد كتابة ما لم يجتز المراجعة ({len(bad)})…", f"Rewriting those that failed the check ({len(bad)})…"))
            fresh, rejected = [q for i, q in enumerate(items) if i not in bad], [items[i] for i in sorted(bad)]
            for _ in range(-(-len(bad) // PER_CALL)):
                need = self._batch(self._missing(fresh))
                if any(need.values()):
                    fresh += self._round(text, need, fresh + rejected)
            return fresh or items
        except AIError:
            return items                                   # without a second check the questions stay as written
