"""Celery tasks: thin wrappers around services, each with its own DB session."""

import logging
from datetime import timedelta

from sqlalchemy import select

from app.core.database import SessionLocal, utcnow
from app.models import Application, JobMatch, JobOffer, Notification, User
from app.services.applications import MAX_ATTEMPTS, ApplicationError, send_application
from app.services.excel_export.workbook import sync_workbook
from app.services.notifications.service import send_digest
from app.services.pipeline import process_user, run_cycle
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.jobs.discovery_cycle")
def discovery_cycle(source_keys: list[str] | None = None) -> dict:
    with SessionLocal() as db:
        discovery, reports = run_cycle(db, source_keys=source_keys)
        return {"sources": discovery.sources, "created": discovery.created, "users": [r.__dict__ for r in reports]}


@celery_app.task(name="app.tasks.jobs.process_user")
def process_user_task(user_id: int, rematch: bool = False) -> dict:
    from app.services.job_discovery.http import PoliteHttpClient

    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None:
            return {}
        http = PoliteHttpClient()
        try:
            return process_user(db, user, None, http, rematch=rematch).__dict__
        finally:
            http.close()


@celery_app.task(name="app.tasks.jobs.daily_digests")
def daily_digests() -> int:
    total = 0
    with SessionLocal() as db:
        for user in db.scalars(select(User).where(User.is_active.is_(True))):
            if user.automation and user.automation.notification_frequency == "daily":
                total += send_digest(db, user)
        db.commit()
    return total


@celery_app.task(name="app.tasks.jobs.send_application", bind=True, max_retries=MAX_ATTEMPTS - 1)
def send_application_task(self, application_id: int) -> str:
    with SessionLocal() as db:
        application = db.get(Application, application_id)
        if application is None:
            return "missing"
        try:
            send_application(db, application)
            db.commit()
            return "sent"
        except ApplicationError as exc:
            db.commit()
            if application.status == "failed" and application.attempts < MAX_ATTEMPTS:
                raise self.retry(countdown=300 * (2 ** (application.attempts - 1)), exc=exc) from exc
            return f"blocked: {exc}"


@celery_app.task(name="app.tasks.jobs.send_approved")
def send_approved() -> int:
    """Send applications that were approved (by the user or an authorised auto-rule)."""
    count = 0
    with SessionLocal() as db:
        ids = list(
            db.scalars(
                select(Application.id).where(Application.status == "approved", Application.approved_at.is_not(None))
            )
        )
    for application_id in ids:
        if send_application_task.run(application_id) == "sent":
            count += 1
    return count


@celery_app.task(name="app.tasks.jobs.sync_all_workbooks")
def sync_all_workbooks() -> int:
    with SessionLocal() as db:
        users = [u for u in db.scalars(select(User)) if not u.automation or u.automation.excel_auto_sync]
        for user in users:
            sync_workbook(db, user)
        db.commit()
        return len(users)


@celery_app.task(name="app.tasks.jobs.retention_cleanup")
def retention_cleanup() -> int:
    """Apply each user's data-retention setting to notifications and dismissed matches,
    and deactivate stale job offers."""
    removed = 0
    with SessionLocal() as db:
        for user in db.scalars(select(User)):
            days = user.automation.data_retention_days if user.automation else 365
            cutoff = utcnow() - timedelta(days=days)
            for n in db.scalars(
                select(Notification).where(Notification.user_id == user.id, Notification.created_at < cutoff)
            ):
                db.delete(n)
                removed += 1
            for m in db.scalars(
                select(JobMatch).where(
                    JobMatch.user_id == user.id, JobMatch.status == "dismissed", JobMatch.updated_at < cutoff
                )
            ):
                db.delete(m)
                removed += 1
        for job in db.scalars(select(JobOffer).where(JobOffer.discovered_at < utcnow() - timedelta(days=120))):
            job.is_active = False
        db.commit()
    return removed
