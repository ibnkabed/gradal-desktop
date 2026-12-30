import base64
import json

import pytest
from fastapi.testclient import TestClient

from gd import roster, store, sync
from gd.server import build_app

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200


@pytest.fixture
def phone(school):
    """A phone that has just linked by the QR code's text."""
    service, cls, quiz = school
    web = TestClient(service.sync.app())
    service.sync.new_code()
    code = service.sync.view()["code"]
    key = sync.code_key(code.lower().replace("-", " "))         # typed by hand, any case, any separator
    reply = web.post("/pair", content=sync.seal(key, {"deviceId": "phone-12345", "name": "My phone"}, "pair"))
    own = base64.b64decode(sync.unseal(key, reply.content, "pair-reply")["key"])

    def ask(data, device="phone-12345", with_key=own):
        r = web.post("/m", content=sync.seal(with_key, data, f"{device}:request"), headers={"x-device": device})
        return sync.unseal(own, r.content, f"{device}:reply") if r.status_code == 200 else r.status_code
    return service, cls, quiz, web, ask


def test_only_the_page_reaches_the_commands(service):
    web = TestClient(build_app(service, "secret"), base_url="http://127.0.0.1")
    assert web.post("/api/state", json={}).status_code == 403
    assert web.post("/api/state", json={}, headers={"x-gd": "secret"}).json()["version"]
    assert web.post("/api/state", json={}, headers={"x-gd": "secret", "host": "evil.example"}).status_code == 403
    assert web.post("/api/build", json={}, headers={"x-gd": "secret"}).status_code == 404
    bad = web.post("/api/quiz_save", json={"questionCount": 10}, headers={"x-gd": "secret"})
    assert bad.status_code == 400 and bad.json()["error"]


def test_linking_needs_the_code(school):
    service, *_ = school
    web = TestClient(service.sync.app())
    assert web.get("/hello").json()["app"] == "gradal-desktop"
    assert web.post("/pair", content=b"x" * 60).status_code == 401
    service.sync.new_code()
    wrong = sync.code_key("AAAA-AAAA-AAAA-AAAA")
    for _ in range(sync.MAX_TRIES):
        assert web.post("/pair", content=sync.seal(wrong, {"deviceId": "phone-12345"}, "pair")).status_code == 401
    assert not service.sync.code_alive()


def test_sync_both_ways(phone):
    service, cls, quiz, web, ask = phone
    assert service.sync.code == ""                                # a code links one phone
    first = ask({"op": "sync", "since": 0, "epoch": "", "scans": []})
    assert first["full"] and len(first["records"]["students"]) == 8 and first["records"]["quizzes"][0]["sheet"]["questionBubbles"]
    text = json.dumps(first)
    assert "nationalId" not in text and '"paper"' not in text
    scan = {"id": "0" * 8 + "-1", "quizId": quiz["id"], "studentId": None, "gradalId": "102", "answers": list("ABCDABCDAB"),
            "scannedAt": store.now_iso(), "updatedAt": store.now_iso(), "image": base64.b64encode(JPEG).decode()}
    lost = {**scan, "id": "0" * 8 + "-2", "quizId": "f" * 8}
    out = ask({"op": "sync", "since": first["rev"], "epoch": first["epoch"], "scans": [scan, lost]})
    assert out["accepted"] == [scan["id"]] and out["refused"] == [lost["id"]] and not out["full"]
    kept = service.store.get("scans", scan["id"])
    assert kept["studentId"] == roster.students_of(service.store, cls)[1]["id"] and kept["hasImage"]
    assert out["records"]["scans"][0]["studentId"] == kept["studentId"] and not out["records"]["quizzes"]
    assert base64.b64decode(ask({"op": "image", "scanId": scan["id"]})["image"]) == JPEG
    # corrected on the computer: the phone gets it, and the phone's older copy does not undo it
    service.do_scan_save({"id": scan["id"], "answers": ["A"] * 10})
    again = ask({"op": "sync", "since": out["rev"], "epoch": out["epoch"], "scans": [scan]})
    assert again["records"]["scans"][0]["answers"] == ["A"] * 10
    service.do_quiz_delete({"quizId": quiz["id"]})
    gone = ask({"op": "sync", "since": again["rev"], "epoch": again["epoch"]})
    assert gone["records"]["quizzes"][0]["deleted"]


def test_a_stranger_gets_nothing(phone):
    service, _, _, web, ask = phone
    assert ask({"op": "sync"}, with_key=b"1" * 32) == 401
    assert web.post("/m", content=b"{}", headers={"x-device": "phone-12345"}).status_code == 401
    assert web.post("/m", content=b"{}").status_code == 401
    service.do_phone_remove({"id": "phone-12345"})
    assert ask({"op": "sync"}) == 401


def test_a_draft_stays_on_the_computer(phone):
    service, _, quiz, _, ask = phone
    service.store.get("quizzes", quiz["id"])["draft"] = True
    first = ask({"op": "sync", "since": 0})
    assert not first["records"]["quizzes"]
    service.do_quiz_save({"id": quiz["id"], "approve": True})
    assert ask({"op": "sync", "since": first["rev"], "epoch": first["epoch"]})["records"]["quizzes"]


def test_a_phone_with_a_wrong_clock(phone):
    service, _, quiz, _, ask = phone
    from datetime import timedelta

    def ahead():
        return store.iso(store.now_dt() + timedelta(hours=3))
    fast = ahead()
    scan = {"id": "0" * 8 + "-9", "quizId": quiz["id"], "answers": ["B"] * 10, "gradalId": "101", "scannedAt": fast, "updatedAt": fast}
    ask({"op": "sync", "since": 0, "now": ahead(), "scans": [scan]})
    assert service.new_papers == 1
    assert store.parse_time(service.store.get("scans", scan["id"])["scannedAt"]) <= store.now_dt() + timedelta(seconds=2)
    service.do_scan_save({"id": scan["id"], "answers": ["C"] * 10})
    ask({"op": "sync", "since": 0, "now": ahead(), "scans": [scan]})
    assert service.store.get("scans", scan["id"])["answers"] == ["C"] * 10 and service.new_papers == 1


def test_support_opens_the_page_in_the_browser(service, monkeypatch):
    import webbrowser
    from gd.paths import VERSION
    opened = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    service.do_open({"what": "support"})
    assert len(opened) == 1 and opened[0].startswith(f"https://ibnkabed-support.pages.dev/?app=gradal-desktop&v={VERSION}&os=") and opened[0].endswith("&lang=en")
