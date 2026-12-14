"""Cover-letter PDF rendering (reportlab). Arabic text is shaped and laid out right-to-left."""

import logging
import re
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.enums import TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

logger = logging.getLogger(__name__)

FONT_CANDIDATES = {
    "latin": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf"],
    "arabic": [
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ],
}
MONTHS_FR = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]


def _register(kind: str) -> str | None:
    name = f"AJH-{kind}"
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    for path in FONT_CANDIDATES[kind]:
        if Path(path).exists():
            pdfmetrics.registerFont(TTFont(name, path))
            return name
    return None


def _shape_arabic(text: str) -> str:
    import arabic_reshaper
    from bidi.algorithm import get_display

    return get_display(arabic_reshaper.reshape(text))


def _formatted_date(lang: str, city: str) -> str:
    today = date.today()
    if lang == "fr":
        return f"{city + ', le ' if city else 'Le '}{today.day} {MONTHS_FR[today.month - 1]} {today.year}"
    if lang == "ar":
        return today.strftime("%Y/%m/%d")
    return f"{city + ', ' if city else ''}{today.strftime('%B %d, %Y')}"


def render_cover_letter(
    path: Path, lang: str, sender_lines: list[str], recipient_lines: list[str], subject: str, body: str, city: str = ""
) -> Path | None:
    """Render a one-page cover letter. Returns None when no suitable font is available."""
    font = _register("arabic" if lang == "ar" else "latin")
    if font is None and lang == "ar":
        logger.warning("No Arabic-capable font installed; cover letter skipped")
        return None
    font = font or "Helvetica"
    path.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    align = TA_RIGHT if lang == "ar" else TA_JUSTIFY
    base = ParagraphStyle("base", parent=styles["Normal"], fontName=font, fontSize=10.5, leading=15, alignment=align)
    small = ParagraphStyle("small", parent=base, fontSize=9.5, leading=13, alignment=TA_RIGHT if lang == "ar" else 0)
    right = ParagraphStyle("right", parent=small, alignment=TA_RIGHT if lang != "ar" else 0)
    subj = ParagraphStyle("subj", parent=base, fontSize=11, leading=15)

    def para(text: str, style: ParagraphStyle) -> Paragraph:
        if lang == "ar":
            text = _shape_arabic(text)
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    story = [
        para("\n".join(sender_lines), small),
        Spacer(1, 0.4 * cm),
        para("\n".join(recipient_lines), right),
        Spacer(1, 0.3 * cm),
        para(_formatted_date(lang, city), right),
        Spacer(1, 0.6 * cm),
    ]
    label = {"fr": "Objet : ", "en": "Subject: ", "ar": "الموضوع: "}[lang]
    story += [para(label + subject, subj), Spacer(1, 0.5 * cm)]
    for block in re.split(r"\n{2,}", body.strip()):
        story += [para(block.strip(), base), Spacer(1, 0.25 * cm)]
    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=2.2 * cm,
        rightMargin=2.2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm,
        title=subject,
        author=sender_lines[0],
    )
    doc.build(story)
    return path


def letter_body_from_email(email_body: str, lang: str) -> str:
    """Re-use the e-mail paragraphs (minus signature contact lines) as the letter body."""
    paragraphs = re.split(r"\n{2,}", email_body.strip())
    if len(paragraphs) > 2:
        paragraphs = paragraphs[:-1]  # drop the signature block; the header carries contact details
    replacements = {
        "fr": [
            (
                "Vous trouverez ci-joint mon CV, qui détaille mon parcours et mes projets.",
                "Mon CV, joint à cette lettre, détaille mon parcours et mes projets.",
            ),
            ("Mon CV, joint à ce message,", "Mon CV, joint à cette lettre,"),
            (" Ma lettre de motivation est également jointe.", ""),
        ],
        "en": [("My CV is attached;", "My CV is enclosed;"), (" I have also attached a cover letter.", "")],
        "ar": [(" كما أرفقت رسالة تحفيزية.", "")],
    }
    text = "\n\n".join(paragraphs)
    for old, new in replacements.get(lang, []):
        text = text.replace(old, new)
    return text
