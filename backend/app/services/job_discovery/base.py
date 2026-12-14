"""Job source adapter contract and normalised job representation."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, ClassVar

if TYPE_CHECKING:
    from app.services.job_discovery.http import PoliteHttpClient


@dataclass
class SearchQuery:
    keywords: list[str] = field(default_factory=list)
    max_age_days: int = 30
    limit_per_source: int = 100
    include_local: bool = True
    include_remote: bool = True


@dataclass
class NormalizedJob:
    """Source-independent job representation produced by every adapter."""

    external_id: str
    title: str
    company_name: str
    url: str
    description: str = ""  # plain text
    location_raw: str = ""
    apply_url: str | None = None
    published_at: datetime | None = None
    employment_type: str | None = None
    seniority: str | None = None
    salary: str | None = None
    tags: list[str] = field(default_factory=list)
    remote_hint: bool | None = None  # source explicitly says remote / not remote
    location_restrictions: list[str] = field(default_factory=list)  # structured eligible countries/regions
    timezone_hint: str | None = None
    company_website: str | None = None
    company_logo: str | None = None
    language: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class SourceError(RuntimeError):
    """Raised when a source cannot be queried (network, robots.txt, format change...)."""


class JobSourceAdapter(ABC):
    """Base class for every job source. Subclass + register in registry.py to add a source."""

    key: ClassVar[str]
    name: ClassVar[str]
    kind: ClassVar[str] = "api"  # api | rss | ats | manual | demo
    base_url: ClassVar[str] = ""
    attribution: ClassVar[str] = ""
    terms_url: ClassVar[str] = ""
    official_api: ClassVar[bool] = False  # documented API → governed by API terms rather than robots.txt
    market: ClassVar[str] = "international"  # morocco | international | both
    # Minimum time between two fetches, enforced by run_discovery (API terms such as "max N calls a day").
    min_interval_hours: ClassVar[float] = 0

    @abstractmethod
    def fetch(self, query: SearchQuery, http: PoliteHttpClient) -> list[NormalizedJob]:
        """Return normalised jobs. Must not raise for individual malformed items."""

    @staticmethod
    def keyword_match(text: str, keywords: list[str]) -> bool:
        if not keywords:
            return True
        lower = text.lower()
        return any(k.lower() in lower for k in keywords)
