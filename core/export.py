"""Transcript -> nicely formatted PDF (A4, serif body, page X of Y footer)."""

import io
import os
import re
from datetime import datetime
from functools import lru_cache
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

INK = colors.HexColor("#111827")
MUTED = colors.HexColor("#6B7280")
BRASS = colors.HexColor("#9A7A2E")
RULE = colors.HexColor("#D9DCE3")

MARGIN_X = 22 * mm
PAGE_W, _ = A4


# ------------------------------------------------------------
# Fonts: use DejaVu (full Unicode) when available, else built-ins
# ------------------------------------------------------------

def _font_dirs():
    dirs = [
        "/usr/share/fonts/truetype/dejavu",
        "/usr/share/fonts/dejavu",
        "/usr/share/fonts/TTF",
        "/Library/Fonts",
        "/System/Library/Fonts/Supplemental",
        os.path.expanduser("~/Library/Fonts"),
        os.path.expanduser("~/.fonts"),
    ]
    try:
        import matplotlib

        dirs.append(os.path.join(matplotlib.get_data_path(), "fonts", "ttf"))
    except Exception:
        pass
    return dirs


def _find_font(filename):
    for directory in _font_dirs():
        path = os.path.join(directory, filename)
        if os.path.exists(path):
            return path
    return None


@lru_cache(maxsize=1)
def _fonts():
    files = {
        "AuraSerif": "DejaVuSerif.ttf",
        "AuraSerif-Bold": "DejaVuSerif-Bold.ttf",
        "AuraSans": "DejaVuSans.ttf",
        "AuraSans-Bold": "DejaVuSans-Bold.ttf",
    }
    paths = {name: _find_font(f) for name, f in files.items()}

    if all(paths.values()):
        try:
            for name, path in paths.items():
                pdfmetrics.registerFont(TTFont(name, path))
            return {
                "serif": "AuraSerif",
                "serif_bold": "AuraSerif-Bold",
                "sans": "AuraSans",
                "sans_bold": "AuraSans-Bold",
                "unicode": True,
            }
        except Exception:
            pass

    return {
        "serif": "Times-Roman",
        "serif_bold": "Times-Bold",
        "sans": "Helvetica",
        "sans_bold": "Helvetica-Bold",
        "unicode": False,
    }


# ------------------------------------------------------------
# Text helpers
# ------------------------------------------------------------

def _clean(text: str, unicode_ok: bool) -> str:
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text.replace("\r", ""))
    if not unicode_ok:
        # Built-in PDF fonts only cover cp1252; avoid black boxes.
        text = text.encode("cp1252", "replace").decode("cp1252")
    return text


def _paragraphs(text: str, sentences_per_paragraph: int = 5):
    """Keep existing line breaks; otherwise group sentences into readable paragraphs."""
    blocks = [b.strip() for b in re.split(r"\n+", text) if b.strip()]
    if len(blocks) > 3:
        return blocks

    paragraphs = []
    for block in blocks:
        sentences = re.split(r"(?<=[.!?])\s+", block)
        for i in range(0, len(sentences), sentences_per_paragraph):
            paragraphs.append(" ".join(sentences[i : i + sentences_per_paragraph]))
    return paragraphs


def _canvas_factory(footer_left: str, fonts: dict):
    """Canvas that can print 'Page X of Y' (needs the total page count)."""

    class NumberedCanvas(canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_pages = []

        def showPage(self):
            self._saved_pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved_pages)
            for state in self._saved_pages:
                self.__dict__.update(state)
                self._draw_footer(total)
                super().showPage()
            super().save()

        def _draw_footer(self, total):
            self.saveState()
            self.setStrokeColor(RULE)
            self.setLineWidth(0.5)
            self.line(MARGIN_X, 17 * mm, PAGE_W - MARGIN_X, 17 * mm)
            self.setFont(fonts["sans"], 8)
            self.setFillColor(MUTED)
            self.drawString(MARGIN_X, 12.5 * mm, footer_left)
            self.drawRightString(
                PAGE_W - MARGIN_X, 12.5 * mm, f"Page {self._pageNumber} of {total}"
            )
            self.restoreState()

    return NumberedCanvas


