"""Contacts, notifications, exports, dashboard statistics and privacy endpoints."""

import io
import json
import shutil
from datetime import timedelta

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import utcnow
from app.core.deps import DB, CurrentUser
from app.models import Application, Company, HRContact, JobMatch, JobOffer, Notification
from app.schemas.common import CompanyOut, ContactOut, NotificationOut
from app.services.excel_export.workbook import export_csv, sync_workbook, workbook_path

router = APIRouter(tags=["misc"])


# --- Contacts -----------------------------------------------------------------
@router.get("/companies", response_model=list[CompanyOut])
def companies(user: CurrentUser, db: DB, with_contacts_only: bool = False):
    """Companies behind the jobs matched for you, with public HR contacts and provenance."""
    ids = select(JobOffer.company_id).join(JobMatch, JobMatch.job_id == JobOffer.id).where(JobMatch.user_id == user.id)
    query = select(Company).where(Company.id.in_(ids)).order_by(Company.name)
    result = list(db.scalars(query))
    if with_contacts_only:
        result = [c for c in result if c.contacts]
    return result


class ContactUpdate(BaseModel):
    opted_out: bool


@router.patch("/contacts/{contact_id}", response_model=ContactOut)
def update_contact(contact_id: int, payload: ContactUpdate, user: CurrentUser, db: DB):
    contact = db.get(HRContact, contact_id)
    ids = select(JobOffer.company_id).join(JobMatch, JobMatch.job_id == JobOffer.id).where(JobMatch.user_id == user.id)
    if contact is None or contact.company_id not in set(db.scalars(ids)):
        raise HTTPException(404, "Contact not found")
    contact.opted_out = payload.opted_out
    db.commit()
    return contact


# --- Notifications ------------------------------------------------------------
@router.get("/notifications", response_model=list[NotificationOut])
def notifications(user: CurrentUser, db: DB, unread_only: bool = False, limit: int = 50):
    query = select(Notification).where(Notification.user_id == user.id, Notification.channel == "in_app")
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    return list(db.scalars(query.order_by(Notification.created_at.desc()).limit(min(limit, 200))))


@router.get("/notifications/unread-count")
def unread_count(user: CurrentUser, db: DB) -> dict:
    count = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.user_id == user.id, Notification.channel == "in_app", Notification.read_at.is_(None)
        )
    )
    return {"count": count or 0}


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_read(notification_id: int, user: CurrentUser, db: DB):
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:
        raise HTTPException(404, "Notification not found")
    n.read_at = n.read_at or utcnow()
    db.commit()
    return n


@router.post("/notifications/read-all")
def mark_all_read(user: CurrentUser, db: DB) -> dict:
    count = 0
    for n in db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))):
        n.read_at = utcnow()
        count += 1
    db.commit()
    return {"updated": count}


@router.post("/notifications/test")
def test_notification(user: CurrentUser, db: DB) -> dict:
    from app.services.notifications.service import _deliver

    created = _deliver(db, user, "test", "Test notification", "Your notification channels work.", {})
    db.commit()
    return {"results": [{"channel": n.channel, "status": n.status, "error": n.error} for n in created]}


# --- Exports ------------------------------------------------------------------
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.post("/exports/excel/sync")
def excel_sync(user: CurrentUser, db: DB) -> dict:
    path = sync_workbook(db, user)
    db.commit()
    return {"path": path.name, "synced_at": utcnow().isoformat()}


@router.get("/exports/excel")
def excel_download(user: CurrentUser, db: DB):
    path = sync_workbook(db, user)
    db.commit()
    return FileResponse(path, media_type=XLSX, filename=path.name)


