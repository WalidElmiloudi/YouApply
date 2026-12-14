"""Personalised application e-mail generation (LLM when configured, templates otherwise).

Hard rule: content must be grounded in the candidate's profile. Every technical skill the
e-mail mentions must exist in the profile; LLM output that violates this is rejected and the
template engine is used instead.
"""

import hashlib
import logging
import random
import re
from dataclasses import dataclass

from app.models import CandidateProfile, Company, HRContact, JobMatch, JobOffer
from app.services.email_generator.templates import CONNECTORS, PHRASES
from app.services.job_matching.skills import extract_skills
from app.services.llm.base import LLMProvider

logger = logging.getLogger(__name__)


@dataclass
class GeneratedEmail:
    subject: str
    body: str
    language: str
    generator: str


def _join(items: list[str], lang: str) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    sep = "، " if lang == "ar" else ", "
    return sep.join(items[:-1]) + CONNECTORS[lang] + items[-1]


def _first_sentence(text: str, max_len: int = 220) -> str:
    sentence = re.split(r"(?<=[.!?])\s+", (text or "").strip())[0]
    return sentence if len(sentence) <= max_len else sentence[:max_len].rsplit(" ", 1)[0] + "…"


_FR_CHARS = re.compile(r"[éèêàâçôûùîïœ]", re.I)
_LOCATION_HINT = re.compile(
    r"(remote|télétravail|worldwide|anywhere|only|maroc|morocco|europe|emea|\bus\b|\beu\b|"
    r"timezone|time zone|utc|gmt|hybrid|hybride|on-?site|sur site|junior|senior|f/h|h/f|m/f|w/m)",
    re.I,
)


def _same_language(text: str, lang: str) -> bool:
    from app.services.text_utils import detect_language

    if lang == "ar":
        return detect_language(text) == "ar"
    if detect_language(text) == "ar":
        return False
    if lang == "en" and _FR_CHARS.search(text):
        return False
    if len(text.split()) <= 3:
        return True
    return detect_language(text) == lang


def clean_title(title: str) -> str:
    """Drop location / remote annotations from a job title, keep the actual role."""
    title = re.sub(r"\s*\(([^)]*)\)", lambda m: "" if _LOCATION_HINT.search(m.group(1)) else m.group(0), title)
    parts = re.split(r"\s+[—–|]\s+|\s+-\s+", title)
    kept = [parts[0]] + [p for p in parts[1:] if not _LOCATION_HINT.search(p)]
    return " — ".join(p.strip() for p in kept if p.strip()) or title.strip()


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:] if text else text


def _clean_skill_names(match: JobMatch | None, profile: CandidateProfile) -> list[str]:
    owned = {s.name.lower(): s.name for s in profile.skills}
    picked: list[str] = []
    for raw in match.matching_skills if match else []:
        name = raw.split(" (related")[0]
        related = re.search(r"related: (.+)\)", raw)
        candidate_name = related.group(1) if related else name
        if candidate_name.lower() in owned and owned[candidate_name.lower()] not in picked:
            picked.append(owned[candidate_name.lower()])
    return picked


def _best_project(profile: CandidateProfile, job_skills: set[str]) -> dict | None:
    best, best_score = None, 0
    for project in profile.projects or []:
        techs = " ".join(project.get("technologies", [])).lower()
        score = sum(1 for s in job_skills if s in techs)
        if score > best_score:
            best, best_score = project, score
    return best


def _signature(profile: CandidateProfile) -> str:
    lines = [profile.full_name]
    if profile.phone:
        lines.append(profile.phone)
    if profile.email:
        lines.append(profile.email)
    lines += [link for link in (profile.links or [])[:2]]
    return "\n".join(l for l in lines if l)


