"""One-page CV tailored to a job offer.

Tailoring only *selects and orders* content that is already in the candidate's profile:
relevant skills and projects come first, less relevant projects, certifications and interests are
left out. Nothing is added or reworded, so the tailored CV can never claim more than the profile.
Education, experience and languages are always kept in full.
"""

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, KeepTogether, Paragraph, SimpleDocTemplate, Spacer

from app.models import CandidateProfile, JobOffer
from app.services.email_generator.cover_letter import _register
from app.services.job_matching.analyzer import analyze_rules
from app.services.job_matching.skills import canonical_name, category_of, extract_skills, related_skills
from app.services.text_utils import detect_language, tokenize

logger = logging.getLogger(__name__)

BOLD_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"]
MAX_SKILLS = 18
MAX_PROJECTS = 4
MIN_PROJECTS = 2
MAX_CERTIFICATIONS = 4

HEADINGS = {
    "fr": {
        "profile": "Profil",
        "key_skills": "Compétences clés pour ce poste",
        "other_skills": "Autres compétences",
        "projects": "Projets",
        "experience": "Expérience professionnelle",
        "education": "Formation",
        "certifications": "Certifications",
        "languages": "Langues",
        "present": "aujourd'hui",
        "in_progress": "en cours",
        "tech": "Technologies",
        "colon": " : ",
    },
    "en": {
        "profile": "Profile",
        "key_skills": "Key skills for this role",
        "other_skills": "Other skills",
        "projects": "Projects",
        "experience": "Experience",
        "education": "Education",
        "certifications": "Certifications",
        "languages": "Languages",
        "present": "present",
        "in_progress": "in progress",
        "tech": "Technologies",
        "colon": ": ",
    },
}
LANGUAGE_NAMES = {
    "fr": {"Arabic": "Arabe", "French": "Français", "English": "Anglais", "Spanish": "Espagnol", "German": "Allemand"},
    "en": {},
}
LEVELS = {
    "fr": {"native": "langue maternelle"},
    "en": {"native": "native"},
}


@dataclass
class TailoredCV:
    language: str
    full_name: str
    headline: str
    contacts: list[str]
    summary: str
    key_skills: list[str]
    other_skills: list[str]
    projects: list[dict]
    experience: list[dict]
    education: list[dict]
    certifications: list[dict]
    languages: list[dict]
    omitted: dict[str, int] = field(default_factory=dict)


def _job_terms(job: JobOffer) -> tuple[list[str], set[str]]:
    analysis = job.analysis or analyze_rules(job.title, job.description or "")
    required = [canonical_name(s) for s in analysis.get("required_skills", [])]
    preferred = [canonical_name(s) for s in analysis.get("preferred_skills", [])]
    mentioned = extract_skills(f"{job.title}\n{(job.description or '')[:8000]}", strict=True)
    ordered = list(dict.fromkeys(required + preferred + mentioned))
    return ordered, {s.lower() for s in ordered}


def _relevance(skill: str, terms: set[str]) -> int:
    if skill.lower() in terms:
        return 2
    if {r.lower() for r in related_skills(skill)} & terms:
        return 1
    return 0


def _order_techs(techs: list[str], terms: set[str]) -> list[str]:
    return sorted(techs, key=lambda t: -_relevance(canonical_name(t), terms))


def cv_language(profile: CandidateProfile) -> str:
    """Language of the profile's own text. Headings follow it: content is never machine-translated."""
    sample = " ".join(
        [profile.summary or "", profile.headline or ""]
        + [f"{p.get('subtitle', '')} {p.get('description', '')}" for p in profile.projects or []]
    )
    return "en" if detect_language(sample) == "en" else "fr"


