"""Match jobs against a user's profile and preferences; persist JobMatch rows."""

import logging
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.models import JobMatch, JobOffer, User
from app.services.job_discovery.location import LocationInfo, check_eligibility
from app.services.job_matching.analyzer import analyze_job
from app.services.job_matching.scorer import CandidateSnapshot, PreferenceSnapshot, score_match
from app.services.llm.base import LLMProvider
from app.services.llm.factory import provider_for_user

logger = logging.getLogger(__name__)


def candidate_snapshot(user: User) -> CandidateSnapshot:
    p = user.profile
    projects_text = " ".join(
        f"{x.get('name', '')} {x.get('description', '')} {' '.join(x.get('technologies', []))}"
        for x in p.projects or []
    )
    exp_text = " ".join(f"{x.get('title', '')} {x.get('description', '')}" for x in p.experience or [])
    skills = {s.name for s in p.skills}
    return CandidateSnapshot(
        skills=skills,
        years_experience=p.years_experience or 0.0,
        education_level=p.education_level or 0,
        is_student=p.is_student,
        languages={l.get("language"): l.get("cefr", "") for l in p.languages or [] if l.get("language")},
        headline=p.headline,
        text=f"{p.headline} {p.summary} {' '.join(skills)} {projects_text} {exp_text}",
        projects=p.projects or [],
        experience=p.experience or [],
    )


def preference_snapshot(user: User) -> PreferenceSnapshot:
    pr = user.preferences
    return PreferenceSnapshot(
        weights=pr.matching_weights or {},
        fields=pr.fields or [],
        keywords=pr.keywords or [],
        seniority_levels=pr.seniority_levels or [],
        work_arrangements=pr.work_arrangements or [],
        employment_types=pr.employment_types or [],
        local_cities=pr.local_cities or [],
        excluded_keywords=pr.excluded_keywords or [],
        excluded_companies=pr.excluded_companies or [],
    )


def location_info_of(job: JobOffer) -> LocationInfo:
    info = LocationInfo(
        work_arrangement=job.work_arrangement,
        remote_scope=job.remote_scope,
        city=job.city,
        country=job.country,
        eligible_regions=list(job.eligible_regions or []),
        timezone_requirement=job.timezone_requirement,
    )
    if job.timezone_requirement:
        from app.services.job_discovery.location import _parse_timezone

        info.tz_range = _parse_timezone(job.timezone_requirement)[1]
    notes = (job.eligibility_notes or "").lower()
    if (
        "citizen" in notes
        or "clearance" in notes
        or "authori" in notes
        or "right to work" in notes
        or "eligible to work" in notes
    ):
        info.authorization_required = job.eligibility_notes
    return info


def visible_jobs_query(user_id: int):
    return select(JobOffer).where(
        JobOffer.is_active.is_(True), or_(JobOffer.owner_user_id.is_(None), JobOffer.owner_user_id == user_id)
    )


def _semantic(llm: LLMProvider, cand: CandidateSnapshot, job: JobOffer) -> float | None:
    vectors = llm.embed([cand.text[:6000], f"{job.title}\n{job.description[:6000]}"])
    if not vectors or len(vectors) != 2:
        return None
    a, b = vectors
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm = (sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5)
    return max(0.0, min(1.0, (dot / norm - 0.2) / 0.5)) if norm else None


LLM_ANALYSIS_MIN_SCORE = 50.0  # only promising, eligible jobs are worth an LLM call


def match_job(
    db: Session, user: User, job: JobOffer, cand: CandidateSnapshot, prefs: PreferenceSnapshot, llm: LLMProvider
) -> tuple[JobMatch, bool]:
    """Two-stage scoring: rules first for every job; the LLM refines the analysis only for promising
    eligible jobs (cost control), and the job is then re-scored."""
    if not job.analysis:
        job.analysis = analyze_job(job.title, job.description, None)
    eligibility = check_eligibility(location_info_of(job), user.preferences.candidate_country or "Morocco")
    semantic = _semantic(llm, cand, job) if llm.name == "openai_compatible" else None

    def score():
        return score_match(
            job.title,
            job.description,
            job.company_name,
            job.seniority,
            job.work_arrangement,
            job.employment_type,
            job.city,
            job.analysis,
            eligibility,
            cand,
            prefs,
            semantic,
        )

    result = score()
    if (
        llm.name != "heuristic"
        and not job.analysis.get("llm_checked")
        and result.eligible
        and result.score >= LLM_ANALYSIS_MIN_SCORE
    ):
        refined = analyze_job(job.title, job.description, llm)
        if refined.get("method") == "rules+llm":  # LLM unavailable → retried on a later run
            job.analysis = {**refined, "llm_checked": True}
            result = score()
    match = db.scalar(select(JobMatch).where(JobMatch.user_id == user.id, JobMatch.job_id == job.id))
    created = match is None
    if created:
        match = JobMatch(user_id=user.id, job_id=job.id)
        db.add(match)
    match.score = result.score
    match.category = result.category
    match.breakdown = result.breakdown
    match.matching_skills = result.matching_skills
    match.missing_skills = result.missing_skills
    match.relevant_experience = result.relevant_experience
    match.weaknesses = result.weaknesses
    match.explanation = result.explanation
    match.recommendation = result.recommendation
    match.eligible = result.eligible
    db.flush()
    return match, created


def match_jobs_for_user(
    db: Session, user: User, job_ids: list[int] | None = None, rematch: bool = False
) -> list[JobMatch]:
    """Score visible jobs for the user. Returns newly created matches."""
    if user.profile is None or user.preferences is None or not user.profile.skills:
        return []
    cand, prefs = candidate_snapshot(user), preference_snapshot(user)
    llm = provider_for_user(user.automation)
    query = visible_jobs_query(user.id)
    max_age = user.preferences.max_job_age_days or 30
    query = query.where(
        or_(JobOffer.published_at.is_(None), JobOffer.published_at >= utcnow() - timedelta(days=max_age))
    )
    if user.preferences.enabled_sources:
        from app.models import JobSource

        allowed = select(JobSource.id).where(JobSource.key.in_([*user.preferences.enabled_sources, "manual"]))
        query = query.where(JobOffer.source_id.in_(allowed))
    if job_ids is not None:
        query = query.where(JobOffer.id.in_(job_ids))
    elif not rematch:
        already = select(JobMatch.job_id).where(JobMatch.user_id == user.id)
        query = query.where(JobOffer.id.not_in(already))
    created = []
    for job in db.scalars(query):
        try:
            match, is_new = match_job(db, user, job, cand, prefs, llm)
        except Exception:  # noqa: BLE001 - one malformed job must not stop the batch
            logger.exception("Matching failed for job %s", job.id)
            continue
        if is_new:
            created.append(match)
    db.commit()
    return created
