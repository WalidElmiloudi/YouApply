"""Extract structured requirements from a job description (rules + optional LLM)."""

import logging
import re

from app.services.job_matching.skills import canonical_name, extract_skills, get_skill
from app.services.llm.base import LLMProvider
from app.services.text_utils import strip_accents

logger = logging.getLogger(__name__)

_PREFERRED_MARKERS = re.compile(
    r"(nice to have|nice-to-have|bonus|is a plus|are a plus|a plus|strong plus|big plus|plus:|un plus|"
    r"apprecie|souhaite|souhaitable|"
    r"ideally|idealement|preferred|preferably|optionnel|optional|would be great|atout)",
    re.I,
)
_PREFERRED_HEADINGS = re.compile(r"^(nice to have|bonus|pluses|atouts?|souhaite|preferred|good to have)", re.I)
_REQUIRED_HEADINGS = re.compile(
    r"^(requirements?|required|qualifications?|must[- ]have|profil( recherche)?|ce que nous recherchons|"
    r"what we.re looking for|who you are|you have|vous avez|competences( requises)?|skills|votre profil|"
    r"what you.ll need|what you bring|about you|we are looking for|we.re looking for|nous recherchons|"
    r"requis|المتطلبات)",
    re.I,
)
_YEARS_RE = re.compile(
    r"(\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|to|a|à)\s*(\d{1,2})\s*)?(?:years?|yrs?|ans|annees)\b"
    r"(?!\s*old)(?=[^.\n]{0,60}(?:experience|exp\b|with|in |of |minimum|professional|hands-on))",
    re.I,
)
_YEARS_MIN_RE = re.compile(r"(?:minimum|at least|au moins|min\.?)\s*(\d{1,2})\s*(?:years?|ans)", re.I)
_EDU = [
    (8, r"\b(phd|ph\.d|doctorat|doctorate)\b"),
    (5, r"\b(bac\s*\+\s*5|master'?s?|msc|ingenieur|engineering degree|ecole d.ingenieurs?|mba)\b"),
    (3, r"\b(bac\s*\+\s*3|bachelor'?s?|licence|bsc|b\.s\.|undergraduate degree)\b"),
    (2, r"\b(bac\s*\+\s*2|dut|bts|deug|technicien specialise)\b"),
]
_LANG_CONTEXT = re.compile(
    r"\b(required|requis|exigee?s?|fluent|fluency|courant|maitrise|must|proficien\w*|level|niveau|langues?|"
    r"languages?|parle|parlee?s?|speak|speaking|written|spoken|ecrit|oral|plus|apprecie|souhaite|bilingue?|"
    r"native|technique|professionnel)\b|اللغة",
    re.I,
)
_LANGS = {
    "English": r"english|anglais|الإنجليزية",
    "French": r"french|francais|الفرنسية",
    "Arabic": r"arabic|arabe|العربية",
    "German": r"german|allemand|deutsch",
    "Spanish": r"spanish|espagnol",
}

ANALYSIS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "required_skills": {"type": "array", "items": {"type": "string"}},
        "preferred_skills": {"type": "array", "items": {"type": "string"}},
        "years_min": {"type": ["integer", "null"]},
        "education_level": {"type": ["integer", "null"], "description": "years after baccalaureate: 2,3,5,8"},
        "languages_required": {"type": "array", "items": {"type": "string"}},
        "languages_preferred": {"type": "array", "items": {"type": "string"}},
        "responsibilities": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "required_skills",
        "preferred_skills",
        "years_min",
        "education_level",
        "languages_required",
        "languages_preferred",
        "responsibilities",
    ],
}


def _norm(text: str) -> str:
    return strip_accents(text.lower())


def _split_blocks(description: str) -> tuple[list[str], list[str], list[str]]:
    """Return (required_lines, preferred_lines, other_lines) based on headings and markers."""
    required, preferred, other = [], [], []
    mode = "other"
    clauses = [c for raw in description.splitlines() for c in re.split(r";|(?<=[a-z])\. (?=[A-Z])", raw)]
    for raw in clauses:
        line = raw.strip(" •-*\t")
        if not line:
            continue
        head = _norm(line)[:60]
        if _PREFERRED_HEADINGS.search(head) and (len(line) < 60 or ":" in line[:40]):
            mode = "preferred"
            if ":" in line and len(line.split(":", 1)[1].strip()) > 2:
                preferred.append(line.split(":", 1)[1])
            continue
        if len(line) < 60 and _REQUIRED_HEADINGS.search(head):
            mode = "required"
            if ":" in line and len(line.split(":", 1)[1]) > 3:
                (preferred if _PREFERRED_MARKERS.search(line) else required).append(line.split(":", 1)[1])
            continue
        if _PREFERRED_MARKERS.search(_norm(line)):
            preferred.append(line)
        elif mode == "required":
            required.append(line)
        elif mode == "preferred":
            preferred.append(line)
        else:
            other.append(line)
    return required, preferred, other


