"""Discovery orchestration: run adapters, normalise, classify, de-duplicate and store jobs."""

import logging
from dataclasses import dataclass, field
from datetime import UTC, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.models import JobOffer, JobPreference, JobSource
from app.services.company_research.service import get_or_create_company, infer_website
from app.services.contact_discovery.service import classify_application_method
from app.services.job_discovery.base import NormalizedJob, SearchQuery
from app.services.job_discovery.http import PoliteHttpClient
from app.services.job_discovery.location import classify_location, detect_employment_type, detect_seniority
from app.services.job_discovery.registry import ADAPTERS, default_enabled, get_adapter
from app.services.text_utils import detect_language, fingerprint, summarize

logger = logging.getLogger(__name__)

_EMPLOYMENT_MAP = {
    "full_time": "full_time",
    "full time": "full_time",
    "fulltime": "full_time",
    "part_time": "part_time",
    "part time": "part_time",
    "contract": "contract",
    "contractor": "contract",
    "freelance": "freelance",
    "internship": "internship",
    "intern": "internship",
    "temporary": "contract",
}
_SENIORITY_MAP = {
    "entry-level": "junior",
    "entry level": "junior",
    "junior": "junior",
    "mid-level": "mid",
    "senior": "senior",
    "lead": "senior",
    "manager": "senior",
    "director": "senior",
    "executive": "senior",
    "intern": "internship",
    "internship": "internship",
}


@dataclass
class DiscoveryReport:
    sources: dict[str, str] = field(default_factory=dict)
    created: int = 0
    updated: int = 0
    duplicates: int = 0
    new_job_ids: list[int] = field(default_factory=list)


def sync_sources(db: Session) -> dict[str, JobSource]:
    """Ensure every registered adapter has a JobSource row."""
    existing = {s.key: s for s in db.scalars(select(JobSource))}
    for key, cls in ADAPTERS.items():
        if key not in existing:
            source = JobSource(
                key=key,
                name=cls.name,
                kind=cls.kind,
                base_url=cls.base_url,
                attribution=cls.attribution,
                terms_url=cls.terms_url,
                enabled=default_enabled(key),
            )
            db.add(source)
            existing[key] = source
    db.flush()
    return existing


def build_query(db: Session) -> SearchQuery:
    keywords: list[str] = []
    max_age = 14
    for pref in db.scalars(select(JobPreference)):
        for keyword in pref.keywords or []:
            if keyword.lower() not in (k.lower() for k in keywords):
                keywords.append(keyword)
        max_age = max(max_age, pref.max_job_age_days or 0)
    return SearchQuery(keywords=keywords[:12], max_age_days=max_age)


def _normalise_type(value: str | None, mapping: dict[str, str]) -> str | None:
    if not value:
        return None
    lower = value.lower()
    for key, mapped in mapping.items():
        if key in lower:
            return mapped
    return None