def tailor_cv(profile: CandidateProfile, job: JobOffer, lang: str | None = None) -> TailoredCV:
    lang = lang or cv_language(profile)
    lang = "en" if lang == "en" else "fr"
    ordered_terms, terms = _job_terms(job)
    title_tokens = {t for t in tokenize(f"{job.title} {(job.description or '')[:1500]}") if len(t) > 3}

    # Skills: required/preferred order of the offer first, then related, then the rest.
    owned = [s.name for s in profile.skills]
    rank = {s.lower(): i for i, s in enumerate(ordered_terms)}
    key = sorted([s for s in owned if s.lower() in terms], key=lambda s: rank.get(s.lower(), 999))
    related = [s for s in owned if s not in key and _relevance(s, terms) == 1]
    # Remaining skills: those in the same fields as the offer (AI, data, backend…) before the others.
    job_fields = {category_of(t) for t in ordered_terms} - {"other", "soft", "language", "tool"}
    rest = sorted(
        [s for s in owned if s not in key and s not in related], key=lambda s: category_of(s) not in job_fields
    )
    others = (related + rest)[: max(0, MAX_SKILLS - len(key))]
    omitted = {"skills": len(owned) - len(key) - len(others)}

    # Projects: technology overlap counts double, then wording overlap with the offer.
    def project_score(p: dict) -> float:
        techs = [canonical_name(t) for t in p.get("technologies", [])]
        tech_hits = sum(_relevance(t, terms) for t in techs)
        words = set(tokenize(f"{p.get('name', '')} {p.get('subtitle', '')} {p.get('description', '')}"))
        return 2 * tech_hits + len(words & title_tokens) * 0.5

    scored = sorted(profile.projects or [], key=project_score, reverse=True)
    relevant_projects = [p for p in scored if project_score(p) > 0]
    keep = max(MIN_PROJECTS, min(MAX_PROJECTS, len(relevant_projects)))
    projects = [{**p, "technologies": _order_techs(list(p.get("technologies", [])), terms)} for p in scored[:keep]]
    omitted["projects"] = max(0, len(profile.projects or []) - len(projects))

    certs = list(profile.certifications or [])
    certs.sort(key=lambda c: -sum(_relevance(s, terms) for s in extract_skills(str(c.get("name", "")), strict=False)))
    omitted["certifications"] = max(0, len(certs) - MAX_CERTIFICATIONS)

    experience = [
        {**e, "technologies": _order_techs(list(e.get("technologies") or []), terms)} for e in profile.experience or []
    ]
    contacts = [c for c in (profile.email, profile.phone, profile.location) if c] + list(profile.links or [])[:3]
    return TailoredCV(
        language=lang,
        full_name=profile.full_name or "",
        headline=profile.headline or "",
        contacts=contacts,
        summary=(profile.summary or "").strip(),
        key_skills=key,
        other_skills=others,
        projects=projects,
        experience=experience,
        education=list(profile.education or []),
        certifications=certs[:MAX_CERTIFICATIONS],
        languages=list(profile.languages or []),
        omitted=omitted,
    )


def _years(item: dict, h: dict) -> str:
    start, end = item.get("start_year"), item.get("end_year")
    if item.get("in_progress") or item.get("current"):
        end_txt = h["in_progress"] if "in_progress" in item else h["present"]
        return f"{start} – {end_txt}" if start else end_txt
    if start and end and start != end:
        return f"{start} – {end}"
    return str(end or start or "")


def _register_bold(font: str | None) -> None:
    """Map <b> to a bold face when one is installed (otherwise bold text renders as regular)."""
    if not font or f"{font}-Bold" in pdfmetrics.getRegisteredFontNames():
        return
    for path in BOLD_FONTS:
        if Path(path).exists():
            pdfmetrics.registerFont(TTFont(f"{font}-Bold", path))
            registerFontFamily(font, normal=font, bold=f"{font}-Bold", italic=font, boldItalic=f"{font}-Bold")
            return


