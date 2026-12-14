"""Job sources, companies, offers, matches and HR contacts."""

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin, utcnow


class JobSource(TimestampMixin, Base):
    __tablename__ = "job_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(30))  # api | rss | ats | manual | demo
    base_url: Mapped[str] = mapped_column(String(300), default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    attribution: Mapped[str] = mapped_column(String(300), default="")
    terms_url: Mapped[str] = mapped_column(String(300), default="")
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[str] = mapped_column(String(300), default="")

    jobs = relationship("JobOffer", back_populates="source")


class Company(TimestampMixin, Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    website: Mapped[str | None] = mapped_column(String(300), nullable=True)
    domain: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    industry: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    headquarters: Mapped[str | None] = mapped_column(String(200), nullable=True)
    size: Mapped[str | None] = mapped_column(String(60), nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    info_source_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    researched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    jobs = relationship("JobOffer", back_populates="company")
    contacts = relationship("HRContact", back_populates="company", cascade="all, delete-orphan")


class JobOffer(TimestampMixin, Base):
    __tablename__ = "job_offers"
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_job_source_external"),
        Index("ix_job_published", "published_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("job_sources.id"), index=True)
    owner_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )  # set for manual imports → private to that user
    external_id: Mapped[str] = mapped_column(String(300))
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    company_id: Mapped[int | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )
    company_name: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    description_summary: Mapped[str] = mapped_column(Text, default="")
    location_raw: Mapped[str] = mapped_column(String(300), default="")
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    work_arrangement: Mapped[str] = mapped_column(String(20), default="unknown")  # onsite|hybrid|remote|unknown
    remote_scope: Mapped[str] = mapped_column(String(20), default="unknown")  # worldwide|region|country|onsite|unknown
    eligible_regions: Mapped[list] = mapped_column(JSON, default=list)
    eligibility_notes: Mapped[str] = mapped_column(Text, default="")
    timezone_requirement: Mapped[str | None] = mapped_column(String(120), nullable=True)
    employment_type: Mapped[str] = mapped_column(String(30), default="unknown")
    seniority: Mapped[str] = mapped_column(String(30), default="unknown")
    language: Mapped[str] = mapped_column(String(5), default="en")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    salary: Mapped[str | None] = mapped_column(String(120), nullable=True)
    url: Mapped[str] = mapped_column(String(800))
    apply_url: Mapped[str | None] = mapped_column(String(800), nullable=True)
    application_method: Mapped[str] = mapped_column(String(30), default="other")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    analysis: Mapped[dict] = mapped_column(JSON, default=dict)  # extracted requirements
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    source = relationship("JobSource", back_populates="jobs")
    company = relationship("Company", back_populates="jobs")
    matches = relationship("JobMatch", back_populates="job", cascade="all, delete-orphan")


class JobMatch(TimestampMixin, Base):
    __tablename__ = "job_matches"
    __table_args__ = (UniqueConstraint("user_id", "job_id", name="uq_match_user_job"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("job_offers.id", ondelete="CASCADE"), index=True)
    score: Mapped[float] = mapped_column(Float, index=True)
    category: Mapped[str] = mapped_column(String(20))  # excellent|good|potential|low
    breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    matching_skills: Mapped[list] = mapped_column(JSON, default=list)
    missing_skills: Mapped[list] = mapped_column(JSON, default=list)
    relevant_experience: Mapped[list] = mapped_column(JSON, default=list)
    weaknesses: Mapped[list] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text, default="")
    recommendation: Mapped[str] = mapped_column(Text, default="")
    eligible: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="new")  # new|saved|dismissed|applied
    notes: Mapped[str] = mapped_column(Text, default="")
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    profile_version: Mapped[int] = mapped_column(Integer, default=0)

    user = relationship("User", back_populates="matches")
    job = relationship("JobOffer", back_populates="matches")


class HRContact(TimestampMixin, Base):
    """A publicly published recruitment contact, always with provenance."""

    __tablename__ = "hr_contacts"
    __table_args__ = (UniqueConstraint("company_id", "email", name="uq_contact_company_email"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(255))
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    contact_type: Mapped[str] = mapped_column(String(30))  # hr|recruitment|careers|recruiter|general
    source_url: Mapped[str] = mapped_column(String(800))
    verification_status: Mapped[str] = mapped_column(
        String(30)
    )  # verified_official|published_in_offer|domain_mismatch|unverified
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    language_hint: Mapped[str | None] = mapped_column(String(5), nullable=True)
    opted_out: Mapped[bool] = mapped_column(Boolean, default=False)

    company = relationship("Company", back_populates="contacts")
