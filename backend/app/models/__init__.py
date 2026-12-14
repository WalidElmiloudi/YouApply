"""ORM models. Importing this package registers every table on Base.metadata."""

from app.models.application import (
    APPLICATION_STATUSES,
    Application,
    ApplicationEvent,
    EmailAccount,
    EmailDraft,
    ExcelSyncState,
    Notification,
)
from app.models.job import Company, HRContact, JobMatch, JobOffer, JobSource
from app.models.profile import CandidateProfile, CandidateSkill, CVDocument
from app.models.user import DEFAULT_WEIGHTS, AutomationSettings, JobPreference, User

__all__ = [
    "APPLICATION_STATUSES",
    "DEFAULT_WEIGHTS",
    "Application",
    "ApplicationEvent",
    "AutomationSettings",
    "CVDocument",
    "CandidateProfile",
    "CandidateSkill",
    "Company",
    "EmailAccount",
    "EmailDraft",
    "ExcelSyncState",
    "HRContact",
    "JobMatch",
    "JobOffer",
    "JobPreference",
    "JobSource",
    "Notification",
    "User",
]
