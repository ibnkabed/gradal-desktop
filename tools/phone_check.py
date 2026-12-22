"""The computer's side of the phones' tests: a real Gradal Desktop store and sync server with invented classes and tests.

    python tools/phone_check.py serve ar <folder>     fills the data, keeps the link code alive, offers a photo of a paper
    python tools/phone_check.py check <folder>        what the phone did must have reached the computer, exactly

`<folder>/case.json` tells the phone's test what to use (the code, the names); the same file and the pictures are at
http://127.0.0.1:47816/ for the Android emulator (10.0.2.2 there).
"""
import asyncio
import functools
import http.server
import json
import os
import random
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = "GRADALSCAN234567"
BLANK, DOUBLE = 6, 4


def serve(language: str, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    os.environ.update(GRADAL_DATA=str(out / "data"), GRADAL_DOCUMENTS=str(out / "docs"), GRADAL_KEYS="memory", GRADAL_LANG=language)
    sys.path[:0] = [str(ROOT / "app"), str(ROOT / "app" / "tests")]
    import segno
    from PIL import Image

    import demo_data
    from gd import paths
    from gd.service import Service
    from gd.store import Store

    random.seed(7)
    paths.ensure()
    service = Service(Store(paths.DATA))
    service.opens = False
    service.do_settings({"language": language})
    store, quiz = service.store, service.store.get("quizzes", demo_data.fill(service, language)[1])
    cls = store.current("classes")[0]
    people = sorted((s for s in store.all("students") if cls["id"] in s["classIds"]), key=lambda s: s["order"])
    answers = list(quiz["key"])
    answers[1] = next(c for c in "ABCD" if c != answers[1])
    answers[DOUBLE] = "".join(sorted(answers[DOUBLE] + next(c for c in "ABCD" if c != answers[DOUBLE])))
    answers[BLANK] = ""
    # the paper as a phone takes it: on a desk, a little turned
    import io
    paper = Image.open(io.BytesIO(demo_data.page_image(service, quiz, people[2], cls["name"], answers)))
    desk = Image.new("RGB", (1240, 1700), (112, 84, 62))
    turned = paper.convert("RGBA").rotate(2.4, Image.BICUBIC, expand=True)
    desk.paste(turned, ((1240 - turned.width) // 2, (1700 - turned.height) // 2), turned)
    desk.save(out / "photo.jpg", quality=88)
    segno.make(f"gradal://link?h=10.0.2.2,127.0.0.1&p=47815&c={CODE}", error="m").save(str(out / "qr.png"), scale=9, border=4)

    right = sum(a == k for a, k in zip(answers, quiz["key"]))
    case = {"language": language, "code": "-".join(CODE[i:i + 4] for i in range(0, 16, 4)), "link": f"gradal://link?h=10.0.2.2,127.0.0.1&p=47815&c={CODE}",
            "photo": str((out / "photo.jpg").resolve()), "quiz": quiz["name"], "quizId": quiz["id"], "className": cls["name"], "student": people[2]["name"], "studentId": people[2]["id"],
            "hand": people[3]["name"], "handId": people[3]["id"], "answers": answers, "key": quiz["key"], "right": right, "fix": f"q{DOUBLE + 1}" + answers[DOUBLE].replace(quiz["key"][DOUBLE], ""),
            "fixed": [quiz["key"][i] if i == DOUBLE else a for i, a in enumerate(answers)], "handTaps": [f"q{i + 1}{quiz['key'][i]}" for i in range(4)],
            "handAnswers": quiz["key"][:4] + [""] * (len(quiz["key"]) - 4)}
    # a busy computer: nobody gets an answer in the first seconds after a phone first asks, and linking must survive that
    plain, asked = service.sync.app, []

    def busy():
        app = plain()

        @app.middleware("http")
        async def late(request, go_on):
            asked.append(time.monotonic())
            print(time.strftime("%H:%M:%S"), "asked", request.url.path, flush=True)
            await asyncio.sleep(max(0, asked[0] + 5 - time.monotonic()))
            answer = await go_on(request)
            print(time.strftime("%H:%M:%S"), "answered", request.url.path, answer.status_code, flush=True)
            return answer
        return app
    service.sync.app = busy
    if not service.sync.start():
        raise SystemExit("the sync port is busy")
    socket.gethostname = lambda: "Office PC"               # the name the phone shows
    socket.getfqdn = lambda *_: "localhost"                # http.server asks for it, and a Mac may take half a minute
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out))
    threading.Thread(target=http.server.ThreadingHTTPServer(("0.0.0.0", 47816), handler).serve_forever, daemon=True).start()   # noqa: S104
    (out / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=1), encoding="utf-8")
    print("ready", flush=True)
    while True:                                            # one code links one phone; the tests link more than once
        if not service.sync.code_alive():
            service.sync.new_code()
            service.sync.code = CODE
        time.sleep(.3)


def check(out: Path) -> None:
    case = json.loads((out / "case.json").read_text(encoding="utf-8"))
    data = json.loads((out / "data" / "gradal.json").read_text(encoding="utf-8"))
    scans = [s for s in data["scans"] if s["quizId"] == case["quizId"] and not s.get("deleted")]
    by = {s["studentId"]: s for s in scans}
    assert data["devices"] and data["devices"][-1]["lastSync"], "no phone synced"
    paper, hand = by.get(case["studentId"]), by.get(case["handId"])
    assert paper, "the scanned paper did not arrive"
    assert paper["answers"] == case["fixed"] and paper["edited"], paper
    image = next((p for p in (out / "data").rglob(f"{paper['id']}.jpg")), None)
    assert paper["hasImage"] and image and image.stat().st_size > 20_000, "the paper's photo did not arrive"
    assert hand and hand["answers"] == case["handAnswers"] and not hand["hasImage"], hand
    assert len(scans) == 2, [s["studentId"] for s in scans]
    print(f"on the computer: {case['student']} {case['fixed']} with its photo, and {case['hand']} entered by hand")


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve(sys.argv[2], Path(sys.argv[3]).resolve())
    else:
        check(Path(sys.argv[2]).resolve())
