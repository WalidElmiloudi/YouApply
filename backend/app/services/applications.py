"""Application workflow: prepare → (approve) → send, with safety guards.

Safety rules enforced here (and covered by tests):
* Nothing is sent without `approved_at` (set by the user, or by an auto-rule the user
  explicitly consented to).
* One application per (user, job); a company / recipient is not contacted twice within the
  cool-down period.
* Daily sending limit, global pause switch, opted-out contacts.
"""

import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import utcnow
from app.models import Application, ApplicationEvent, EmailAccount, EmailDraft, JobMatch, JobOffer, User
from app.services.contact_discovery.service import best_contact
from app.services.cv_tailor import render_cv_pdf, tailor_cv
from app.services.email_generator.cover_letter import letter_body_from_email, render_cover_letter
from app.services.email_generator.generator import generate_email
from app.services.email_generator.language import select_language
from app.services.email_sender.base import Attachment, OutgoingEmail, SendError
from app.services.email_sender.factory import sender_for
from app.services.llm.factory import provider_for_user
from app.services.profile_service import primary_cv
from app.services.text_utils import normalize_key

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3
SENDABLE = ("approved", "failed")


class ApplicationError(Exception):
    """Business-rule violation; message is safe to show to the user."""


def log_event(db: Session, application: Application, event_type: str, **detail) -> None:
    db.add(ApplicationEvent(application_id=application.id, event_type=event_type, detail=detail))


def _app_dir(user_id: int, application: Application, job: JobOffer) -> Path:
    slug = normalize_key(f"{job.company_name} {job.title}").replace(" ", "-")[:60]
    return settings.generated_dir / f"user_{user_id}" / f"{application.id:05d}-{slug}"


def prepare_application(
    db: Session, user: User, job: JobOffer, language: str | None = None, regenerate: bool = False
) -> Application:
    """Create (or regenerate) the application draft for a job."""
    if job.owner_user_id not in (None, user.id):
        raise ApplicationError("Job not found")
    application = db.scalar(select(Application).where(Application.user_id == user.id, Application.job_id == job.id))
    if application and application.status in ("sent", "sending", "applied_externally"):
        raise ApplicationError("You have already applied to this position")
    if application and not regenerate and application.drafts and language in (None, application.language):
        return application

    profile, automation = user.profile, user.automation
    if profile is None or not profile.full_name:
        raise ApplicationError("Complete your profile (upload a CV) before preparing applications")
    match = db.scalar(select(JobMatch).where(JobMatch.user_id == user.id, JobMatch.job_id == job.id))
    contact = best_contact(job.company, job)
    lang, reason = select_language(
        job, contact, profile.languages, user.preferences.application_languages if user.preferences else None, language
    )
    with_cover = bool(automation and automation.generate_cover_letters)

    if application is None:
        application = Application(user_id=user.id, job_id=job.id)
        db.add(application)
    application.match_id = match.id if match else None
    application.contact_id = contact.id if contact else None
    application.recipient_email = contact.email if contact else None
    application.method = job.application_method if not contact else "direct_email"
    application.language = lang
    cv = primary_cv(db, user.id)
    application.cv_document_id = cv.id if cv else None
    mode = automation.send_mode if automation else "approval"
    application.status = "draft" if mode == "draft" else "pending_approval"
    application.approved_at = None
    application.approved_by = None
    db.flush()

    variant = len(application.drafts)
    generated = generate_email(
        profile, job, job.company, match, contact, lang, with_cover, provider_for_user(automation), variant=variant
    )
    version = (application.drafts[-1].version + 1) if application.drafts else 1
    draft = EmailDraft(
        application_id=application.id,
        version=version,
        subject=generated.subject,
        body=generated.body,
        language=lang,
        generator=generated.generator,
    )
    db.add(draft)
    application.drafts.append(draft)

    directory = _app_dir(user.id, application, job)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"email_{lang}_v{version}.txt").write_text(
        f"Subject: {generated.subject}\n\n{generated.body}", encoding="utf-8"
    )
    application.cover_letter_path = None
    if with_cover:
        sender_lines = [profile.full_name, profile.location, profile.phone, profile.email]
        recipient_lines = [re.sub(r"\s*\((démo|demo)\)$", "", job.company_name)]
        if job.company and job.company.headquarters:
            recipient_lines.append(job.company.headquarters)
        elif job.city:
            recipient_lines.append(job.city)
        body = letter_body_from_email(generated.body, lang) + f"\n\n{profile.full_name}"
        city = (profile.location or "").split(",")[0].strip()
        path = render_cover_letter(
            directory / f"cover_letter_{lang}.pdf",
            lang,
            [l for l in sender_lines if l],
            recipient_lines,
            generated.subject,
            body,
            city,
        )
        application.cover_letter_path = str(path) if path else None
    application.tailored_cv_path = None
    if automation is None or automation.tailor_cv:
        try:
            tailored = tailor_cv(profile, job)  # headings follow the CV text, not the e-mail
            cv_path = render_cv_pdf(tailored, directory / f"cv_tailored_{tailored.language}.pdf")
            application.tailored_cv_path = str(cv_path) if cv_path else None
        except Exception:  # a rendering problem must not block the application; the original CV is used
            logger.exception("Tailored CV generation failed for application %s", application.id)
    log_event(
        db,
        application,
        "prepared",
        language=lang,
        language_reason=reason,
        generator=generated.generator,
        version=version,
        recipient=application.recipient_email,
    )
    db.flush()
    maybe_auto_approve(db, user, application)
    return application


