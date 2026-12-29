"""CI: opens the built app with invented classes and grades, asks its server, takes a picture and closes it."""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
APP = REPO / "mac" / "dist" / "Gradal Desktop.app" / "Contents" / "MacOS" / "Gradal Desktop"
os.environ["GRADAL_KEYS"] = "memory"
sys.path[:0] = [str(REPO / "app"), str(REPO / "app" / "tests")]

import demo_data  # noqa: E402
from gd import paths  # noqa: E402
from gd.service import Service  # noqa: E402
from gd.store import Store  # noqa: E402

paths.ensure()
service = Service(Store(paths.DATA))
service.opens = False
service.do_settings({"language": "ar"})
demo_data.fill(service, "ar")
picture = REPO / "screens" / "mac-window.png"
picture.parent.mkdir(exist_ok=True)
app = subprocess.Popen([str(APP)], env=os.environ | {"GRADAL_PICTURE": str(picture)})
session = paths.DATA / "session.json"
for _ in range(90):
    if session.exists():
        break
    time.sleep(1)
where = json.loads(session.read_text())


def ask(command, secret=where["secret"]):
    request = urllib.request.Request(f"http://127.0.0.1:{where['port']}/api/{command}", b"{}", {"x-gd": secret, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        return json.loads(reply.read())


time.sleep(12)
started = time.time()
state = ask("state")
assert time.time() - started < 3, f"the window waited {time.time() - started:.1f} s for its data"
assert state["os"] == "mac" and len(state["quizzes"]) == 3, state["os"]
try:
    ask("state", "wrong")
    raise SystemExit("the server answered without the secret")
except urllib.error.HTTPError as error:
    assert error.code == 403
assert ask("phone_link")["ok"]
assert json.loads(urllib.request.urlopen("http://127.0.0.1:47815/hello", timeout=10).read())["app"] == "gradal-desktop"

from PIL import Image  # noqa: E402
from Quartz import CGWindowListCopyWindowInfo, kCGNullWindowID, kCGWindowListOptionOnScreenOnly  # noqa: E402
mine = [dict(w["kCGWindowBounds"]) for w in CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, kCGNullWindowID)
        if w["kCGWindowOwnerPID"] == app.pid and w["kCGWindowBounds"]["Height"] > 300]
assert mine and mine[0]["Width"] >= 460, "no window on the screen"
for _ in range(20):
    if picture.exists():
        break
    time.sleep(1)
shades = len(Image.open(picture).convert("RGB").resize((200, 300)).getcolors(60_000))
assert shades > 200, f"the window is almost empty ({shades} colours)"
print("window", mine[0], "colours", shades)
subprocess.run([str(APP), "--quit"], check=True)
assert app.wait(40) == 0
print("the app opened, answered and closed")

# A Mac set to larger text leaves less height than the window's own: it opens inside it, and the page is drawn whole.
short = picture.with_name("mac-short.png")
app = subprocess.Popen([str(APP)], env=os.environ | {"GRADAL_PICTURE": str(short), "GRADAL_ROOM": "550"})
for _ in range(60):
    if short.exists():
        break
    time.sleep(1)
mine = [dict(w["kCGWindowBounds"]) for w in CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, kCGNullWindowID)
        if w["kCGWindowOwnerPID"] == app.pid and w["kCGWindowBounds"]["Height"] > 300]
assert mine and mine[0]["Height"] <= 550, mine
print("on a short screen", mine[0])
subprocess.run([str(APP), "--quit"], check=True)
assert app.wait(40) == 0
