"""Application drafts, approval workflow, sending and tracking."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.core.config import settings
from app.core.deps import DB, CurrentUser
from app.models import Application, User
from app.schemas.common import (
    ApplicationOut,
    ApproveIn,
    DraftIn,
    DraftOut,
    EventOut,
    PrepareIn,
    RegenerateIn,
    TrackingIn,
)
from app.services import applications as svc
from app.services.applications import ApplicationError

from .jobs import get_visible_job

router = APIRouter(prefix="/applications", tags=["applications"])


def _get(db, user: User, application_id: int) -> Application:
    app = db.get(Application, application_id)
    if app is None or app.user_id != user.id:
        raise HTTPException(404, "Application not found")
    return app


def to_out(app: Application, full: bool = False) -> ApplicationOut:
    draft = app.drafts[-1] if app.drafts else None
    return ApplicationOut(
        id=app.id,
        job_id=app.job_id,
        job_title=app.job.title,
        company_name=app.job.company_name,
        job_url=app.job.apply_url or app.job.url,
        match_score=app.match.score if app.match else None,
        status=app.status,
        method=app.method,
        recipient_email=app.recipient_email,
        contact_verification=app.contact.verification_status if app.contact else None,
        contact_source_url=app.contact.source_url if app.contact else None,
        language=app.language,
        has_cover_letter=bool(app.cover_letter_path and Path(app.cover_letter_path).exists()),
        has_tailored_cv=bool(app.tailored_cv_path and Path(app.tailored_cv_path).exists()),
        cv_filename=app.cv_document.original_filename if app.cv_document else None,
        approved_at=app.approved_at,
        approved_by=app.approved_by,
        sent_at=app.sent_at,
        sending_method=app.sending_method,
        attempts=app.attempts,
        last_error=app.last_error,
        follow_up_date=app.follow_up_date,
        response_received=app.response_received,
        interview_status=app.interview_status,
        final_result=app.final_result,
        notes=app.notes,
        created_at=app.created_at,
        draft=DraftOut.model_validate(draft) if draft else None,
        drafts=[DraftOut.model_validate(d) for d in app.drafts] if full else [],
        events=[EventOut.model_validate(e) for e in app.events] if full else [],
    )


def _guard(fn, *args):
    try:
        return fn(*args)
    except ApplicationError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("", response_model=list[ApplicationOut])
def list_applications(user: CurrentUser, db: DB, status: str | None = None):
    query = select(Application).where(Application.user_id == user.id)
    if status:
        query = query.where(Application.status.in_(status.split(",")))
    return [to_out(a) for a in db.scalars(query.order_by(Application.updated_at.desc()))]


@router.get("/{application_id}", response_model=ApplicationOut)
def get_application(application_id: int, user: CurrentUser, db: DB):
    return to_out(_get(db, user, application_id), full=True)


@router.post("", response_model=ApplicationOut, status_code=201)
def prepare(payload: PrepareIn, user: CurrentUser, db: DB):
    job = get_visible_job(db, user, payload.job_id)
    app = _guard(svc.prepare_application, db, user, job, payload.language)
    db.commit()
    return to_out(app, full=True)


@router.post("/{application_id}/regenerate", response_model=ApplicationOut)
def regenerate(application_id: int, payload: RegenerateIn, user: CurrentUser, db: DB):
    app = _get(db, user, application_id)
    app = _guard(lambda: svc.prepare_application(db, user, app.job, payload.language or app.language, regenerate=True))
    db.commit()
    return to_out(app, full=True)


@router.put("/{application_id}/draft", response_model=ApplicationOut)
def edit_draft(application_id: int, payload: DraftIn, user: CurrentUser, db: DB):
    app = _get(db, user, application_id)
    _guard(svc.update_draft, db, app, payload.subject, payload.body)
    db.commit()
    return to_out(app, full=True)


@router.post("/{application_id}/approve", response_model=ApplicationOut)
def approve(application_id: int, payload: ApproveIn, user: CurrentUser, db: DB):
    """Explicit human approval. With send_now=true the e-mail is sent immediately."""
    app = _get(db, user, application_id)
    _guard(svc.approve, db, app, payload.recipient_email)
    db.commit()
    if payload.send_now:
        return _send(db, app)
    return to_out(app, full=True)


def _send(db, app: Application) -> ApplicationOut:
    if settings.run_tasks_inline or settings.demo_mode:
        try:
            svc.send_application(db, app)
        except ApplicationError as exc:
            db.commit()
            raise HTTPException(409, str(exc)) from exc
        db.commit()
    else:
        from app.tasks.jobs import send_application_task

        send_application_task.delay(app.id)
    return to_out(app, full=True)


@router.post("/{application_id}/send", response_model=ApplicationOut)
def send(application_id: int, user: CurrentUser, db: DB):
    app = _get(db, user, application_id)
    if app.approved_at is None:
        raise HTTPException(409, "Approve the application before sending it")
    return _send(db, app)


@router.post("/{application_id}/cancel", response_model=ApplicationOut)
def cancel(application_id: int, user: CurrentUser, db: DB):
    app = _get(db, user, application_id)
    _guard(svc.cancel, db, app)
    db.commit()
    return to_out(app, full=True)


@router.post("/{application_id}/mark-applied", response_model=ApplicationOut)
def mark_applied(application_id: int, user: CurrentUser, db: DB):
    """Record that you applied yourself through the company portal / platform."""
    app = _get(db, user, application_id)
    if app.status in ("sent", "sending"):
        raise HTTPException(409, "Already sent by e-mail")
    from app.core.database import utcnow

    app.status, app.sent_at, app.sending_method = "applied_externally", utcnow(), app.method
    if app.match:
        app.match.status = "applied"
    svc.log_event(db, app, "applied_externally")
    db.commit()
    return to_out(app, full=True)


@router.patch("/{application_id}", response_model=ApplicationOut)
def update_tracking(application_id: int, payload: TrackingIn, user: CurrentUser, db: DB):
    app = _get(db, user, application_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(app, key, value)
    svc.log_event(db, app, "tracking_updated", **{k: str(v) for k, v in payload.model_dump(exclude_unset=True).items()})
    db.commit()
    return to_out(app, full=True)


@router.get("/{application_id}/cover-letter")
def cover_letter(application_id: int, user: CurrentUser, db: DB):
    app = _get(db, user, application_id)
    if not app.cover_letter_path or not Path(app.cover_letter_path).exists():
        raise HTTPException(404, "No cover letter for this application")
    return FileResponse(app.cover_letter_path, media_type="application/pdf", filename=Path(app.cover_letter_path).name)


@router.get("/{application_id}/cv")
def tailored_cv(application_id: int, user: CurrentUser, db: DB):
    """The CV that will be attached: the tailored PDF when generated, otherwise the uploaded original."""
    app = _get(db, user, application_id)
    if app.tailored_cv_path and Path(app.tailored_cv_path).exists():
        return FileResponse(
            app.tailored_cv_path, media_type="application/pdf", filename=Path(app.tailored_cv_path).name
        )
    if app.cv_document and Path(app.cv_document.stored_path).exists():
        return FileResponse(app.cv_document.stored_path, filename=app.cv_document.original_filename)
    raise HTTPException(404, "No CV for this application")
