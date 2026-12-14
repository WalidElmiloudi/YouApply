"""Job opportunities, matches, manual import and discovery control."""

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import utcnow
from app.core.deps import DB, CurrentUser
from app.models import Application, JobMatch, JobOffer, JobSource, User
from app.schemas.common import (
    CompanyOut,
    JobDetailOut,
    JobPage,
    JobSummaryOut,
    ManualJobIn,
    MatchOut,
    MatchUpdateIn,
    SourceOut,
)
from app.services.contact_discovery.service import best_contact
from app.services.job_discovery.http import PoliteHttpClient
from app.services.job_discovery.service import sync_sources, upsert_job
from app.services.job_discovery.sources.manual import ManualImportAdapter
from app.services.job_matching.service import match_jobs_for_user
from app.services.pipeline import enrich_match, process_user

router = APIRouter(tags=["jobs"])


def get_visible_job(db: Session, user: User, job_id: int) -> JobOffer:
    job = db.get(JobOffer, job_id)
    if job is None or job.owner_user_id not in (None, user.id):
        raise HTTPException(404, "Job not found")
    return job


def job_summary(job: JobOffer, match: JobMatch | None, app: Application | None, detail: bool = False):
    contact = best_contact(job.company, job)
    base = dict(
        id=job.id,
        title=job.title,
        company_name=job.company_name,
        company_id=job.company_id,
        location_raw=job.location_raw,
        city=job.city,
        country=job.country,
        work_arrangement=job.work_arrangement,
        remote_scope=job.remote_scope,
        employment_type=job.employment_type,
        seniority=job.seniority,
        language=job.language,
        salary=job.salary,
        url=job.url,
        apply_url=job.apply_url,
        application_method=job.application_method,
        published_at=job.published_at,
        discovered_at=job.discovered_at,
        source_name=job.source.name if job.source else "",
        source_attribution=job.source.attribution if job.source else "",
        match=MatchOut.model_validate(match) if match else None,
        application_status=app.status if app else None,
        hr_email=contact.email if contact else None,
    )
    if not detail:
        return JobSummaryOut(**base)
    return JobDetailOut(
        **base,
        description=job.description,
        description_summary=job.description_summary,
        eligible_regions=job.eligible_regions or [],
        eligibility_notes=job.eligibility_notes,
        timezone_requirement=job.timezone_requirement,
        tags=job.tags or [],
        analysis=job.analysis or {},
        company=CompanyOut.model_validate(job.company) if job.company else None,
    )


