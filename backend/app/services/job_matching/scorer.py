"""Weighted, explainable job/candidate compatibility scoring."""

import math
import re
from collections import Counter
from dataclasses import dataclass, field

from app.models.user import DEFAULT_WEIGHTS
from app.services.job_discovery.location import Eligibility
from app.services.job_matching.skills import related_skills
from app.services.text_utils import strip_accents, tokenize

FIELD_TERMS = {
    "artificial intelligence": [
        "ai",
        "ia",
        "artificial intelligence",
        "intelligence artificielle",
        "llm",
        "nlp",
        "genai",
        "machine learning",
        "ذكاء",
    ],
    "machine learning": ["machine learning", "ml", "mlops", "apprentissage automatique", "تعلم آلي", "تعلم الآلي"],
    "deep learning": ["deep learning", "computer vision", "vision", "neural", "cnn", "nlp"],
    "data science": ["data scientist", "data science", "data analyst", "data", "analytics", "bi", "donnees"],
    "python development": ["python", "django", "fastapi", "flask"],
    "backend development": ["backend", "back-end", "back end", "api", "server", "software engineer", "developpeur"],
    "full-stack development": ["full stack", "fullstack", "full-stack", "web developer", "developpeur web"],
}
STOP = set(
    "the and for with you our are will this that your from have has les des une pour avec vous nous dans "
    "sur est par qui que aux ses son sont plus être etre job role team work".split()
)
SENIORITY_FIT = {"internship": 1.0, "junior": 1.0, "entry": 1.0, "unknown": 0.85, "mid": 0.5, "senior": 0.15}
CEFR_SCORE = {"native": 1.0, "C2": 1.0, "C1": 1.0, "B2": 0.9, "B1": 0.6, "A2": 0.3, "A1": 0.2, "": 0.7}


@dataclass
class CandidateSnapshot:
    skills: set[str]
    years_experience: float
    education_level: int
    is_student: bool
    languages: dict[str, str]  # language → CEFR
    headline: str
    text: str
    projects: list[dict] = field(default_factory=list)
    experience: list[dict] = field(default_factory=list)


@dataclass
class PreferenceSnapshot:
    weights: dict[str, float]
    fields: list[str]
    keywords: list[str]
    seniority_levels: list[str]
    work_arrangements: list[str]
    employment_types: list[str]
    local_cities: list[str]
    excluded_keywords: list[str]
    excluded_companies: list[str]


@dataclass
class MatchResult:
    score: float
    category: str
    breakdown: dict[str, dict]
    matching_skills: list[str]
    missing_skills: list[str]
    relevant_experience: list[str]
    weaknesses: list[str]
    explanation: str
    recommendation: str
    eligible: bool


def categorize(score: float) -> str:
    if score >= 85:
        return "excellent"
    if score >= 70:
        return "good"
    if score >= 55:
        return "potential"
    return "low"


def _cosine(a: str, b: str) -> float:
    ta = Counter(t for t in tokenize(a) if t not in STOP)
    tb = Counter(t for t in tokenize(b) if t not in STOP)
    if not ta or not tb:
        return 0.0
    dot = sum(ta[t] * tb[t] for t in ta.keys() & tb.keys())
    return dot / (math.sqrt(sum(v * v for v in ta.values())) * math.sqrt(sum(v * v for v in tb.values())))


def _skill_hit(skill: str, candidate: set[str]) -> tuple[float, str | None]:
    lower = {s.lower() for s in candidate}
    if skill.lower() in lower:
        return 1.0, None
    for rel in related_skills(skill):
        if rel.lower() in lower:
            return 0.5, rel
    return 0.0, None


_NON_TECH_ROLE = re.compile(
    r"\b(sales|account executive|account manager|business development|marketing|recruiter|talent acquisition|"
    r"customer success|customer support|support specialist|receptionist|receptionniste|commercial|comptable|"
    r"accountant|copywriter|community manager)\b"
)


def _title_score(title: str, description: str, prefs: PreferenceSnapshot, cand: CandidateSnapshot) -> float:
    t = f" {strip_accents(title.lower())} "
    head = strip_accents(description[:600].lower())
    terms: list[str] = []
    for f in prefs.fields:
        terms += FIELD_TERMS.get(f.lower(), [f.lower()])
    terms += [k.lower() for k in prefs.keywords]

    def has(term: str, text: str) -> bool:
        return re.search(rf"(?<![a-z]){re.escape(strip_accents(term))}(?![a-z])", text) is not None

    if any(has(term, t) for term in terms):
        return 1.0
    if _NON_TECH_ROLE.search(t):
        return 0.1  # sales / marketing / support roles are outside technical target fields
    if any(s.lower() in t for s in cand.skills if len(s) > 2):
        return 0.75
    if any(has(term, head) for term in terms):
        return 0.55
    return 0.2