def update_draft(db: Session, application: Application, subject: str, body: str) -> EmailDraft:
    if application.status in ("sent", "sending"):
        raise ApplicationError("Sent applications cannot be edited")
    version = application.drafts[-1].version + 1 if application.drafts else 1
    draft = EmailDraft(
        application_id=application.id,
        version=version,
        subject=subject[:300],
        body=body,
        language=application.language,
        generator="user",
    )
    db.add(draft)
    application.drafts.append(draft)
    if application.status == "approved":
        application.status, application.approved_at = "pending_approval", None  # edits need re-approval
    log_event(db, application, "edited", version=version)
    db.flush()
    return draft


def approve(db: Session, application: Application, recipient_email: str | None = None) -> Application:
    if application.status not in ("draft", "pending_approval", "failed"):
        raise ApplicationError(f"Cannot approve an application with status '{application.status}'")
    if recipient_email:
        application.recipient_email = recipient_email.strip()
    if not application.recipient_email:
        raise ApplicationError("No recipient e-mail: apply through the job's application page instead")
    if not application.drafts:
        raise ApplicationError("No draft to approve")
    application.status = "approved"
    application.approved_at = utcnow()
    application.approved_by = "user"
    log_event(db, application, "approved", by="user", recipient=application.recipient_email)
    db.flush()
    return application


def maybe_auto_approve(db: Session, user: User, application: Application) -> bool:
    """Approve automatically only within rules the user explicitly authorised."""
    a = user.automation
    if not a or a.send_mode != "auto" or not a.auto_send_consent_at or a.sending_paused:
        return False
    match = application.match
    contact = application.contact
    if not match or match.score < a.auto_send_min_score or not match.eligible:
        return False
    if application.method != "direct_email" or not contact or contact.opted_out:
        return False
    if a.auto_send_require_verified_contact and contact.verification_status not in (
        "verified_official",
        "published_in_offer",
    ):
        return False
    application.status = "approved"
    application.approved_at = utcnow()
    application.approved_by = "auto_rule"
    log_event(db, application, "approved", by="auto_rule", min_score=a.auto_send_min_score, score=match.score)
    db.flush()
    return True


def cancel(db: Session, application: Application) -> Application:
    if application.status in ("sent", "sending"):
        raise ApplicationError("Already sent")
    application.status, application.approved_at = "cancelled", None
    log_event(db, application, "cancelled")
    db.flush()
    return application


def sent_today(db: Session, user_id: int) -> int:
    start = datetime.combine(date.today(), datetime.min.time()).replace(tzinfo=utcnow().tzinfo)
    return (
        db.scalar(
            select(func.count(Application.id)).where(Application.user_id == user_id, Application.sent_at >= start)
        )
        or 0
    )


