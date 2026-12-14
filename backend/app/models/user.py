"""User accounts and per-user settings."""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin


class User(TimestampMixin, Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    profile = relationship("CandidateProfile", back_populates="user", uselist=False, cascade="all, delete-orphan")
    preferences = relationship("JobPreference", back_populates="user", uselist=False, cascade="all, delete-orphan")
    automation = relationship("AutomationSettings", back_populates="user", uselist=False, cascade="all, delete-orphan")
    cv_documents = relationship("CVDocument", back_populates="user", cascade="all, delete-orphan")
    email_accounts = relationship("EmailAccount", back_populates="user", cascade="all, delete-orphan")
    matches = relationship("JobMatch", back_populates="user", cascade="all, delete-orphan")
    applications = relationship("Application", back_populates="user", cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="user", cascade="all, delete-orphan")


DEFAULT_WEIGHTS = {"skills": 35, "experience": 20, "education": 10, "title": 15, "location": 10, "languages": 10}


class JobPreference(TimestampMixin, Base):
    """What the user is looking for. Defaults are set in services.profile_defaults."""

    __tablename__ = "job_preferences"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True)
    keywords: Mapped[list] = mapped_column(JSON, default=list)  # search keywords
    fields: Mapped[list] = mapped_column(JSON, default=list)  # e.g. Machine Learning, Backend
    seniority_levels: Mapped[list] = mapped_column(JSON, default=list)  # internship, junior, entry
    employment_types: Mapped[list] = mapped_column(JSON, default=list)  # full_time, part_time, internship, ...
    work_arrangements: Mapped[list] = mapped_column(JSON, default=list)  # onsite, hybrid, remote
    candidate_country: Mapped[str] = mapped_column(String(80), default="Morocco")
    include_local: Mapped[bool] = mapped_column(Boolean, default=True)
    local_cities: Mapped[list] = mapped_column(JSON, default=list)  # empty = all cities
    include_worldwide_remote: Mapped[bool] = mapped_column(Boolean, default=True)
    include_freelance: Mapped[bool] = mapped_column(Boolean, default=False)
    preferred_countries: Mapped[list] = mapped_column(JSON, default=list)
    excluded_countries: Mapped[list] = mapped_column(JSON, default=list)
    excluded_keywords: Mapped[list] = mapped_column(JSON, default=list)
    excluded_companies: Mapped[list] = mapped_column(JSON, default=list)
    application_languages: Mapped[list] = mapped_column(JSON, default=list)
    max_job_age_days: Mapped[int] = mapped_column(Integer, default=30)
    enabled_sources: Mapped[list] = mapped_column(JSON, default=list)  # empty = all enabled
    matching_weights: Mapped[dict] = mapped_column(JSON, default=lambda: dict(DEFAULT_WEIGHTS))

    user = relationship("User", back_populates="preferences")


class AutomationSettings(TimestampMixin, Base):
    """Sending mode, notification rules and LLM provider for a user."""

    __tablename__ = "automation_settings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True)
    # Sending
    send_mode: Mapped[str] = mapped_column(String(20), default="approval")  # draft | approval | auto
    auto_send_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    auto_send_min_score: Mapped[int] = mapped_column(Integer, default=85)
    auto_send_require_verified_contact: Mapped[bool] = mapped_column(Boolean, default=True)
    daily_send_limit: Mapped[int] = mapped_column(Integer, default=10)
    company_cooldown_days: Mapped[int] = mapped_column(Integer, default=30)
    sending_paused: Mapped[bool] = mapped_column(Boolean, default=False)  # global opt-out switch
    generate_cover_letters: Mapped[bool] = mapped_column(Boolean, default=True)
    # Attach a one-page CV tailored to each offer (built only from profile content) instead of the original file.
    tailor_cv: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    auto_prepare_min_score: Mapped[int] = mapped_column(Integer, default=70)
    # Discovery
    discovery_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Notifications
    notification_min_score: Mapped[int] = mapped_column(Integer, default=70)
    notification_frequency: Mapped[str] = mapped_column(String(20), default="immediate")  # immediate | daily
    notification_channels: Mapped[list] = mapped_column(JSON, default=lambda: ["in_app"])
    max_daily_notifications: Mapped[int] = mapped_column(Integer, default=20)
    notification_categories: Mapped[list] = mapped_column(JSON, default=list)
    notification_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    discord_webhook_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    # LLM provider
    llm_provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    llm_base_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    llm_api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Privacy
    data_retention_days: Mapped[int] = mapped_column(Integer, default=365)
    excel_auto_sync: Mapped[bool] = mapped_column(Boolean, default=True)
    last_digest_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="automation")
