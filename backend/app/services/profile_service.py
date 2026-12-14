"""Candidate profile, CV storage and preference defaults."""

import hashlib
import secrets
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    DEFAULT_WEIGHTS,
    AutomationSettings,
    CandidateProfile,
    CandidateSkill,
    CVDocument,
    JobPreference,
    User,
)
from app.services.cv_parser.extraction import CVFileError, extract_text
from app.services.cv_parser.pipeline import process_cv_text
from app.services.cv_parser.rules import ParsedCV
from app.services.job_matching.skills import canonical_name, category_of
from app.services.llm.factory import provider_for_user
from app.services.text_utils import detect_language

DEFAULT_PREFERENCES = {
    "keywords": ["python", "machine learning", "data science", "backend", "full stack", "ai", "deep learning"],
    "fields": [
        "Artificial Intelligence",
        "Machine Learning",
        "Deep Learning",
        "Data Science",
        "Python Development",
        "Backend Development",
        "Full-Stack Development",
    ],
    "seniority_levels": ["internship", "junior", "entry"],
    "employment_types": ["full_time", "part_time", "internship", "contract"],
    "work_arrangements": ["onsite", "hybrid", "remote"],
    "candidate_country": "Morocco",
    "include_local": True,
    "local_cities": [],
    "include_worldwide_remote": True,
    "include_freelance": False,
    "application_languages": ["fr", "en"],
    "max_job_age_days": 30,
}


def ensure_user_defaults(db: Session, user: User) -> None:
    """Create preferences, automation settings and an empty profile for a new user."""
    # Assign through the relationships so the in-memory user is up to date and repeated calls are no-ops.
    if user.preferences is None:
        user.preferences = JobPreference(matching_weights=dict(DEFAULT_WEIGHTS), **DEFAULT_PREFERENCES)
    if user.automation is None:
        user.automation = AutomationSettings(notification_channels=["in_app"])
    if user.profile is None:
        user.profile = CandidateProfile(full_name=user.full_name, email=user.email)
    db.flush()


def store_cv(db: Session, user: User, filename: str, data: bytes) -> CVDocument:
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise CVFileError(f"File too large (max {settings.max_upload_mb} MB)")
    kind, text = extract_text(filename, data)
    user_dir = settings.uploads_dir / f"user_{user.id}"
    user_dir.mkdir(parents=True, exist_ok=True)
    stored = user_dir / f"{secrets.token_hex(16)}.{kind}"
    stored.write_bytes(data)
    safe_name = Path(filename).name[:200]
    for doc in user.cv_documents:
        doc.is_primary = False
    doc = CVDocument(
        user_id=user.id,
        original_filename=safe_name,
        stored_path=str(stored),
        content_type="application/pdf"
        if kind == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        extracted_text=text,
        language=detect_language(text),
        is_primary=True,
    )
    db.add(doc)
    db.flush()
    return doc


def apply_parsed_cv(
    db: Session, profile: CandidateProfile, parsed: ParsedCV, method: str, cv: CVDocument | None
) -> CandidateProfile:
    """Replace CV-derived fields; user-added skills are kept."""
    profile.source_cv_id = cv.id if cv else profile.source_cv_id
    for field in ("full_name", "headline", "email", "phone", "location", "summary"):
        value = getattr(parsed, field)
        if value:
            setattr(profile, field, value)
    profile.links = parsed.links
    profile.education = parsed.education
    profile.experience = parsed.experience
    profile.projects = parsed.projects
    profile.certifications = parsed.certifications
    profile.languages = parsed.languages
    profile.interests = parsed.interests
    profile.years_experience = parsed.years_experience
    profile.education_level = parsed.education_level
    profile.is_student = parsed.is_student
    profile.extraction_method = method
    profile.reviewed = False
    user_skills = {s.normalized_name for s in profile.skills if s.source == "user"}
    profile.skills = [s for s in profile.skills if s.source == "user"]
    for skill in parsed.skills:
        key = skill["name"].lower()
        if key not in user_skills:
            profile.skills.append(
                CandidateSkill(name=skill["name"], normalized_name=key, category=skill["category"], source="cv")
            )
            user_skills.add(key)
    db.flush()
    return profile


def process_uploaded_cv(db: Session, user: User, filename: str, data: bytes) -> CandidateProfile:
    ensure_user_defaults(db, user)
    db.refresh(user)
    cv = store_cv(db, user, filename, data)
    parsed, method = process_cv_text(cv.extracted_text, provider_for_user(user.automation))
    return apply_parsed_cv(db, user.profile, parsed, method, cv)


def set_skills(db: Session, profile: CandidateProfile, names: list[str]) -> None:
    """Replace the skill list with the user's reviewed list (keeps origin where known)."""
    origin = {s.normalized_name: s.source for s in profile.skills}
    profile.skills = []
    db.flush()
    seen = set()
    for raw in names:
        name = canonical_name(raw)
        key = name.lower()
        if not name or key in seen:
            continue
        seen.add(key)
        profile.skills.append(
            CandidateSkill(name=name, normalized_name=key, category=category_of(name), source=origin.get(key, "user"))
        )
    db.flush()


def primary_cv(db: Session, user_id: int) -> CVDocument | None:
    return db.scalar(
        select(CVDocument)
        .where(CVDocument.user_id == user_id, CVDocument.is_primary.is_(True))
        .order_by(CVDocument.created_at.desc())
    )
