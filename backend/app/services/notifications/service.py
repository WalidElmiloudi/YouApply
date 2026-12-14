"""Create and deliver notifications for new matches, digests and approval requests."""

import logging
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import utcnow
from app.models import JobMatch, Notification, User
from app.services.contact_discovery.service import best_contact
from app.services.notifications import channels

logger = logging.getLogger(__name__)
ARRANGEMENT = {"onsite": "On-site", "hybrid": "Hybrid", "remote": "Remote", "unknown": "Not specified"}


def match_payload(match: JobMatch) -> dict:
    job = match.job
    contact = best_contact(job.company, job)
    return {
        "job_id": job.id,
        "title": job.title,
        "company": job.company_name,
        "location": job.location_raw or job.city or "",
        "work_arrangement": ARRANGEMENT.get(job.work_arrangement),
        "score": match.score,
        "category": match.category,
        "explanation": match.explanation,
        "url": job.apply_url or job.url,
        "hr_email": contact.email if contact else "Not found",
        "discovered_at": job.discovered_at.isoformat() if job.discovered_at else None,
        "dashboard_url": f"{settings.frontend_url}/jobs/{job.id}",
    }


def format_match_text(p: dict) -> str:
    return (
        f"{p['title']} — {p['company']}\n📍 {p['location']} · {p['work_arrangement']}\n"
        f"⭐ Score {p['score']:.0f}/100 ({p['category']})\n{p['explanation']}\n"
        f"🔗 {p['url']}\n✉️ HR: {p['hr_email']}\n🗓 Discovered {str(p['discovered_at'])[:10]}"
    )


def _sent_today(db: Session, user_id: int) -> int:
    start = datetime.combine(date.today(), datetime.min.time()).replace(tzinfo=utcnow().tzinfo)
    return (
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.user_id == user_id,
                Notification.created_at >= start,
                Notification.kind.in_(["new_match", "digest"]),
                Notification.channel == "in_app",
            )
        )
        or 0
    )


def _deliver(
    db: Session,
    user: User,
    kind: str,
    title: str,
    text: str,
    payload: dict,
    job_id: int | None = None,
    application_id: int | None = None,
) -> list[Notification]:
    a = user.automation
    created = []
    for channel in (a.notification_channels if a else ["in_app"]) or ["in_app"]:
        n = Notification(
            user_id=user.id,
            job_id=job_id,
            application_id=application_id,
            kind=kind,
            channel=channel,
            title=title[:300],
            body=text,
            payload=payload,
        )
        if channel == "in_app":
            n.status, n.sent_at = "sent", utcnow()
        else:
            if channel == "email":
                error = channels.send_email_notification(db, user, f"[AI Job Hunter] {title}", text)
            elif channel == "telegram":
                error = channels.send_telegram(a.telegram_chat_id if a else None, f"{title}\n\n{text}")
            elif channel == "discord":
                error = channels.send_discord(a.discord_webhook_encrypted if a else None, f"**{title}**\n{text}")
            else:
                error = f"Unknown channel {channel}"
            n.status, n.error = ("failed", error) if error else ("sent", None)
            n.sent_at = None if error else utcnow()
        db.add(n)
        created.append(n)
    db.flush()
    return created


def eligible_for_notification(user: User, match: JobMatch) -> bool:
    a = user.automation
    if match.score < (a.notification_min_score if a else 70) or not match.eligible or match.notified_at:
        return False
    categories = (a.notification_categories if a else []) or []
    if categories:
        job = match.job
        hay = f"{job.title} {' '.join(job.tags or [])} {job.employment_type}".lower()
        return any(c.lower() in hay for c in categories)
    return True


def notify_new_matches(db: Session, user: User, matches: list[JobMatch]) -> int:
    a = user.automation
    if a and a.notification_frequency == "daily":
        return 0  # handled by send_digest
    sent = 0
    remaining = (a.max_daily_notifications if a else 20) - _sent_today(db, user.id)
    for match in sorted(matches, key=lambda m: -m.score):
        if remaining <= 0:
            break
        if not eligible_for_notification(user, match):
            continue
        payload = match_payload(match)
        _deliver(
            db,
            user,
            "new_match",
            f"New {match.category} match: {payload['title']}",
            format_match_text(payload),
            payload,
            job_id=match.job_id,
        )
        match.notified_at = utcnow()
        sent += 1
        remaining -= 1
    db.flush()
    return sent


def send_digest(db: Session, user: User) -> int:
    a = user.automation
    since = a.last_digest_at if a and a.last_digest_at else utcnow() - timedelta(days=1)
    matches = [
        m
        for m in db.scalars(
            select(JobMatch).where(
                JobMatch.user_id == user.id, JobMatch.notified_at.is_(None), JobMatch.created_at >= since
            )
        )
        if eligible_for_notification(user, m)
    ]
    matches = sorted(matches, key=lambda m: -m.score)[: (a.max_daily_notifications if a else 20)]
    if a:
        a.last_digest_at = utcnow()
    if not matches:
        db.flush()
        return 0
    payloads = [match_payload(m) for m in matches]
    text = "\n\n".join(format_match_text(p) for p in payloads)
    _deliver(db, user, "digest", f"Daily digest: {len(matches)} new matching job(s)", text, {"jobs": payloads})
    for m in matches:
        m.notified_at = utcnow()
    db.flush()
    return len(matches)


def notify_approval_needed(db: Session, user: User, application) -> None:
    job = application.job
    text = (
        f"A draft application for {job.title} at {job.company_name} is ready for your review.\n"
        f"Recipient: {application.recipient_email or 'Not found (apply via the job page)'}\n"
        f"Review it: {settings.frontend_url}/applications?id={application.id}"
    )
    db.add(
        Notification(
            user_id=user.id,
            job_id=job.id,
            application_id=application.id,
            kind="approval",
            channel="in_app",
            title=f"Approval needed: {job.title}",
            body=text,
            status="sent",
            sent_at=utcnow(),
            payload={"application_id": application.id},
        )
    )
    db.flush()