# ------------------------------------------------------------
# Public API
# ------------------------------------------------------------

def build_transcript_pdf(title: str, transcript: str, language: str = "English") -> bytes:
    fonts = _fonts()
    uni = fonts["unicode"]

    def txt(value: str) -> str:
        return escape(_clean(value, uni))

    kicker = ParagraphStyle(
        "kicker", fontName=fonts["sans_bold"], fontSize=9, leading=12,
        textColor=BRASS, spaceAfter=6,
    )
    title_style = ParagraphStyle(
        "title", fontName=fonts["serif_bold"], fontSize=22, leading=28,
        textColor=INK, alignment=TA_LEFT, spaceAfter=4,
    )
    label = ParagraphStyle(
        "label", fontName=fonts["sans"], fontSize=8, leading=11, textColor=MUTED,
    )
    value = ParagraphStyle(
        "value", fontName=fonts["sans_bold"], fontSize=10, leading=14, textColor=INK,
    )
    body = ParagraphStyle(
        "body", fontName=fonts["serif"], fontSize=10.5, leading=17,
        textColor=INK, alignment=TA_LEFT, spaceAfter=9,
    )

    words = len(transcript.split())
    generated = datetime.now().strftime("%d %B %Y")

    meta = Table(
        [
            [Paragraph("Language", label), Paragraph("Words", label),
             Paragraph("Characters", label), Paragraph("Generated", label)],
            [Paragraph(txt(language), value), Paragraph(f"{words:,}", value),
             Paragraph(f"{len(transcript):,}", value), Paragraph(generated, value)],
        ],
        # SimpleDocTemplate frames have 6pt padding on each side
        colWidths=[(PAGE_W - 2 * MARGIN_X - 12) / 4] * 4,
    )
    meta.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LINEABOVE", (0, 0), (-1, 0), 0.5, RULE),
                ("LINEBELOW", (0, -1), (-1, -1), 0.5, RULE),
                ("TOPPADDING", (0, 0), (-1, 0), 8),
                ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
            ]
        )
    )

    story = [
        Paragraph("AURA  |  FULL TRANSCRIPT", kicker),
        Paragraph(txt(title), title_style),
        Spacer(1, 12),
        meta,
        Spacer(1, 22),
    ]
    for paragraph in _paragraphs(transcript):
        story.append(Paragraph(txt(paragraph), body))

    footer_left = _clean(title, uni)
    footer_left = footer_left if len(footer_left) <= 70 else footer_left[:67] + "..."

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=22 * mm,
        bottomMargin=24 * mm,
        title=_clean(title, uni),
        author="Aura",
    )
    doc.build(story, canvasmaker=_canvas_factory(footer_left, fonts))
    return buffer.getvalue()