def build_template_email(
    profile: CandidateProfile,
    job: JobOffer,
    company: Company | None,
    match: JobMatch | None,
    contact: HRContact | None,
    lang: str,
    with_cover_letter: bool,
    seed: int,
) -> GeneratedEmail:
    rng = random.Random(seed)
    P = PHRASES[lang]

    def pick(slot: str) -> str:
        return rng.choice(P[slot])

    skills = _clean_skill_names(match, profile)[:4]
    if not skills:
        job_skills_all = set(extract_skills(f"{job.title}\n{job.description}"))
        skills = [s.name for s in profile.skills if s.name in job_skills_all][:4]
    job_skill_set = {
        s.lower()
        for s in (job.analysis or {}).get("required_skills", []) + (job.analysis or {}).get("preferred_skills", [])
    } | {s.lower() for s in skills}
    company_name = company.name if company else job.company_name
    company_name = re.sub(r"\s*\((démo|demo)\)$", "", company_name)
    etype = (
        pick("etype_internship")
        if job.employment_type == "internship"
        and "stage" not in job.title.lower()
        and "intern" not in job.title.lower()
        else ""
    )
    title = clean_title(job.title)
    if lang == "fr" and re.match(r"(?i)stage\b", title):
        poste = "le " + _lower_first(title)
    elif lang == "fr":
        poste = f"le poste de {title}{etype}"
    else:
        poste = title
    de_company = f"d'{company_name}" if re.match(r"(?i)[aeiouyhéèêàâîô]", company_name) else f"de {company_name}"
    ctx = {
        "title": title,
        "name": profile.full_name,
        "company": company_name,
        "etype": etype,
        "poste": poste,
        "de_company": de_company,
        "contact": contact.name if contact and contact.name else "",
    }

    subject = pick("subject").format(**ctx)
    greeting = (pick("greeting_named") if ctx["contact"] else pick("greeting")).format(**ctx)

    studying = next((e for e in profile.education or [] if e.get("in_progress")), None)
    if studying and studying.get("institution"):
        degree = (studying.get("degree") or "").split(" — ")[0]
        institution = studying["institution"].split(" — ")[0].split(",")[0]
        if degree and _same_language(degree, lang):
            if lang == "fr":
                degree = _lower_first(degree)
            intro = pick("intro_student").format(degree=degree, institution=institution, **ctx)
        else:  # never mix CV text written in another language into the e-mail
            intro = pick("intro_student_short").format(institution=institution, **ctx)
    else:
        headline_sentence = f"{profile.headline}. " if profile.headline and lang != "ar" else ""
        intro = pick("intro").format(headline_sentence=headline_sentence, **ctx)

    paragraphs = [intro]
    if skills:
        paragraphs.append(pick("skills").format(skills=_join(skills, lang)))
    project = _best_project(profile, job_skill_set)
    if project:
        techs = [t for t in project.get("technologies", [])][:5]
        description = _first_sentence(project.get("description", "")).rstrip(".")
        subtitle = project.get("subtitle") or ""
        subtitle = f" ({subtitle})" if subtitle and _same_language(subtitle, lang) else ""
        if description and _same_language(description, lang):
            if lang != "ar":
                description = _lower_first(description)
            paragraphs.append(
                pick("project").format(
                    project=project.get("name", ""), subtitle=subtitle, description=description, tech=_join(techs, lang)
                )
            )
        else:
            paragraphs.append(
                pick("project_short").format(
                    project=project.get("name", ""), subtitle=subtitle, tech=_join(techs, lang)
                )
            )
    exp = next((e for e in profile.experience or [] if e.get("title") and e.get("company")), None)
    if exp:
        paragraphs.append(pick("experience").format(role=exp["title"], org=exp["company"]))
    if company and company.summary and lang != "ar":
        summary = _first_sentence(company.summary)
        paragraphs.append(
            pick("company_known").format(
                company_summary_sentence=summary, company_summary_lower=_lower_first(summary), **ctx
            )
        )
    else:
        paragraphs.append(pick("company_unknown").format(focus=_join(skills[:2], lang) or title, **ctx))
    attachment = pick("cv") + (" " + pick("cover") if with_cover_letter else "")
    paragraphs.append(attachment)
    paragraphs.append(pick("closing"))
    body = f"{greeting}\n\n" + "\n\n".join(paragraphs) + f"\n\n{_signature(profile)}"
    return GeneratedEmail(subject=subject, body=body, language=lang, generator="template")


EMAIL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"subject": {"type": "string"}, "body": {"type": "string"}},
    "required": ["subject", "body"],
}
_LANG_FULL = {"fr": "French", "en": "English", "ar": "Arabic"}