@router.get("/jobs", response_model=JobPage)
def list_jobs(
    user: CurrentUser,
    db: DB,
    q: str | None = None,
    country: str | None = None,
    city: str | None = None,
    work_arrangement: list[str] | None = Query(default=None),
    employment_type: list[str] | None = Query(default=None),
    min_score: float | None = Query(default=None, ge=0, le=100),
    category: str | None = None,
    application_method: str | None = None,
    application_status: str | None = None,
    match_status: str | None = None,
    eligible_only: bool = False,
    published_within_days: int | None = None,
    source: str | None = None,
    sort: Literal["score", "published", "discovered"] = "score",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    query = (
        select(JobOffer, JobMatch, Application)
        .join(JobMatch, (JobMatch.job_id == JobOffer.id) & (JobMatch.user_id == user.id))
        .outerjoin(Application, (Application.job_id == JobOffer.id) & (Application.user_id == user.id))
        .where(or_(JobOffer.owner_user_id.is_(None), JobOffer.owner_user_id == user.id))
    )
    if q:
        like = f"%{q.lower()}%"
        query = query.where(
            or_(
                func.lower(JobOffer.title).like(like),
                func.lower(JobOffer.company_name).like(like),
                func.lower(JobOffer.description).like(like),
            )
        )
    if country:
        query = query.where(func.lower(JobOffer.country) == country.lower())
    if city:
        query = query.where(func.lower(JobOffer.city) == city.lower())
    if work_arrangement:
        query = query.where(JobOffer.work_arrangement.in_(work_arrangement))
    if employment_type:
        query = query.where(JobOffer.employment_type.in_(employment_type))
    if min_score is not None:
        query = query.where(JobMatch.score >= min_score)
    if category:
        query = query.where(JobMatch.category == category)
    if application_method:
        query = query.where(JobOffer.application_method == application_method)
    if application_status:
        query = (
            query.where(Application.status == application_status)
            if application_status != "none"
            else query.where(Application.id.is_(None))
        )
    if match_status:
        query = query.where(JobMatch.status == match_status)
    else:
        query = query.where(JobMatch.status != "dismissed")
    if eligible_only:
        query = query.where(JobMatch.eligible.is_(True))
    if published_within_days:
        query = query.where(JobOffer.published_at >= utcnow() - timedelta(days=published_within_days))
    if source:
        query = query.join(JobSource, JobSource.id == JobOffer.source_id).where(JobSource.key == source)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    order = {
        "score": JobMatch.score.desc(),
        "published": JobOffer.published_at.desc().nulls_last(),
        "discovered": JobOffer.discovered_at.desc(),
    }[sort]
    rows = db.execute(query.order_by(order, JobOffer.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return JobPage(items=[job_summary(j, m, a) for j, m, a in rows], total=total, page=page, page_size=page_size)


@router.get("/jobs/{job_id}", response_model=JobDetailOut)
def job_detail(job_id: int, user: CurrentUser, db: DB):
    job = get_visible_job(db, user, job_id)
    match = db.scalar(select(JobMatch).where(JobMatch.user_id == user.id, JobMatch.job_id == job.id))
    app = db.scalar(select(Application).where(Application.user_id == user.id, Application.job_id == job.id))
    return job_summary(job, match, app, detail=True)


@router.patch("/jobs/{job_id}/match", response_model=MatchOut)
def update_match(job_id: int, payload: MatchUpdateIn, user: CurrentUser, db: DB):
    get_visible_job(db, user, job_id)
    match = db.scalar(select(JobMatch).where(JobMatch.user_id == user.id, JobMatch.job_id == job_id))
    if match is None:
        raise HTTPException(404, "No match for this job")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(match, key, value)
    db.commit()
    return match


@router.post("/jobs/{job_id}/research", response_model=JobDetailOut)
def research(job_id: int, user: CurrentUser, db: DB):
    """Run company research and public contact discovery for one job now."""
    job = get_visible_job(db, user, job_id)
    match = db.scalar(select(JobMatch).where(JobMatch.user_id == user.id, JobMatch.job_id == job.id))
    if match is None:
        match_jobs_for_user(db, user, [job.id], rematch=True)
        match = db.scalar(select(JobMatch).where(JobMatch.user_id == user.id, JobMatch.job_id == job.id))
    http = PoliteHttpClient()
    try:
        if match:
            enrich_match(db, match, http)
    finally:
        http.close()
    db.commit()
    return job_detail(job_id, user, db)


@router.post("/jobs/import", response_model=JobDetailOut, status_code=201)
def import_job(payload: ManualJobIn, user: CurrentUser, db: DB):
    """Add a job you found elsewhere (LinkedIn, Rekrute, Indeed...). Private to you."""
    if not payload.url and not (payload.title and payload.description):
        raise HTTPException(422, "Provide a URL, or a title and the job description")
    sources = sync_sources(db)
    http = PoliteHttpClient()
    try:
        item, status_message = ManualImportAdapter().build(
            http, payload.url, payload.title, payload.company, payload.description, payload.location
        )
    finally:
        http.close()
    if len(item.description) < 30:
        raise HTTPException(422, "Could not read the job description from the page; paste it into the form")
    job, _ = upsert_job(db, sources["manual"], item, owner_user_id=user.id)
    if job is None:
        raise HTTPException(422, "Could not import this job")
    match_jobs_for_user(db, user, [job.id], rematch=True)
    match = db.scalar(select(JobMatch).where(JobMatch.user_id == user.id, JobMatch.job_id == job.id))
    if match:
        enrich_match(db, match, None)
    db.commit()
    detail = job_detail(job.id, user, db)
    detail.eligibility_notes = (detail.eligibility_notes + " | " if detail.eligibility_notes else "") + status_message
    return detail


@router.post("/jobs/rematch")
def rematch_all(user: CurrentUser, db: DB) -> dict:
    """Re-score every visible job against the current profile and preferences."""
    report = process_user(db, user, None, None, rematch=True)
    return {"new_matches": report.new_matches, "prepared": report.prepared}


@router.get("/sources", response_model=list[SourceOut])
def list_sources(user: CurrentUser, db: DB):
    sync_sources(db)
    db.commit()
    return list(db.scalars(select(JobSource).order_by(JobSource.name)))


@router.post("/discovery/run")
def run_discovery_now(user: CurrentUser, db: DB, sync: bool = False) -> dict:
    """Trigger discovery + matching. Runs inline when sync=true or when Celery is disabled."""
    if sync or settings.run_tasks_inline:
        from app.services.pipeline import run_cycle

        discovery, reports = run_cycle(db)
        mine = next((r for r in reports if r.user_id == user.id), None)
        return {
            "mode": "sync",
            "sources": discovery.sources,
            "created": discovery.created,
            "new_matches": mine.new_matches if mine else 0,
            "prepared": mine.prepared if mine else 0,
            "notified": mine.notified if mine else 0,
        }
    from app.tasks.jobs import discovery_cycle

    task = discovery_cycle.delay()
    return {"mode": "queued", "task_id": task.id}