def build_analysis_report_pdf(title: str, result: dict, language: str = "English") -> bytes:
    """Create a structured, readable PDF containing every generated analysis section."""
    fonts = _fonts()
    unicode_ok = fonts["unicode"]

    def safe(value):
        return escape(_clean(str(value or ""), unicode_ok)).replace("\n", "<br/>")

    styles = {
        "kicker": ParagraphStyle("report-kicker", fontName=fonts["sans_bold"], fontSize=8, leading=11, textColor=BRASS, spaceAfter=8),
        "title": ParagraphStyle("report-title", fontName=fonts["serif_bold"], fontSize=25, leading=31, textColor=INK, spaceAfter=7),
        "sub": ParagraphStyle("report-sub", fontName=fonts["sans"], fontSize=8, leading=12, textColor=MUTED, spaceAfter=18),
        "h2": ParagraphStyle("report-h2", fontName=fonts["sans_bold"], fontSize=13, leading=17, textColor=INK, spaceBefore=15, spaceAfter=8, keepWithNext=True),
        "body": ParagraphStyle("report-body", fontName=fonts["sans"], fontSize=9, leading=15, textColor=INK, spaceAfter=7),
        "bullet": ParagraphStyle("report-bullet", fontName=fonts["sans"], fontSize=9, leading=14, textColor=INK, leftIndent=13, firstLineIndent=-9, spaceAfter=6),
        "muted": ParagraphStyle("report-muted", fontName=fonts["sans"], fontSize=8, leading=12, textColor=MUTED),
    }

    def section_text(value):
        raw = str(value or "").replace("\r", "").strip()
        if not raw:
            return [Paragraph("No content was generated for this section.", styles["muted"])]

        # Split common one-line LLM output into readable labelled sections.
        raw = re.sub(r"\s+(?=\*\*[^*]+\*\*\s*(?:[:—–-]))", "\n", raw)
        raw = re.sub(r"\s+(?=(?:[-•]|\d+[.)])\s+)", "\n", raw)
        output = []
        for line in [part.strip() for part in raw.splitlines() if part.strip()]:
            heading = re.match(r"^#{1,3}\s+(.+)$", line)
            bullet = re.match(r"^(?:[-*•]|\d+[.)])\s+(.+)$", line)
            label = re.match(r"^\*\*([^*]+)\*\*\s*[:—–-]\s*(.*)$", line)
            content = heading.group(1) if heading else bullet.group(1) if bullet else line
            if label:
                output.append(Paragraph(safe(label.group(1)), styles["h2"]))
                if label.group(2):
                    formatted = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", safe(label.group(2)))
                    output.append(Paragraph(formatted, styles["body"]))
            else:
                content = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", safe(content))
                if heading:
                    output.append(Paragraph(content, styles["h2"]))
                elif bullet:
                    output.append(Paragraph("• " + content, styles["bullet"]))
                else:
                    output.append(Paragraph(content, styles["body"]))
        return output
    generated = datetime.now().strftime("%d %B %Y · %H:%M")
    transcript = str(result.get("transcript", "") or "")
    summary = str(result.get("summary", "") or "")
    sections = [
        ("Executive summary", summary),
        ("Action items", result.get("action_items", "")),
        ("Key decisions", result.get("key_decisions", "")),
        ("Open questions", result.get("open_questions", "")),
        ("Full transcript", transcript),
    ]

    meta = Table(
        [
            [Paragraph("LANGUAGE", styles["muted"]), Paragraph("WORDS", styles["muted"]), Paragraph("GENERATED", styles["muted"])],
            [Paragraph(safe(language.upper()), styles["body"]), Paragraph(f"{len(transcript.split()):,}", styles["body"]), Paragraph(safe(generated), styles["body"])],
        ],
        colWidths=[55*mm, 45*mm, 55*mm],
    )
    meta.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,-1), colors.HexColor("#F6F5FB")),
        ("BOX", (0,0), (-1,-1), 0.6, RULE),
        ("INNERGRID", (0,0), (-1,-1), 0.4, RULE),
        ("LEFTPADDING", (0,0), (-1,-1), 9),
        ("RIGHTPADDING", (0,0), (-1,-1), 7),
        ("TOPPADDING", (0,0), (-1,-1), 7),
        ("BOTTOMPADDING", (0,0), (-1,-1), 7),
        ("VALIGN", (0,0), (-1,-1), "TOP"),
    ]))

    story = [
        Paragraph("AURA  /  RECORDING INTELLIGENCE", styles["kicker"]),
        Paragraph(safe(title or "Untitled recording"), styles["title"]),
        Paragraph("A structured report of the insights generated from your recording.", styles["sub"]),
        meta,
        Spacer(1, 12),
    ]
    for heading, value in sections:
        story.append(Paragraph(heading, styles["h2"]))
        story.extend(section_text(value))
        story.append(Spacer(1, 4))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=MARGIN_X, rightMargin=MARGIN_X,
        topMargin=19*mm, bottomMargin=24*mm,
        title=_clean(title or "Aura analysis report", unicode_ok), author="Aura",
    )
    footer = _clean(title or "Aura analysis report", unicode_ok)
    footer = footer if len(footer) <= 70 else footer[:67] + "..."
    doc.build(story, canvasmaker=_canvas_factory(footer, fonts))
    return buffer.getvalue()
