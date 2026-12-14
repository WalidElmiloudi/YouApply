"""Candidate profile, CV upload and job preferences."""

import time

from fastapi import APIRouter, BackgroundTasks, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.config import settings
from app.core.deps import DB, CurrentUser
from app.models import CVDocument
from app.schemas.common import CVOut, PreferencesIO, ProfileIn, ProfileOut
from app.services import github_import
from app.services.cv_parser.extraction import CVFileError
from app.services.cv_parser.pipeline import process_cv_text
from app.services.llm.factory import provider_for_user
from app.services.profile_service import apply_parsed_cv, ensure_user_defaults, process_uploaded_cv, set_skills

router = APIRouter(tags=["profile"])


def _rematch(user_id: int) -> None:
    from app.core.database import SessionLocal
    from app.models import User
    from app.services.job_matching.service import match_jobs_for_user

    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user:
            match_jobs_for_user(db, user, rematch=True)


@router.get("/profile", response_model=ProfileOut)
def get_profile(user: CurrentUser, db: DB):
    ensure_user_defaults(db, user)
    db.commit()
    db.refresh(user)
    return user.profile


@router.put("/profile", response_model=ProfileOut)
def update_profile(payload: ProfileIn, user: CurrentUser, db: DB, background: BackgroundTasks):
    ensure_user_defaults(db, user)
    db.refresh(user)
    profile = user.profile
    data = payload.model_dump(exclude_unset=True)
    skills = data.pop("skills", None)
    for key, value in data.items():
        setattr(profile, key, value)
    if skills is not None:
        set_skills(db, profile, skills)
    db.commit()
    db.refresh(profile)
    background.add_task(_rematch, user.id)
    return profile


@router.post("/profile/cv", response_model=ProfileOut, status_code=201)
async def upload_cv(file: UploadFile, user: CurrentUser, db: DB, background: BackgroundTasks):
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Max file size is {settings.max_upload_mb} MB")
    try:
        profile = process_uploaded_cv(db, user, file.filename or "cv", data)
    except CVFileError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    db.commit()
    db.refresh(profile)
    background.add_task(_rematch, user.id)
    return profile


@router.post("/profile/reparse", response_model=ProfileOut)
def reparse_cv(user: CurrentUser, db: DB):
    """Re-run extraction on the primary CV (e.g. after configuring an LLM provider)."""
    cv = db.scalar(select(CVDocument).where(CVDocument.user_id == user.id, CVDocument.is_primary.is_(True)))
    if cv is None:
        raise HTTPException(404, "Upload a CV first")
    parsed, method = process_cv_text(cv.extracted_text, provider_for_user(user.automation))
    profile = apply_parsed_cv(db, user.profile, parsed, method, cv)
    db.commit()
    db.refresh(profile)
    return profile


@router.get("/profile/cvs", response_model=list[CVOut])
def list_cvs(user: CurrentUser, db: DB):
    return list(
        db.scalars(select(CVDocument).where(CVDocument.user_id == user.id).order_by(CVDocument.created_at.desc()))
    )


@router.get("/profile/cvs/{cv_id}/download")
def download_cv(cv_id: int, user: CurrentUser, db: DB):
    cv = db.get(CVDocument, cv_id)
    if cv is None or cv.user_id != user.id:
        raise HTTPException(404, "CV not found")
    return FileResponse(cv.stored_path, media_type=cv.content_type, filename=cv.original_filename)


@router.post("/profile/cvs/{cv_id}/primary", response_model=CVOut)
def make_primary(cv_id: int, user: CurrentUser, db: DB):
    cv = db.get(CVDocument, cv_id)
    if cv is None or cv.user_id != user.id:
        raise HTTPException(404, "CV not found")
    for doc in user.cv_documents:
        doc.is_primary = doc.id == cv.id
    db.commit()
    return cv


@router.get("/preferences", response_model=PreferencesIO)
def get_preferences(user: CurrentUser, db: DB):
    ensure_user_defaults(db, user)
    db.commit()
    db.refresh(user)
    return user.preferences


@router.put("/preferences", response_model=PreferencesIO)
def update_preferences(payload: PreferencesIO, user: CurrentUser, db: DB, background: BackgroundTasks):
    ensure_user_defaults(db, user)
    db.refresh(user)
    for key, value in payload.model_dump().items():
        setattr(user.preferences, key, value)
    db.commit()
    background.add_task(_rematch, user.id)
    return user.preferences


# --- GitHub projects ---------------------------------------------------------------------------
_GITHUB_CACHE: dict[tuple[int, str], tuple[float, list]] = {}
_GITHUB_TTL = 1800  # seconds a preview is reused for the import (GitHub's anonymous limit is 60 requests/h)


class GitHubPreviewIn(BaseModel):
    username: str = Field(min_length=1, max_length=39)


class GitHubImportIn(GitHubPreviewIn):
    repositories: list[str] = Field(min_length=1, max_length=30)
    add_skills: bool = True
    confirm_owner: bool = False


def _github_candidates(user_id: int, username: str, profile) -> list:
    key = (user_id, username.lower())
    cached = _GITHUB_CACHE.get(key)
    if cached and time.monotonic() - cached[0] < _GITHUB_TTL:
        candidates = cached[1]
    else:
        candidates = github_import.fetch_repositories(username, profile)
        _GITHUB_CACHE[key] = (time.monotonic(), candidates)
    github_import.mark_existing(candidates, profile.projects or [])
    return candidates


@router.get("/profile/github")
def github_suggestion(user: CurrentUser, db: DB) -> dict:
    """GitHub username found in the profile links (from the CV), if any."""
    ensure_user_defaults(db, user)
    return {"username": github_import.github_username_from_links(user.profile.links or [])}


@router.post("/profile/github/preview")
def github_preview(payload: GitHubPreviewIn, user: CurrentUser, db: DB) -> dict:
    ensure_user_defaults(db, user)
    try:
        candidates = _github_candidates(user.id, payload.username, user.profile)
    except github_import.GitHubError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    linked = github_import.github_username_from_links(user.profile.links or [])
    return {
        "username": payload.username,
        "matches_cv_link": bool(linked and linked.lower() == payload.username.lower()),
        "repositories": [c.as_dict() for c in candidates],
    }


@router.post("/profile/github/import", response_model=ProfileOut)
def github_import_projects(payload: GitHubImportIn, user: CurrentUser, db: DB, background: BackgroundTasks):
    if not payload.confirm_owner:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Confirm that this GitHub account is yours before importing"
        )
    ensure_user_defaults(db, user)
    try:
        candidates = _github_candidates(user.id, payload.username, user.profile)
    except github_import.GitHubError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    github_import.import_repositories(db, user.profile, candidates, payload.repositories, payload.add_skills)
    db.commit()
    db.refresh(user.profile)
    background.add_task(_rematch, user.id)
    return user.profile
