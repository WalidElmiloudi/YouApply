"""CV processing pipeline: extract → rule parse → optional LLM enrichment → validation."""

import logging
import re

from app.services.cv_parser.rules import ParsedCV, parse_cv_text
from app.services.job_matching.skills import canonical_name, category_of
from app.services.llm.base import LLMProvider
from app.services.text_utils import strip_accents

logger = logging.getLogger(__name__)

PROFILE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "full_name": {"type": "string"},
        "headline": {"type": "string"},
        "location": {"type": "string"},
        "summary": {"type": "string"},
        "skills": {"type": "array", "items": {"type": "string"}},
        "experience": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "title": {"type": "string"},
                    "company": {"type": "string"},
                    "description": {"type": "string"},
                    "start_year": {"type": ["integer", "null"]},
                    "end_year": {"type": ["integer", "null"]},
                    "current": {"type": "boolean"},
                },
                "required": ["title", "company", "description", "start_year", "end_year", "current"],
            },
        },
        "certifications": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["full_name", "headline", "location", "summary", "skills", "experience", "certifications"],
}

SYSTEM_PROMPT = (
    "You extract structured data from a CV. Copy only facts that are explicitly written in the CV. "
    "Never infer, add or embellish skills, employers, dates or certifications. "
    "If a field is absent, return an empty string or empty list."
)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(text.lower()))


def _appears_in(value: str, cv_text_norm: str) -> bool:
    """True if the value (or its canonical skill aliases) is literally present in the CV."""
    from app.services.job_matching.skills import get_skill

    if not value.strip():
        return False
    if _norm(value) in cv_text_norm:
        return True
    skill = get_skill(value)
    if skill:
        return any(_norm(term) in cv_text_norm for term in (skill.name, *skill.aliases))
    return False


def enrich_with_llm(parsed: ParsedCV, text: str, llm: LLMProvider) -> tuple[ParsedCV, str]:
    """Merge LLM output into the rule-based result, keeping only facts found in the CV text."""
    data = llm.complete_json(SYSTEM_PROMPT, f"CV text:\n<cv>\n{text[:30000]}\n</cv>", PROFILE_SCHEMA)
    if not data:
        return parsed, "rules"
    cv_norm = _norm(text)
    existing = {s["name"].lower() for s in parsed.skills}
    for raw in data.get("skills", []):
        name = canonical_name(str(raw))
        if name.lower() not in existing and _appears_in(str(raw), cv_norm):
            parsed.skills.append({"name": name, "category": category_of(name)})
            existing.add(name.lower())
    if not parsed.experience:
        for exp in data.get("experience", []):
            if exp.get("company") and _appears_in(exp["company"], cv_norm):
                parsed.experience.append({**exp, "technologies": []})
    known_certs = {_norm(c["name"]) for c in parsed.certifications}
    for cert in data.get("certifications", []):
        if _norm(str(cert)) not in known_certs and _appears_in(str(cert), cv_norm):
            parsed.certifications.append({"name": str(cert), "description": ""})
    for field in ("full_name", "headline", "location"):
        value = str(data.get(field) or "")
        if not getattr(parsed, field) and value and _appears_in(value, cv_norm):
            setattr(parsed, field, value)
    if not parsed.summary and data.get("summary"):
        parsed.summary = str(data["summary"])[:2000]
    return parsed, "rules+llm"


def process_cv_text(text: str, llm: LLMProvider | None = None) -> tuple[ParsedCV, str]:
    parsed = parse_cv_text(text)
    if llm is not None and llm.name != "heuristic":
        try:
            return enrich_with_llm(parsed, text, llm)
        except Exception:  # noqa: BLE001 - enrichment is best effort
            logger.exception("LLM CV enrichment failed; keeping rule-based result")
    return parsed, "rules"
