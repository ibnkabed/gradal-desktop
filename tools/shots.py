"""Opens every page of the window in a browser with the invented data (tools/demo.py), checks that nothing overflows
or fails, and saves a picture of each.

    python tools/shots.py <folder> [ar|en] [scale] [light|dark]
"""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT, LANGUAGE = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "ar"
SCALE = float(sys.argv[3]) if len(sys.argv) > 3 else 1.5
LOOK = sys.argv[4] if len(sys.argv) > 4 else "light"
PORT = 8791 + (LANGUAGE != "ar") + 2 * (LOOK == "dark")
OUT.mkdir(parents=True, exist_ok=True)
CHECK = """() => { const m = document.querySelector('#main'), r = m.getBoundingClientRect(), bad = [];
  if (m.scrollHeight > m.clientHeight + 1) bad.push('main overflows by ' + (m.scrollHeight - m.clientHeight));
  for (const e of m.querySelectorAll('button,input,select,b,.panel')) { const q = e.getBoundingClientRect(); if (q.width && (q.left < r.left - 1 || q.right > r.right + 1 || q.bottom > r.bottom + 1)) bad.push(e.tagName + ' ' + (e.dataset.a || e.textContent.slice(0, 30)) + ' outside'); }
  for (const e of m.querySelectorAll('.b,.seg button,.tile b')) if (e.scrollWidth > e.clientWidth + 1) bad.push('cut: ' + e.textContent.trim());
  for (const e of m.querySelectorAll('.list')) if (e.scrollHeight > e.clientHeight + 1) bad.push('list overflows by ' + (e.scrollHeight - e.clientHeight));
  return bad; }"""


def main() -> int:
    server = subprocess.Popen([sys.executable, str(Path(__file__).with_name("demo.py")), LANGUAGE, str(PORT)], env={**os.environ, "GRADAL_SYNC_PORT": str(PORT + 100)})
    problems = []
    try:
        for _ in range(120):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=1).close()
                break
            except OSError:
                time.sleep(.25)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge")
            page = browser.new_page(viewport={"width": 460, "height": 640}, device_scale_factor=SCALE, color_scheme=LOOK)
            page.on("pageerror", lambda e: problems.append(f"error: {e}"))
            page.on("console", lambda m: m.type == "error" and problems.append(f"console: {m.text}"))
            page.goto(f"http://127.0.0.1:{PORT}/")
            page.wait_for_selector("nav button")
            step = 0

            def shot(name, wait=None):
                nonlocal step
                if wait:
                    page.wait_for_selector(wait, timeout=15000)
                page.wait_for_function("!document.querySelector('.spin')", timeout=30000)
                page.wait_for_timeout(120)
                step += 1
                page.screenshot(path=str(OUT / f"{step:02}-{name}.png"))
                problems.extend(f"{name}: {x}" for x in page.evaluate(CHECK))

            def click(a, x=None, n=0):
                page.locator(f'[data-a="{a}"]' + (f'[data-x="{x}"]' if x is not None else "")).nth(n).click()

            def back():
                click("back")

            shot("tests")
            graded = page.locator(".row", has=page.locator(".tag")).nth(0)
            graded.click()
            shot("quiz")
            click("go", "print")
            shot("print-graded", ".page img")
            click("set", "sheets")
            shot("print-sheets", ".page img")
            click("set", "paper")
            shot("print-paper", ".page img")
            click("set", "model")
            shot("print-model", ".page img")
            click("set", "key")
            shot("print-key", ".page img")
            back()
            click("go", "results")
            shot("overview", ".bars")
            for tab in ("papers", "questions", "skills", "groups"):
                click("set", tab)
                shot(tab)
            click("group")
            shot("group")
            back()
            click("set", "papers")
            page.evaluate("()=>{const r=Object.values(cache).find(x=>x&&x.papers).papers.find(x=>x.image);A.paper({x:r.id})}")
            shot("paper-image", ".page img")
            click("set", "answers")
            shot("paper-answers")
            back()
            click("handPaper")
            shot("paper-by-hand")
            back()
            back()
            click("go", "reports")
            shot("reports")
            back()
            click("edit")
            shot("edit-details", ".chips")
            click("set", "questions")
            shot("edit-questions")
            back()
            back()
            click("new")
            shot("new")
            click("start", "book")
            shot("from-book")
            back()
            click("new")
            click("start", "bank")
            shot("from-archive")
            back()
            click("new")
            click("start", "key")
            shot("key-details")
            click("set", "key")
            shot("key-grid")
            click("set", "skills")
            click("addRange")
            shot("key-skills")
            page.evaluate("()=>{stack=[{v:'classes'}];draw()}")
            shot("classes")
            click("class")
            shot("class")
            click("page", "priority")
            shot("priority")
            page.evaluate("()=>{stack=[{v:'phone'}];draw()}")
            shot("phone")
            click("showLink")
            shot("phone-link", ".qr svg")
            click("cancelLink")
            page.wait_for_selector('[data-a="showLink"]')
            page.evaluate("()=>{stack=[{v:'settings'}];draw()}")
            shot("settings")
            for name in ("ai", "header", "books", "about"):
                click("page", name)
                shot(name)
                back()
            browser.close()
    finally:
        server.terminate()
    print("\n".join(problems) or "no problems", f"({step} pages)")
    return bool(problems)


if __name__ == "__main__":
    sys.exit(main())
