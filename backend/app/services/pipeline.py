"""End-to-end automation cycle used by the scheduler and the "Run now" button."""

import logging
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import JobMatch, User
from app.services.applications import ApplicationError, prepare_application, send_application
from app.services.company_research.service import research_company
from app.services.contact_discovery.service import classify_application_method, discover_contacts
from app.services.excel_export.workbook import sync_workbook
from app.services.job_discovery.http import PoliteHttpClient
from app.services.job_discovery.service import DiscoveryReport, run_discovery
from app.services.job_matching.service import match_jobs_for_user
from app.services.notifications.service import notify_approval_needed, notify_new_matches

logger = logging.getLogger(__name__)


@dataclass
class UserCycleReport:
    user_id: int
    new_matches: int = 0
    notified: int = 0
    prepared: int = 0
    auto_sent: int = 0
    errors: list[str] = field(default_factory=list)


def enrich_match(db: Session, match: JobMatch, http: PoliteHttpClient | None) -> None:
    """Company research + contact discovery for a promising match."""
    job = match.job
    if job.company is not None and http is not None:
        research_company(db, job.company, http)
    discover_contacts(db, job, http)
    job.application_method = classify_application_method(job, job.company)
    db.flush()


def process_user(
    db: Session, user: User, job_ids: list[int] | None, http: PoliteHttpClient | None, rematch: bool = False
) -> UserCycleReport:
    report = UserCycleReport(user_id=user.id)
    matches = match_jobs_for_user(db, user, job_ids, rematch=rematch)
    report.new_matches = len(matches)
    automation = user.automation
    for match in matches:
        if match.eligible and match.score >= 55:
            try:
                enrich_match(db, match, http)
            except Exception:  # noqa: BLE001
                logger.exception("Enrichment failed for job %s", match.job_id)
    report.notified = notify_new_matches(db, user, matches)

    threshold = automation.auto_prepare_min_score if automation else 70
    for match in sorted(matches, key=lambda m: -m.score):
        if not match.eligible or match.score < threshold or match.job.application_method != "direct_email":
            continue
        try:
            with db.begin_nested():
                application = prepare_application(db, user, match.job)
            report.prepared += 1
            if application.status == "pending_approval":
                notify_approval_needed(db, user, application)
            elif application.status == "approved":
                send_application(db, application)
                report.auto_sent += 1
        except ApplicationError as exc:
            report.errors.append(f"job {match.job_id}: {exc}")
    if automation is None or automation.excel_auto_sync:
        sync_workbook(db, user)
    db.commit()
    return report


def active_users(db: Session) -> list[User]:
    users = db.scalars(select(User).where(User.is_active.is_(True)))
    return [u for u in users if u.automation and u.automation.discovery_enabled and u.profile and u.profile.skills]


def run_cycle(
    db: Session, http: PoliteHttpClient | None = None, source_keys: list[str] | None = None
) -> tuple[DiscoveryReport, list[UserCycleReport]]:
    own = http is None
    http = http or PoliteHttpClient()
    try:
        discovery = run_discovery(db, source_keys, http)
        reports = [process_user(db, user, None, http) for user in active_users(db)]
    finally:
        if own:
            http.close()
    return discovery, reports