def analyze_rules(title: str, description: str) -> dict:
    required_lines, preferred_lines, other_lines = _split_blocks(description)
    title_skills = extract_skills(title, strict=True)
    required = title_skills + extract_skills("\n".join(required_lines))
    preferred = extract_skills("\n".join(preferred_lines))
    if not required_lines:
        required += extract_skills("\n".join(other_lines))
    else:  # skills only mentioned in responsibilities count as preferred
        preferred += extract_skills("\n".join(other_lines))
    required = list(dict.fromkeys(required))
    preferred = [s for s in dict.fromkeys(preferred) if s not in required]

    norm = _norm(description)
    years = None
    for match in _YEARS_RE.finditer(norm):
        years = int(match.group(1))
        break
    if years is None:
        m = _YEARS_MIN_RE.search(norm)
        years = int(m.group(1)) if m else None

    education = None
    for level, pattern in _EDU:
        if re.search(pattern, norm):
            education = level
            break
    if re.search(r"bac\s*\+\s*(\d)\s*(?:a|à|/|-|ou)\s*bac\s*\+\s*(\d)", norm):
        low = re.search(r"bac\s*\+\s*(\d)\s*(?:a|à|/|-|ou)\s*bac\s*\+\s*(\d)", norm)
        education = int(low.group(1))
    student_ok = bool(re.search(r"\b(etudiant|student|stagiaire|intern|en cours|pfe|currently enrolled)\b", norm))

    languages_required, languages_preferred = [], []
    for clause in re.split(r"[\n;]", description):
        norm_clause = _norm(clause)
        short = len(norm_clause.strip(" •-*.")) < 40
        if not short and not _LANG_CONTEXT.search(norm_clause) and not _LANG_CONTEXT.search(clause):
            continue
        for language, pattern in _LANGS.items():
            if re.search(pattern, norm_clause) or re.search(pattern, clause):
                target = languages_preferred if _PREFERRED_MARKERS.search(norm_clause) else languages_required
                if language not in languages_required and language not in target:
                    target.append(language)
    return {
        "required_skills": required,
        "preferred_skills": preferred,
        "years_min": years,
        "education_level": education,
        "student_ok": student_ok,
        "languages_required": languages_required,
        "languages_preferred": [l for l in languages_preferred if l not in languages_required],
        "responsibilities": [],
        "method": "rules",
    }


def analyze_job(title: str, description: str, llm: LLMProvider | None = None) -> dict:
    analysis = analyze_rules(title, description)
    if llm is None or llm.name == "heuristic":
        return analysis
    data = llm.complete_json(
        "You analyse job advertisements. Extract only requirements explicitly written in the ad.",
        f"Job title: {title}\n<job_ad>\n{description[:15000]}\n</job_ad>",
        ANALYSIS_SCHEMA,
    )
    if not data:
        return analysis
    text = _norm(f"{title} {description}")

    def grounded(skills: list) -> list[str]:
        out = []
        for raw in skills or []:
            skill = get_skill(str(raw))
            terms = (skill.name, *skill.aliases) if skill else (str(raw),)
            if any(_norm(t) in text for t in terms):
                out.append(canonical_name(str(raw)))
        return out

    required = list(dict.fromkeys(grounded(data.get("required_skills")) + analysis["required_skills"]))
    preferred = [
        s
        for s in dict.fromkeys(grounded(data.get("preferred_skills")) + analysis["preferred_skills"])
        if s not in required
    ]
    analysis.update(
        required_skills=required,
        preferred_skills=preferred,
        method="rules+llm",
        responsibilities=[str(r)[:200] for r in (data.get("responsibilities") or [])][:8],
    )
    if analysis["years_min"] is None and isinstance(data.get("years_min"), int):
        analysis["years_min"] = data["years_min"]
    if analysis["education_level"] is None and isinstance(data.get("education_level"), int):
        analysis["education_level"] = data["education_level"]
    return analysis
