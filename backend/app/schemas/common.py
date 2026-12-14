"""Pydantic schemas for the REST API."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Auth -------------------------------------------------------------------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=200)

    @field_validator("password")
    @classmethod
    def strong(cls, v: str) -> str:
        if v.isdigit() or v.isalpha():
            raise ValueError("Password must contain letters and numbers")
        return v


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(ORM):
    id: int
    email: str
    full_name: str
    created_at: datetime


# --- Profile ----------------------------------------------------------------
class SkillOut(ORM):
    name: str
    category: str
    source: str


class ProfileOut(ORM):
    full_name: str
    email: str
    phone: str
    location: str
    headline: str
    summary: str
    links: list[str]
    education: list[dict[str, Any]]
    experience: list[dict[str, Any]]
    projects: list[dict[str, Any]]
    certifications: list[dict[str, Any]]
    languages: list[dict[str, Any]]
    interests: list[str]
    years_experience: float
    education_level: int
    is_student: bool
    reviewed: bool
    extraction_method: str
    skills: list[SkillOut]
    updated_at: datetime


class ProfileIn(BaseModel):
    full_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    location: str | None = Field(default=None, max_length=200)
    headline: str | None = Field(default=None, max_length=300)
    summary: str | None = Field(default=None, max_length=5000)
    links: list[str] | None = None
    education: list[dict[str, Any]] | None = None
    experience: list[dict[str, Any]] | None = None
    projects: list[dict[str, Any]] | None = None
    certifications: list[dict[str, Any]] | None = None
    languages: list[dict[str, Any]] | None = None
    interests: list[str] | None = None
    years_experience: float | None = Field(default=None, ge=0, le=60)
    education_level: int | None = Field(default=None, ge=0, le=10)
    is_student: bool | None = None
    skills: list[str] | None = None
    reviewed: bool | None = None


class CVOut(ORM):
    id: int
    original_filename: str
    size_bytes: int
    content_type: str
    language: str | None
    is_primary: bool
    created_at: datetime


class PreferencesIO(ORM):
    keywords: list[str] = []
    fields: list[str] = []
    seniority_levels: list[str] = []
    employment_types: list[str] = []
    work_arrangements: list[str] = []
    candidate_country: str = "Morocco"
    include_local: bool = True
    local_cities: list[str] = []
    include_worldwide_remote: bool = True
    include_freelance: bool = False
    preferred_countries: list[str] = []
    excluded_countries: list[str] = []
    excluded_keywords: list[str] = []
    excluded_companies: list[str] = []
    application_languages: list[Literal["fr", "en", "ar"]] = ["fr", "en"]
    max_job_age_days: int = Field(default=30, ge=1, le=365)
    enabled_sources: list[str] = []
    matching_weights: dict[str, float] = {}

    @field_validator("matching_weights")
    @classmethod
    def weights_ok(cls, v: dict[str, float]) -> dict[str, float]:
        allowed = {"skills", "experience", "education", "title", "location", "languages"}
        if set(v) - allowed:
            raise ValueError(f"Unknown weight keys: {set(v) - allowed}")
        if any(x < 0 or x > 100 for x in v.values()):
            raise ValueError("Weights must be between 0 and 100")
        return v


# --- Jobs -------------------------------------------------------------------
class ContactOut(ORM):
    id: int
    email: str
    name: str | None
    contact_type: str
    source_url: str
    verification_status: str
    retrieved_at: datetime
    opted_out: bool


class CompanyOut(ORM):
    id: int
    name: str
    website: str | None
    domain: str | None
    industry: str | None
    description: str | None
    summary: str | None
    headquarters: str | None
    size: str | None
    linkedin_url: str | None
    logo_url: str | None
    info_source_url: str | None
    researched_at: datetime | None
    contacts: list[ContactOut] = []


class MatchOut(ORM):
    id: int
    score: float
    category: str
    breakdown: dict[str, Any]
    matching_skills: list[str]
    missing_skills: list[str]
    relevant_experience: list[str]
    weaknesses: list[str]
    explanation: str
    recommendation: str
    eligible: bool
    status: str
    notes: str


class JobSummaryOut(ORM):
    id: int
    title: str
    company_name: str
    company_id: int | None
    location_raw: str
    city: str | None
    country: str | None
    work_arrangement: str
    remote_scope: str
    employment_type: str
    seniority: str
    language: str
    salary: str | None
    url: str
    apply_url: str | None
    application_method: str
    published_at: datetime | None
    discovered_at: datetime
    source_name: str = ""
    source_attribution: str = ""
    match: MatchOut | None = None
    application_status: str | None = None
    hr_email: str | None = None


class JobDetailOut(JobSummaryOut):
    description: str
    description_summary: str
    eligible_regions: list[str]
    eligibility_notes: str
    timezone_requirement: str | None
    tags: list[str]
    analysis: dict[str, Any]
    company: CompanyOut | None = None


class JobPage(BaseModel):
    items: list[JobSummaryOut]
    total: int
    page: int
    page_size: int


class MatchUpdateIn(BaseModel):
    status: Literal["new", "saved", "dismissed", "applied"] | None = None
    notes: str | None = Field(default=None, max_length=5000)


class ManualJobIn(BaseModel):
    url: str | None = Field(default=None, max_length=800)
    title: str | None = Field(default=None, max_length=300)
    company: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=50000)

    @field_validator("url")
    @classmethod
    def http_only(cls, v: str | None) -> str | None:
        if v and not v.startswith(("http://", "https://")):
            raise ValueError("URL must start with http:// or https://")
        return v


class SourceOut(ORM):
    key: str
    name: str
    kind: str
    enabled: bool
    attribution: str
    terms_url: str
    last_run_at: datetime | None
    last_status: str


# --- Applications -----------------------------------------------------------
class DraftOut(ORM):
    id: int
    version: int
    subject: str
    body: str
    language: str
    generator: str
    created_at: datetime


class EventOut(ORM):
    event_type: str
    detail: dict[str, Any]
    created_at: datetime


class ApplicationOut(ORM):
    id: int
    job_id: int
    job_title: str = ""
    company_name: str = ""
    job_url: str = ""
    match_score: float | None = None
    status: str
    method: str
    recipient_email: str | None
    contact_verification: str | None = None
    contact_source_url: str | None = None
    language: str
    has_cover_letter: bool = False
    has_tailored_cv: bool = False
    cv_filename: str | None = None
    approved_at: datetime | None
    approved_by: str | None
    sent_at: datetime | None
    sending_method: str | None
    attempts: int
    last_error: str | None
    follow_up_date: date | None
    response_received: str
    interview_status: str
    final_result: str
    notes: str
    created_at: datetime
    draft: DraftOut | None = None
    drafts: list[DraftOut] = []
    events: list[EventOut] = []


class PrepareIn(BaseModel):
    job_id: int
    language: Literal["fr", "en", "ar"] | None = None


class RegenerateIn(BaseModel):
    language: Literal["fr", "en", "ar"] | None = None


class DraftIn(BaseModel):
    subject: str = Field(min_length=3, max_length=300)
    body: str = Field(min_length=20, max_length=20000)


class ApproveIn(BaseModel):
    recipient_email: EmailStr | None = None
    send_now: bool = False


class TrackingIn(BaseModel):
    follow_up_date: date | None = None
    response_received: Literal["no", "yes"] | None = None
    interview_status: str | None = Field(default=None, max_length=40)
    final_result: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=5000)


# --- Settings ---------------------------------------------------------------
class AutomationOut(ORM):
    send_mode: str
    auto_send_consent_at: datetime | None
    auto_send_min_score: int
    auto_send_require_verified_contact: bool
    daily_send_limit: int
    company_cooldown_days: int
    sending_paused: bool
    generate_cover_letters: bool
    tailor_cv: bool
    auto_prepare_min_score: int
    discovery_enabled: bool
    notification_min_score: int
    notification_frequency: str
    notification_channels: list[str]
    max_daily_notifications: int
    notification_categories: list[str]
    notification_email: str | None
    telegram_chat_id: str | None
    discord_configured: bool = False
    data_retention_days: int
    excel_auto_sync: bool


class AutomationIn(BaseModel):
    send_mode: Literal["draft", "approval", "auto"] | None = None
    confirm_auto_send: bool = False
    auto_send_min_score: int | None = Field(default=None, ge=55, le=100)
    auto_send_require_verified_contact: bool | None = None
    daily_send_limit: int | None = Field(default=None, ge=1, le=50)
    company_cooldown_days: int | None = Field(default=None, ge=7, le=365)
    sending_paused: bool | None = None
    generate_cover_letters: bool | None = None
    tailor_cv: bool | None = None
    auto_prepare_min_score: int | None = Field(default=None, ge=0, le=100)
    discovery_enabled: bool | None = None
    notification_min_score: int | None = Field(default=None, ge=0, le=100)
    notification_frequency: Literal["immediate", "daily"] | None = None
    notification_channels: list[Literal["in_app", "email", "telegram", "discord"]] | None = None
    max_daily_notifications: int | None = Field(default=None, ge=1, le=200)
    notification_categories: list[str] | None = None
    notification_email: EmailStr | None = None
    telegram_chat_id: str | None = Field(default=None, max_length=80)
    discord_webhook_url: str | None = Field(default=None, max_length=300)
    data_retention_days: int | None = Field(default=None, ge=30, le=3650)
    excel_auto_sync: bool | None = None


class LLMSettingsIO(BaseModel):
    provider: Literal["heuristic", "anthropic", "openai_compatible"] = "heuristic"
    model: str | None = Field(default=None, max_length=120)
    base_url: str | None = Field(default=None, max_length=300)
    api_key: str | None = Field(default=None, max_length=500)  # write-only
    api_key_set: bool = False


class EmailAccountOut(ORM):
    id: int
    provider: str
    email_address: str
    display_name: str
    smtp_host: str | None
    smtp_port: int | None
    is_default: bool
    status: str
    created_at: datetime


class SMTPAccountIn(BaseModel):
    email_address: EmailStr
    display_name: str = ""
    smtp_host: str = Field(min_length=3, max_length=200)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str = Field(default="", max_length=255)  # empty → the e-mail address
    smtp_password: str = Field(min_length=1, max_length=500)
    smtp_use_tls: bool = True


class NotificationOut(ORM):
    id: int
    kind: str
    channel: str
    title: str
    body: str
    payload: dict[str, Any]
    status: str
    error: str | None
    read_at: datetime | None
    created_at: datetime
    job_id: int | None
    application_id: int | None
