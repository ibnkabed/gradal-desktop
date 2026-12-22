import json
import os
import sys
from pathlib import Path

os.environ["GRADAL_KEYS"] = "memory"
os.environ["GRADAL_LANG"] = "en"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from gd import ai as ai_module, keys, lang  # noqa: E402
from gd.service import Service  # noqa: E402
from gd.store import Store  # noqa: E402


def question(i, ar=False, kind="mcq", skill="Cells"):
    text = f"سؤال رقم {i} عن الخلية؟" if ar else f"What does part number {i} of the cell do?"
    if kind == "tf":
        return {"type": "tf", "text": text.replace("?", "."), "answer": i % 2 == 0, "skill": skill}
    return {"type": "mcq", "text": text, "options": [f"right {i}", f"wrong a{i}", f"wrong b{i}", f"wrong c{i}"], "answer": 0, "skill": skill,
            "why": ["", "mixes up the parts", "forgets the wall", "guesses"]}


class FakeProvider:
    """Answers like a chat provider, without any network."""

    def __init__(self):
        self.calls, self.n, self.bad, self.fail = [], 0, [], {}

    def __call__(self, url, headers, body, timeout):
        self.calls.append((url, body))
        if url.endswith("/models"):
            return {"data": [{"id": "models/gemini-3.5-flash"}, {"id": "models/gemini-3.8-flash"}, {"id": "gemini-3.9-flash-lite"}, {"id": "gpt-oss-120b"}]}
        for part, error in self.fail.items():
            if part in url:
                raise error
        user = body["messages"][1]["content"]
        if "strict question reviewer" in body["messages"][0]["content"]:
            return self.reply({"bad": self.bad})
        if "next lesson" in body["messages"][0]["content"]:
            return self.reply({"activity": ["1. Draw a cell", "2. Label it"], "exercises": [{"text": "Name a part", "answer": "Wall"}, {"text": "Count", "answer": 0}],
                               "quiz": [question(900 + i) for i in range(5)]})
        import re
        mcq, tf = re.search(r"(\d+) multiple-choice", user), re.search(r"(\d+) true/false", user)
        out = []
        for m, kind in ((mcq, "mcq"), (tf, "tf")):
            for _ in range(int(m[1]) if m else 0):
                self.n += 1
                out.append(question(self.n, kind=kind, skill="Cells" if self.n % 2 else "Energy"))
        return self.reply({"questions": out})

    @staticmethod
    def reply(data):
        return {"choices": [{"message": {"content": "```json\n" + json.dumps(data) + "\n```"}}]}


@pytest.fixture
def provider():
    return FakeProvider()


@pytest.fixture
def service(tmp_path, provider):
    lang.set_language("en")
    keys._memory.clear()
    store = Store(tmp_path / "data")
    s = Service(store, ai_module.AI(store, provider), tmp_path / "docs")
    s.ai.RETRY_WAIT = 0
    s.opens = False
    return s


@pytest.fixture
def school(service):
    """A class of eight and a ten-question test with a ready key and two skills."""
    service.do_roster_paste({"className": "8/1", "text": "\n".join(f"Student Number{c}" for c in "ABCDEFGH")})
    cls = service.store.current("classes")[0]
    quiz = service.do_quiz_save({"name": "Unit 1", "questionCount": 10, "language": "en", "classIds": [cls["id"]], "key": list("ABCDABCDAB"),
                                 "header": {"subject": "Science", "grade": "Grade 8"}, "sections": [{"name": "Part 1", "from": 1, "to": 6}, {"name": "Part 2", "from": 7, "to": 10}],
                                 "skills": [{"name": "Cells", "from": 1, "to": 5}, {"name": "Energy", "from": 6, "to": 10}]})
    return service, cls, service.store.get("quizzes", quiz["id"])