def _cooldown_conflict(db: Session, application: Application, days: int) -> Application | None:
    since = utcnow() - timedelta(days=days)
    job = application.job
    query = (
        select(Application)
        .join(JobOffer)
        .where(
            Application.user_id == application.user_id,
            Application.id != application.id,
            Application.sent_at.is_not(None),
            Application.sent_at >= since,
        )
    )
    for other in db.scalars(query):
        if (job.company_id and other.job.company_id == job.company_id) or (
            other.recipient_email and other.recipient_email == application.recipient_email
        ):
            return other
    return None


def default_account(db: Session, user: User) -> EmailAccount | None:
    account = db.scalar(
        select(EmailAccount).where(
            EmailAccount.user_id == user.id, EmailAccount.is_default.is_(True), EmailAccount.status == "connected"
        )
    )
    if account is None and settings.demo_mode:
        account = db.scalar(
            select(EmailAccount).where(EmailAccount.user_id == user.id, EmailAccount.provider == "mock")
        )
        if account is None:
            account = EmailAccount(
                user_id=user.id, provider="mock", email_address=user.email, display_name=user.full_name, is_default=True
            )
            db.add(account)
            db.flush()
    return account


def send_application(db: Session, application: Application) -> Application:
    """Send an approved application. Raises ApplicationError when a guard blocks it."""
    user = application.user
    automation = user.automation
    if application.approved_at is None or application.status not in SENDABLE:
        raise ApplicationError("This application has not been approved for sending")
    if automation and automation.sending_paused:
        raise ApplicationError("Sending is paused in your settings")
    if not application.recipient_email:
        raise ApplicationError("No recipient e-mail address")
    if application.contact and application.contact.opted_out:
        raise ApplicationError("This contact has opted out")
    if application.attempts >= MAX_ATTEMPTS:
        raise ApplicationError("Maximum number of attempts reached")
    limit = automation.daily_send_limit if automation else 10
    if sent_today(db, user.id) >= limit:
        raise ApplicationError(f"Daily sending limit reached ({limit})")
    conflict = _cooldown_conflict(db, application, automation.company_cooldown_days if automation else 30)
    if conflict:
        raise ApplicationError(f"You already contacted this company on {conflict.sent_at:%Y-%m-%d}")
    account = default_account(db, user)
    if account is None:
        raise ApplicationError("Connect an e-mail account in Settings first")

    draft = application.drafts[-1]
    attachments = []
    name = re.sub(r"[^A-Za-z0-9]+", "_", user.profile.full_name or "CV").strip("_")
    if application.tailored_cv_path and Path(application.tailored_cv_path).exists():
        attachments.append(Attachment(Path(application.tailored_cv_path), f"CV_{name}.pdf"))
    elif application.cv_document:
        ext = Path(application.cv_document.stored_path).suffix
        attachments.append(Attachment(Path(application.cv_document.stored_path), f"CV_{name}{ext}"))
    if application.cover_letter_path and Path(application.cover_letter_path).exists():
        label = {"fr": "Lettre_de_motivation", "en": "Cover_letter", "ar": "Cover_letter_AR"}[application.language]
        attachments.append(Attachment(Path(application.cover_letter_path), f"{label}.pdf"))
    message = OutgoingEmail(
        sender_email=account.email_address,
        sender_name=user.profile.full_name or user.full_name,
        to=application.recipient_email,
        subject=draft.subject,
        body=draft.body,
        attachments=attachments,
    )
    application.status = "sending"
    application.attempts += 1
    db.flush()
    try:
        result = sender_for(account).send(message)
    except SendError as exc:
        application.status = "failed"
        application.last_error = str(exc)
        if not exc.retryable:
            application.attempts = MAX_ATTEMPTS
        log_event(db, application, "send_failed", error=str(exc), retryable=exc.retryable, attempt=application.attempts)
        db.flush()
        raise ApplicationError(f"Sending failed: {exc}") from exc
    application.status = "sent"
    application.sent_at = utcnow()
    application.sending_method = result.provider
    application.provider_message_id = result.message_id
    application.email_account_id = account.id
    application.last_error = None
    application.follow_up_date = (utcnow() + timedelta(days=7)).date()
    if application.match:
        application.match.status = "applied"
    log_event(db, application, "sent", provider=result.provider, to=application.recipient_email)
    db.flush()
    return application