def score_match(
    title: str,
    description: str,
    company_name: str,
    seniority: str,
    work_arrangement: str,
    employment_type: str,
    city: str | None,
    analysis: dict,
    eligibility: Eligibility,
    cand: CandidateSnapshot,
    prefs: PreferenceSnapshot,
    semantic: float | None = None,
) -> MatchResult:
    weights = {k: float(prefs.weights.get(k, v)) for k, v in DEFAULT_WEIGHTS.items()}
    breakdown: dict[str, dict] = {}
    weaknesses: list[str] = []

    # 1. Skills
    required, preferred = analysis.get("required_skills", []), analysis.get("preferred_skills", [])
    matching, missing_required, missing_preferred = [], [], []
    req_scores, pref_scores = [], []
    missing_core: list[str] = []
    for skills, scores, missing in (
        (required, req_scores, missing_required),
        (preferred, pref_scores, missing_preferred),
    ):
        title_l = title.lower()
        for skill in skills:
            hit, rel = _skill_hit(skill, cand.skills)
            scores.append(hit)
            # A technology named in the title ("Backend Engineer (Ruby)") is the core of the role: count it twice.
            if re.search(rf"(?<![a-z0-9]){re.escape(skill.lower())}(?![a-z0-9])", title_l):
                scores.append(hit)
                if hit == 0:
                    missing_core.append(skill)
            if hit == 1:
                matching.append(skill)
            elif hit > 0:
                matching.append(f"{skill} (related: {rel})")
            else:
                missing.append(skill)
    sim = semantic if semantic is not None else min(1.0, _cosine(cand.text, f"{title} {description}") / 0.35)
    if req_scores or pref_scores:
        req = sum(req_scores) / len(req_scores) if req_scores else None
        pref = sum(pref_scores) / len(pref_scores) if pref_scores else None
        explicit = (
            (0.8 * req + 0.2 * pref) if req is not None and pref is not None else (req if req is not None else pref)
        )
        # Long requirement lists rarely expect every item: soften the penalty
        if len(required) >= 8:
            explicit = min(1.0, explicit * 1.15)
        skills_score = 0.85 * explicit + 0.15 * sim
    else:
        # No technical requirement detected: text similarity alone is weak evidence of fit.
        skills_score = min(0.5, 0.6 * sim)
        weaknesses.append("No technical requirements detected in the offer")
    breakdown["skills"] = {
        "score": round(skills_score, 3),
        "required": required,
        "preferred": preferred,
        "semantic_similarity": round(sim, 3),
    }
    if missing_required:
        weaknesses.append("Missing required skills: " + ", ".join(missing_required[:6]))

    # 2. Experience & seniority
    years_min = analysis.get("years_min")
    if years_min is None:
        exp_score = SENIORITY_FIT.get(seniority, 0.85)
    else:
        gap = years_min - cand.years_experience
        exp_score = 1.0 if gap <= 0 else 0.75 if gap <= 1 else 0.5 if gap <= 2 else 0.25 if gap <= 4 else 0.05
        if gap > 0:
            weaknesses.append(f"Requires {years_min}+ years of experience (CV shows {cand.years_experience:g})")
    if seniority == "senior":
        exp_score = min(exp_score, 0.2)
        weaknesses.append("Senior-level position")
    if prefs.seniority_levels and seniority not in ("unknown", *prefs.seniority_levels):
        exp_score *= 0.8
    breakdown["experience"] = {
        "score": round(exp_score, 3),
        "years_required": years_min,
        "candidate_years": cand.years_experience,
        "seniority": seniority,
    }

    # 3. Education
    edu_req = analysis.get("education_level")
    if edu_req is None or cand.education_level >= edu_req:
        edu_score = 1.0
    elif cand.is_student and (employment_type == "internship" or analysis.get("student_ok")):
        edu_score = 0.85  # student currently pursuing the degree
    elif cand.education_level >= edu_req - 2:
        edu_score = 0.5
        weaknesses.append(f"Asks for Bac+{edu_req}; CV shows Bac+{cand.education_level}")
    else:
        edu_score = 0.2
        weaknesses.append(f"Asks for Bac+{edu_req}; CV shows Bac+{cand.education_level}")
    breakdown["education"] = {"score": edu_score, "required_level": edu_req, "candidate_level": cand.education_level}

    # 4. Title & responsibilities
    title_score = _title_score(title, description, prefs, cand)
    breakdown["title"] = {"score": title_score}

    # 5. Location & eligibility
    loc_score = {True: 1.0, None: 0.5, False: 0.0}[eligibility.eligible]
    if prefs.work_arrangements and work_arrangement not in ("unknown", *prefs.work_arrangements):
        loc_score *= 0.5
    if (
        prefs.local_cities
        and city
        and work_arrangement in ("onsite", "hybrid")
        and city.lower() not in (c.lower() for c in prefs.local_cities)
    ):
        loc_score *= 0.6
    breakdown["location"] = {"score": loc_score, "eligible": eligibility.eligible, "reason": eligibility.reason}
    if eligibility.eligible is False:
        weaknesses.append(f"Not eligible: {eligibility.reason}")
    elif eligibility.eligible is None:
        weaknesses.append(f"Eligibility to confirm: {eligibility.reason}")

    # 6. Languages
    lang_scores = []
    for language in analysis.get("languages_required", []):
        level = cand.languages.get(language)
        s = CEFR_SCORE.get(level, 0.7) if level is not None else 0.0
        lang_scores.append(s)
        if level is None:
            weaknesses.append(f"{language} required (not listed on CV)")
    lang_score = sum(lang_scores) / len(lang_scores) if lang_scores else 1.0
    if any(lang not in cand.languages for lang in analysis.get("languages_preferred", [])):
        lang_score *= 0.95
    breakdown["languages"] = {"score": round(lang_score, 3), "required": analysis.get("languages_required", [])}

    components = {
        "skills": skills_score,
        "experience": exp_score,
        "education": edu_score,
        "title": title_score,
        "location": loc_score,
        "languages": lang_score,
    }
    total_weight = sum(weights.values()) or 1
    score = sum(weights[k] * components[k] for k in components) / total_weight * 100
    for k in components:
        breakdown[k]["weight"] = weights[k]
        breakdown[k]["points"] = round(weights[k] * components[k] / total_weight * 100, 1)

    eligible = eligibility.eligible is not False
    if not eligible:
        score = min(score, 40.0)
    # Gates: a strong skill overlap must not hide a level or field mismatch.
    gap_years = (years_min or 0) - cand.years_experience
    too_senior = seniority == "senior" or gap_years >= 3
    if too_senior and "senior" not in prefs.seniority_levels:
        score = min(score, 60.0)
        if seniority != "senior":
            weaknesses.append("Requires much more experience than your profile shows")
    any_skill_hit = any(h > 0 for h in req_scores + pref_scores)
    if title_score <= 0.2:
        score = min(score, 50.0 if any_skill_hit else 45.0)
        weaknesses.append("Outside your target fields")
    if missing_core:
        score = min(score, 65.0)
        weaknesses.append("Core technology of the role not in your profile: " + ", ".join(missing_core[:3]))
    text_l = f"{title} {description}".lower()
    excluded = [k for k in prefs.excluded_keywords if k and k.lower() in text_l]
    if excluded or any(c and c.lower() in company_name.lower() for c in prefs.excluded_companies):
        score = min(score, 10.0)
        weaknesses.append("Matches one of your exclusions" + (f" ({', '.join(excluded)})" if excluded else ""))
    score = round(score, 1)
    category = categorize(score)

    job_skills = {s.lower() for s in required + preferred}
    relevant = []
    for project in cand.projects:
        techs = [
            t
            for t in project.get("technologies", [])
            if any(t.lower().startswith(s) or s in t.lower() for s in job_skills)
        ]
        if techs:
            relevant.append(f"Project {project.get('name')}: {', '.join(techs[:5])}")
    for exp in cand.experience:
        techs = [t for t in exp.get("technologies", []) if t.lower() in job_skills]
        if techs or _cosine(f"{exp.get('title', '')} {exp.get('description', '')}", title) > 0.2:
            relevant.append(f"{exp.get('title')} at {exp.get('company')}")

    strengths = [s for s in matching if "(related" not in s][:5]
    parts = [f"Score {score:.0f}/100 ({category})."]
    if strengths:
        parts.append("Strong overlap on " + ", ".join(strengths) + ".")
    if relevant:
        parts.append("Relevant: " + "; ".join(relevant[:2]) + ".")
    parts.append(eligibility.reason + ".")
    if missing_required:
        parts.append("Gaps: " + ", ".join(missing_required[:4]) + ".")
    explanation = " ".join(parts)

    if not eligible:
        recommendation = "Skip — you do not meet the location / work-authorisation conditions."
    elif too_senior and "senior" not in prefs.seniority_levels:
        recommendation = "Probably too senior for now — apply only if the company also hires juniors."
    elif category == "excellent":
        recommendation = "Apply now — this offer fits your profile very well."
    elif category == "good":
        recommendation = "Apply — highlight " + (", ".join(strengths[:3]) or "your projects") + " in your application."
    elif category == "potential":
        recommendation = "Consider applying if the role interests you; address the gaps in your message."
    else:
        recommendation = "Low priority."

    return MatchResult(
        score=score,
        category=category,
        breakdown=breakdown,
        matching_skills=matching,
        missing_skills=missing_required + missing_preferred,
        relevant_experience=relevant,
        weaknesses=weaknesses,
        explanation=explanation,
        recommendation=recommendation,
        eligible=eligible,
    )
