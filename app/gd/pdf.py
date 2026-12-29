"""PDF pages with Arabic and English text, drawn the same way on Windows and Mac (fpdf2, HarfBuzz shaping, IBM Plex
Sans Arabic embedded). All measures are millimetres on A4."""
from __future__ import annotations

import base64
import io
import logging
import re

from fpdf import FPDF

from .paths import ASSETS, FONTS, VERSION

ARABIC = re.compile(r"[\u0590-\u08FF\uFB1D-\uFEFC]")
MM_PT = 72 / 25.4
logging.getLogger("fontTools").setLevel(logging.ERROR)


class Page(FPDF):
    def __init__(self, title: str = "", rtl: bool = False, landscape: bool = False):
        super().__init__("L" if landscape else "P", "mm", "A4")
        self.rtl = rtl
        self.set_auto_page_break(False)
        self.set_margins(0, 0, 0)
        self.c_margin = 0
        self.add_font("Plex", "", str(FONTS / "IBMPlexSansArabic-Regular.ttf"))
        self.add_font("Plex", "B", str(FONTS / "IBMPlexSansArabic-Bold.ttf"))
        self.add_font("Math", "", str(FONTS / "NotoSansMath-Regular.ttf"))
        for style, name in (("", "Regular"), ("B", "Bold")):              # charges and small letters neither font above has: NH₄⁺, xⁿ
            self.add_font("Signs", style, str(FONTS / f"Arimo-Signs-{name}.ttf"))
        self.set_fallback_fonts(["Math", "Signs"], exact_match=False)
        self.set_text_shaping(True)
        self.set_title(title)
        self.set_creator(f"Gradal Desktop {VERSION}")

    def font(self, mm: float, bold: bool = False) -> None:
        self.set_font("Plex", "B" if bold else "", mm * MM_PT)

    def ink(self, color: str) -> None:
        self.set_text_color(color)

    def direction(self, text: str, rtl: bool | None = None) -> None:
        self.set_text_shaping(True, direction="rtl" if (ARABIC.search(text) if rtl is None else rtl) else "ltr")

    def width(self, text: str, mm: float, bold: bool = False, rtl: bool | None = None) -> float:
        self.font(mm, bold)
        self.direction(text, rtl)
        return self.get_string_width(text)

    def put(self, x: float, y: float, text, mm: float, anchor: str = "start", bold: bool = False, color: str = "#000000",
            fit: float = 0, rtl: bool | None = None) -> None:
        """One line centred on y; anchor start / middle / end is its left edge / centre / right edge, whatever the script.
        `fit`: the text is made smaller, to 60% at most, and then cut, to stay inside this width."""
        text = str(text)
        if not text:
            return
        w = self.width(text, mm, bold, rtl)
        if fit and w > fit:
            mm = max(mm * 0.6, mm * fit / w * 0.985)
            while len(text) > 1 and self.width(text, mm, bold, rtl) > fit:
                text = text.rstrip("…")[:-1].rstrip() + "…"
            w = self.width(text, mm, bold, rtl)
        self.ink(color)
        self.set_xy(x - (w / 2 if anchor == "middle" else w if anchor == "end" else 0), y - mm / 2)
        self.cell(w + 0.01, mm, text)

    def lines(self, text: str, w: float, mm: float, bold: bool = False, rtl: bool | None = None) -> list[str]:
        self.font(mm, bold)
        self.direction(text, rtl)
        return self.multi_cell(w, mm, text, dry_run=True, output="LINES", align="L") or [""]

    def picture(self, data: bytes, x: float, y: float, w: float, h: float) -> None:
        """Fitted and centred in the box."""
        try:
            self.image(io.BytesIO(data), x, y, w, h, keep_aspect_ratio=True)
        except Exception:  # noqa: BLE001 - a broken logo never stops a print
            logging.getLogger("gd.pdf").warning("the logo could not be drawn")

    def data(self) -> bytes:
        return bytes(self.output())


def logo_bytes(settings: dict) -> bytes | None:
    logo = settings.get("logo") or ""
    if logo.startswith("data:image/"):
        try:
            return base64.b64decode(logo.split(",", 1)[1])
        except (ValueError, IndexError):
            return None
    return (ASSETS / "moe-logo.png").read_bytes() if settings.get("ministryLogo") else None


def school_header(p: Page, box, settings: dict, quiz: dict) -> None:
    """The strip on top of every sheet and paper. Arabic: the ministry lines on the right, the logo in the middle, the
    school, subject, grade and teacher on the left. English: the test's lines on the left, the school's on the right."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    p.set_draw_color("#000000")
    p.set_line_width(0.35)
    p.rect(x0, y0, w, h)
    school = [str(t).strip() for t in settings.get("schoolLines") or []][:4]
    head, logo = quiz.get("header") or {}, logo_bytes(settings)
    if quiz.get("language") == "ar":
        total = 1971 + 990 + 5070 + 2415
        val, lab, mid = x0 + w * 1971 / total, x0 + w * 2961 / total, x0 + w * 8031 / total
        pitch = (h - 2) / 4
        values = (settings.get("schoolName"), head.get("subject"), head.get("grade"), settings.get("teacher"))
        for i, label in enumerate(("المدرسة:", "المادة:", "الصف:", "المعلم:")):
            y = y0 + 1 + pitch * (i + 0.5)
            p.put((x0 + val) / 2, y, str(values[i] or "").strip(), 2.7, "middle", True, fit=val - x0 - 2)
            p.put(lab - 1.2, y, label, 2.7, "end", True)
            if i < len(school):
                p.put((mid + x1) / 2, y, school[i], 2.7, "middle", True, fit=x1 - mid - 2)
        if logo:
            p.picture(logo, (lab + mid) / 2 - 17, y0 + 1, 34, h - 2)
        return
    right = [t for t in (settings.get("schoolName"), *school) if t and str(t).strip()][:4]
    left = [t for t in (head.get("subject"), quiz.get("name"), head.get("grade"), settings.get("teacher")) if t and str(t).strip()][:4]
    for lines, x, anchor in ((right, x1 - 3, "end"), (left, x0 + 3, "start")):
        top = y0 + h / 2 - 3.9 * (len(lines) - 1) / 2
        for i, line in enumerate(lines):
            p.put(x, top + i * 3.9, str(line).strip(), 2.9, anchor, i == 0, fit=w / 2 - 22)
    if logo:
        p.picture(logo, (x0 + x1) / 2 - 15, y0 + 1.5, 30, h - 3)