@router.post("/exports/excel/upload")
async def excel_upload(user: CurrentUser, db: DB, file: UploadFile):
    """Upload an edited copy of the workbook: manual edits are imported, then it is regenerated."""
    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024 or not data.startswith(b"PK"):
        raise HTTPException(422, "Upload the .xlsx workbook exported by AI Job Hunter")
    path = workbook_path(user.id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    sync_workbook(db, user)
    db.commit()
    from app.models import ExcelSyncState

    state = db.scalar(select(ExcelSyncState).where(ExcelSyncState.user_id == user.id))
    return {"imported_edits": state.last_imported_edits if state else 0}


@router.get("/exports/csv")
def csv_download(user: CurrentUser, db: DB, sheet: str = "jobs"):
    if sheet not in ("jobs", "applications"):
        raise HTTPException(422, "sheet must be 'jobs' or 'applications'")
    content = export_csv(db, user, sheet)
    return StreamingResponse(
        io.BytesIO(content.encode("utf-8-sig")),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="ai_job_hunter_{sheet}.csv"'},
    )


# --- Dashboard ----------------------------------------------------------------
@router.get("/dashboard/stats")
def dashboard(user: CurrentUser, db: DB) -> dict:
    def count(query) -> int:
        return db.scalar(select(func.count()).select_from(query.subquery())) or 0

    matches = select(JobMatch).where(JobMatch.user_id == user.id)
    apps = select(Application).where(Application.user_id == user.id)
    sent_statuses = ("sent", "applied_externally")
    sent = count(apps.where(Application.status.in_(sent_statuses)))
    responses = count(apps.where(Application.response_received == "yes"))
    interviews = count(apps.where(Application.interview_status.not_in(["none", ""])))
    offers = count(apps.where(Application.final_result.in_(["offer", "accepted", "hired"])))
    by_category = dict(
        db.execute(
            select(JobMatch.category, func.count()).where(JobMatch.user_id == user.id).group_by(JobMatch.category)
        ).all()
    )
    by_status = dict(
        db.execute(
            select(Application.status, func.count()).where(Application.user_id == user.id).group_by(Application.status)
        ).all()
    )
    week = utcnow() - timedelta(days=7)
    recent = [
        {
            "job_id": m.job_id,
            "title": m.job.title,
            "company": m.job.company_name,
            "score": m.score,
            "category": m.category,
            "work_arrangement": m.job.work_arrangement,
            "location": m.job.location_raw,
            "discovered_at": m.job.discovered_at,
        }
        for m in db.scalars(
            matches.where(JobMatch.eligible.is_(True), JobMatch.status != "dismissed")
            .order_by(JobMatch.score.desc())
            .limit(6)
        )
    ]
    timeline = []
    for days_ago in range(13, -1, -1):
        day = (utcnow() - timedelta(days=days_ago)).date()
        timeline.append({"date": day.isoformat(), "discovered": 0, "applied": 0})
    index = {t["date"]: t for t in timeline}
    for (discovered_at,) in db.execute(
        select(JobOffer.discovered_at)
        .join(JobMatch, JobMatch.job_id == JobOffer.id)
        .where(JobMatch.user_id == user.id, JobOffer.discovered_at >= utcnow() - timedelta(days=14))
    ):
        key = discovered_at.date().isoformat()
        if key in index:
            index[key]["discovered"] += 1
    for (sent_at,) in db.execute(
        select(Application.sent_at).where(Application.user_id == user.id, Application.sent_at.is_not(None))
    ):
        key = sent_at.date().isoformat()
        if key in index:
            index[key]["applied"] += 1
    return {
        "total_jobs": count(matches),
        "new_this_week": count(matches.join(JobOffer).where(JobOffer.discovered_at >= week)),
        "excellent_matches": by_category.get("excellent", 0),
        "good_matches": by_category.get("good", 0),
        "by_category": by_category,
        "awaiting_review": count(
            matches.where(JobMatch.status == "new", JobMatch.score >= 55, JobMatch.eligible.is_(True))
        ),
        "pending_approval": by_status.get("pending_approval", 0),
        "drafts": by_status.get("draft", 0),
        "applications_sent": sent,
        "responses": responses,
        "interviews": interviews,
        "offers": offers,
        "response_rate": round(responses / sent * 100, 1) if sent else 0.0,
        "interview_rate": round(interviews / sent * 100, 1) if sent else 0.0,
        "by_status": by_status,
        "top_matches": recent,
        "timeline": timeline,
        "demo_mode": settings.demo_mode,
    }


# --- Privacy ------------------------------------------------------------------
@router.get("/privacy/export")
def export_my_data(user: CurrentUser, db: DB):
    """GDPR / Law 09-08 data portability: everything stored about you, as JSON."""
    p = user.profile
    data = {
        "user": {"email": user.email, "full_name": user.full_name, "created_at": user.created_at},
        "profile": {c.name: getattr(p, c.name) for c in p.__table__.columns} if p else None,
        "skills": [s.name for s in p.skills] if p else [],
        "preferences": {c.name: getattr(user.preferences, c.name) for c in user.preferences.__table__.columns}
        if user.preferences
        else None,
        "cv_documents": [{"filename": c.original_filename, "uploaded_at": c.created_at} for c in user.cv_documents],
        "matches": [
            {"job": m.job.title, "company": m.job.company_name, "score": m.score, "status": m.status, "notes": m.notes}
            for m in user.matches
        ],
        "applications": [
            {
                "job": a.job.title,
                "company": a.job.company_name,
                "status": a.status,
                "recipient": a.recipient_email,
                "sent_at": a.sent_at,
                "drafts": [{"subject": d.subject, "body": d.body} for d in a.drafts],
            }
            for a in user.applications
        ],
        "email_accounts": [{"provider": e.provider, "email": e.email_address} for e in user.email_accounts],
        "notifications": [{"title": n.title, "created_at": n.created_at} for n in user.notifications],
    }
    payload = json.dumps(data, default=str, ensure_ascii=False, indent=2).encode("utf-8")
    return StreamingResponse(
        io.BytesIO(payload),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="my_ai_job_hunter_data.json"'},
    )


@router.delete("/privacy/account", status_code=204)
def delete_account(user: CurrentUser, db: DB) -> None:
    """Delete the account and every file stored for it (CVs, letters, workbook)."""
    user_id = user.id
    for job in db.scalars(select(JobOffer).where(JobOffer.owner_user_id == user_id)):
        db.delete(job)
    db.delete(user)
    db.commit()
    for base in (settings.uploads_dir, settings.exports_dir, settings.generated_dir):
        shutil.rmtree(base / f"user_{user_id}", ignore_errors=True)