def upsert_job(
    db: Session, source: JobSource, item: NormalizedJob, owner_user_id: int | None = None
) -> tuple[JobOffer | None, str]:
    """Store one job. Returns (job, 'created' | 'updated' | 'duplicate')."""
    if not item.title or not (item.url or owner_user_id):
        return None, "duplicate"
    existing = db.scalar(
        select(JobOffer).where(JobOffer.source_id == source.id, JobOffer.external_id == item.external_id[:300])
    )
    loc = classify_location(
        item.location_raw,
        item.title,
        item.description,
        item.remote_hint,
        item.location_restrictions,
        item.timezone_hint,
    )
    fp = fingerprint(item.company_name, item.title, loc.city or loc.country or loc.remote_scope)
    if existing is None:
        duplicate = db.scalar(
            select(JobOffer).where(
                JobOffer.fingerprint == fp,
                JobOffer.source_id != source.id,
                JobOffer.discovered_at >= utcnow() - timedelta(days=45),
                (JobOffer.owner_user_id.is_(None)) | (JobOffer.owner_user_id == owner_user_id),
            )
        )
        if duplicate is not None:
            return duplicate, "duplicate"
    job = existing or JobOffer(source_id=source.id, external_id=item.external_id[:300], owner_user_id=owner_user_id)
    company = get_or_create_company(db, item.company_name or "Unknown company", item.company_website, item.company_logo)
    infer_website(company, item.apply_url or item.url, item.description)

    job.fingerprint = fp
    job.company_id = company.id
    job.company = company
    job.company_name = item.company_name or company.name
    job.title = item.title[:300]
    job.description = item.description
    job.description_summary = summarize(item.description, 450)
    job.location_raw = (item.location_raw or "")[:300]
    job.city, job.country = loc.city, loc.country
    job.work_arrangement, job.remote_scope = loc.work_arrangement, loc.remote_scope
    job.eligible_regions = loc.eligible_regions
    job.eligibility_notes = "; ".join(loc.notes)
    job.timezone_requirement = loc.timezone_requirement
    job.employment_type = _normalise_type(item.employment_type, _EMPLOYMENT_MAP) or detect_employment_type(
        item.title, item.description
    )
    job.seniority = _normalise_type(item.seniority, _SENIORITY_MAP) or detect_seniority(item.title, item.description)
    job.language = (
        item.language if item.language in ("fr", "en", "ar") else detect_language(f"{item.title}\n{item.description}")
    )
    job.tags = item.tags
    job.salary = item.salary
    job.url = item.url[:800]
    job.apply_url = (item.apply_url or item.url or "")[:800] or None
    job.published_at = item.published_at
    job.is_active = True
    job.analysis = {}  # re-analysed by the matcher
    job.application_method = classify_application_method(job, company)
    if existing is None:
        db.add(job)
    db.flush()
    return job, "created" if existing is None else "updated"


def run_discovery(
    db: Session, source_keys: list[str] | None = None, http: PoliteHttpClient | None = None
) -> DiscoveryReport:
    report = DiscoveryReport()
    sources = sync_sources(db)
    query = build_query(db)
    own_http = http is None
    http = http or PoliteHttpClient()
    try:
        for key, source in sources.items():
            if key == "manual" or (source_keys and key not in source_keys) or (not source_keys and not source.enabled):
                continue
            adapter = get_adapter(key)
            if adapter.min_interval_hours and source.last_run_at:
                last = source.last_run_at if source.last_run_at.tzinfo else source.last_run_at.replace(tzinfo=UTC)
                if utcnow() - last < timedelta(hours=adapter.min_interval_hours):
                    status = f"skipped: fetched less than {adapter.min_interval_hours:g} h ago (source terms)"
                    report.sources[key] = source.last_status = status
                    continue
            try:
                items = adapter.fetch(query, http)
            except Exception as exc:  # noqa: BLE001 - one failing source must not stop the others
                logger.warning("Source %s failed: %s", key, exc)
                source.last_status = f"error: {type(exc).__name__}: {str(exc)[:200]}"
                report.sources[key] = source.last_status
                source.last_run_at = utcnow()
                continue
            cutoff = utcnow() - timedelta(days=query.max_age_days)
            counts = {"created": 0, "updated": 0, "duplicate": 0}
            for item in items:
                if item.published_at and item.published_at < cutoff:
                    continue
                with db.begin_nested():
                    job, outcome = upsert_job(db, source, item)
                counts[outcome] += 1
                if outcome == "created" and job is not None:
                    report.new_job_ids.append(job.id)
            report.created += counts["created"]
            report.updated += counts["updated"]
            report.duplicates += counts["duplicate"]
            source.last_run_at = utcnow()
            source.last_status = f"ok: {len(items)} fetched, {counts['created']} new"
            report.sources[key] = source.last_status
            db.commit()
    finally:
        if own_http:
            http.close()
    return report