def validate_grounding(text: str, profile: CandidateProfile, job: JobOffer) -> list[str]:
    """Return skills mentioned in text that the candidate does not have (and that are not
    simply quoted from the job title)."""
    cv_text = " ".join(
        [profile.summary or "", profile.headline or ""]
        + [
            f"{p.get('name', '')} {p.get('subtitle', '')} {p.get('description', '')} "
            f"{' '.join(p.get('technologies', []))}"
            for p in profile.projects or []
        ]
        + [f"{e.get('title', '')} {e.get('description', '')}" for e in profile.experience or []]
        + [str(c.get("name", "")) for c in profile.certifications or []]
    )
    owned = {s.name.lower() for s in profile.skills} | {s.lower() for s in extract_skills(cv_text)}
    title_skills = {s.lower() for s in extract_skills(job.title)}
    return [s for s in extract_skills(text) if s.lower() not in owned and s.lower() not in title_skills]


def build_llm_email(
    llm: LLMProvider,
    profile: CandidateProfile,
    job: JobOffer,
    company: Company | None,
    match: JobMatch | None,
    contact: HRContact | None,
    lang: str,
    with_cover_letter: bool,
) -> GeneratedEmail | None:
    facts = {
        "candidate": {
            "name": profile.full_name,
            "headline": profile.headline,
            "summary": profile.summary,
            "skills": [s.name for s in profile.skills],
            "education": profile.education,
            "experience": profile.experience,
            "projects": profile.projects,
            "certifications": profile.certifications,
            "languages": profile.languages,
            "contact": {"email": profile.email, "phone": profile.phone, "links": profile.links},
        },
        "job": {
            "title": job.title,
            "company": job.company_name,
            "location": job.location_raw,
            "employment_type": job.employment_type,
            "description": job.description[:6000],
        },
        "company": {"summary": company.summary if company else None},
        "match": {
            "matching_skills": match.matching_skills if match else [],
            "relevant_experience": match.relevant_experience if match else [],
        },
        "recipient_name": contact.name if contact else None,
    }
    import json

    system = (
        f"You write concise, professional job application e-mails in {_LANG_FULL[lang]}. "
        "Use ONLY facts present in the candidate data: never invent skills, experience, employers, dates, "
        "certifications, availability or company facts. Do not claim professional experience the candidate does not "
        "list. Personalise the e-mail to this company and role, mention the relevant project(s), say the CV is attached"
        + (" together with a cover letter" if with_cover_letter else "")
        + ", end with a polite closing and the candidate's signature (name, phone, e-mail). "
        "150-230 words. No placeholders."
    )
    data = llm.complete_json(
        system, f"<data>\n{json.dumps(facts, ensure_ascii=False, default=str)}\n</data>", EMAIL_SCHEMA, max_tokens=3000
    )
    if not data or not data.get("subject") or not data.get("body"):
        return None
    if "[" in data["body"] and "]" in data["body"]:
        return None  # placeholder left behind
    unsupported = validate_grounding(data["body"], profile, job)
    if unsupported:
        logger.info("LLM e-mail rejected: unsupported skills %s", unsupported)
        return None
    return GeneratedEmail(subject=data["subject"][:300], body=data["body"].strip(), language=lang, generator="llm")


def generate_email(
    profile: CandidateProfile,
    job: JobOffer,
    company: Company | None,
    match: JobMatch | None,
    contact: HRContact | None,
    lang: str,
    with_cover_letter: bool,
    llm: LLMProvider | None,
    variant: int = 0,
) -> GeneratedEmail:
    if llm is not None and llm.name != "heuristic":
        try:
            generated = build_llm_email(llm, profile, job, company, match, contact, lang, with_cover_letter)
            if generated:
                return generated
        except Exception:  # noqa: BLE001
            logger.exception("LLM e-mail generation failed; using templates")
    seed = int(hashlib.sha256(f"{profile.user_id}:{job.id}:{variant}".encode()).hexdigest()[:8], 16)
    return build_template_email(profile, job, company, match, contact, lang, with_cover_letter, seed)