def render_cv_pdf(cv: TailoredCV, path: Path) -> Path | None:
    font = _register("latin")
    _register_bold(font)
    if font is None:
        logger.warning("No TTF font found; tailored CV not rendered")
        return None
    h = HEADINGS[cv.language]
    accent = colors.HexColor("#3730a3")
    base = ParagraphStyle("b", fontName=font, fontSize=9.3, leading=12.2, textColor=colors.HexColor("#1e293b"))
    small = ParagraphStyle("s", parent=base, fontSize=8.6, leading=11, textColor=colors.HexColor("#475569"))
    name = ParagraphStyle("n", parent=base, fontSize=18, leading=22, textColor=colors.HexColor("#0f172a"))
    head = ParagraphStyle("h", parent=base, fontSize=10.5, leading=13, textColor=accent, spaceBefore=7, spaceAfter=1)
    item = ParagraphStyle("i", parent=base, spaceBefore=3)

    def p(text: str, style=base) -> Paragraph:
        return Paragraph(text, style)

    def section(title: str) -> list:
        return [
            p(escape(title.upper()), head),
            HRFlowable(width="100%", thickness=0.6, color=accent, spaceBefore=1, spaceAfter=3),
        ]

    story: list = [p(escape(cv.full_name), name)]
    if cv.headline:
        story.append(p(f"<b>{escape(cv.headline)}</b>", base))
    story.append(p(escape("  ·  ".join(cv.contacts)), small))
    if cv.summary:
        story += section(h["profile"]) + [p(escape(cv.summary))]
    if cv.key_skills or cv.other_skills:
        story += section(h["key_skills"] if cv.key_skills else h["other_skills"])
        if cv.key_skills:
            story.append(p("<b>" + escape(", ".join(cv.key_skills)) + "</b>"))
            if cv.other_skills:
                story.append(p(f"{escape(h['other_skills'] + h['colon'])}" + escape(", ".join(cv.other_skills)), small))
        else:
            story.append(p(escape(", ".join(cv.other_skills))))
    if cv.projects:
        story += section(h["projects"])
        for proj in cv.projects:
            title = f"<b>{escape(proj.get('name', ''))}</b>"
            if proj.get("subtitle"):
                title += f" — {escape(proj['subtitle'])}"
            block = [p(title, item)]
            if proj.get("description"):
                block.append(p(escape(proj["description"])))
            meta = []
            if proj.get("technologies"):
                meta.append(f"{h['tech']}{h['colon']}" + ", ".join(proj["technologies"]))
            if proj.get("url"):
                meta.append(re.sub(r"^https?://(www\.)?", "", proj["url"]))
            if meta:
                block.append(p(escape("  ·  ".join(meta)), small))
            story.append(KeepTogether(block))
    if cv.experience:
        story += section(h["experience"])
        for exp in cv.experience:
            line = f"<b>{escape(exp.get('title', ''))}</b>"
            if exp.get("company"):
                line += f" — {escape(exp['company'])}"
            years = _years(exp, h)
            if years:
                line += f"  <font size=8.6 color='#475569'>{escape(years)}</font>"
            block = [p(line, item)]
            if exp.get("description"):
                block.append(p(escape(exp["description"])))
            story.append(KeepTogether(block))
    if cv.education:
        story += section(h["education"])
        for edu in cv.education:
            line = f"<b>{escape(edu.get('degree', ''))}</b>"
            if edu.get("institution"):
                line += f" — {escape(edu['institution'])}"
            years = _years(edu, h)
            if years:
                line += f"  <font size=8.6 color='#475569'>{escape(years)}</font>"
            story.append(p(line, item))
            if edu.get("details"):
                story.append(p(escape(edu["details"]), small))
    if cv.certifications:
        story += section(h["certifications"])
        story.append(p(escape(" · ".join(str(c.get("name", "")) for c in cv.certifications))))
    if cv.languages:
        story += section(h["languages"])
        names = LANGUAGE_NAMES[cv.language]
        parts = []
        for lang in cv.languages:
            level = lang.get("cefr") or lang.get("level") or ""
            level = LEVELS[cv.language].get(level, level)
            label = names.get(lang.get("language", ""), lang.get("language", ""))
            parts.append(f"{label} ({level})" if level else label)
        story.append(p(escape(" · ".join(parts))))

    path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=1.6 * cm,
        rightMargin=1.6 * cm,
        topMargin=1.3 * cm,
        bottomMargin=1.2 * cm,
        title=f"CV — {cv.full_name}",
        author=cv.full_name,
    )
    doc.build(story + [Spacer(1, 1)])
    return path
