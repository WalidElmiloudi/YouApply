"""RSS-based sources: We Work Remotely, Dreamjob.ma and user-configured feeds.

Feeds are fetched through the robots.txt-aware client.
"""

import hashlib
import re

from defusedxml import ElementTree as ET

from app.core.config import settings
from app.services.job_discovery.base import JobSourceAdapter, NormalizedJob, SearchQuery, SourceError
from app.services.job_discovery.sources._common import parse_datetime
from app.services.text_utils import html_to_text

_NS = {"content": "http://purl.org/rss/1.0/modules/content/", "dc": "http://purl.org/dc/elements/1.1/"}


def parse_rss(xml_text: str) -> list[dict]:
    try:
        root = ET.fromstring(xml_text.encode() if isinstance(xml_text, str) else xml_text)
    except ET.ParseError as exc:
        raise SourceError("Invalid RSS feed") from exc
    items = []
    for item in root.iter("item"):

        def text(tag: str, node=item) -> str:
            el = node.find(tag, _NS)
            return (el.text or "").strip() if el is not None and el.text else ""

        items.append(
            {
                "title": text("title"),
                "link": text("link"),
                "guid": text("guid") or text("link"),
                "description": text("content:encoded") or text("description"),
                "pubDate": text("pubDate") or text("dc:date"),
                "region": text("region"),
                "type": text("type"),
                "categories": [c.text for c in item.findall("category") if c.text],
            }
        )
    return items


class RSSFeedAdapter(JobSourceAdapter):
    """Generic RSS adapter. Subclasses set FEEDS and may override to_job()."""

    kind = "rss"
    FEEDS: tuple[str, ...] = ()

    def feeds(self) -> tuple[str, ...]:
        return self.FEEDS

    def to_job(self, item: dict) -> NormalizedJob | None:
        title = item["title"]
        company = ""
        if ":" in title:
            company, title = (part.strip() for part in title.split(":", 1))
        return NormalizedJob(
            external_id=item["guid"] or hashlib.sha1(item["link"].encode()).hexdigest(),
            title=title,
            company_name=company,
            url=item["link"],
            apply_url=item["link"],
            description=html_to_text(item["description"]),
            published_at=parse_datetime(item["pubDate"]),
            tags=item["categories"][:10],
        )

    def fetch(self, query: SearchQuery, http) -> list[NormalizedJob]:
        jobs: list[NormalizedJob] = []
        for feed in self.feeds():
            response = http.get(feed)
            for item in parse_rss(response.text):
                job = self.to_job(item)
                if job and self.keyword_match(f"{job.title} {job.description[:3000]}", query.keywords):
                    jobs.append(job)
        return jobs[: query.limit_per_source]


class WeWorkRemotelyAdapter(RSSFeedAdapter):
    key = "weworkremotely"
    name = "We Work Remotely"
    base_url = "https://weworkremotely.com"
    attribution = "Jobs via We Work Remotely"
    terms_url = "https://weworkremotely.com/remote-job-rss-feed"
    FEEDS = (
        "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss",
        "https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss",
        "https://weworkremotely.com/categories/remote-programming-jobs.rss",
    )

    def to_job(self, item: dict) -> NormalizedJob | None:
        job = super().to_job(item)
        if job:
            job.location_raw = item.get("region") or "Remote"
            job.remote_hint = True
            job.employment_type = item.get("type") or None
        return job


class DreamjobAdapter(RSSFeedAdapter):
    """Dreamjob.ma official RSS feed (Moroccan job announcements, French)."""

    key = "dreamjob"
    name = "Dreamjob.ma"
    base_url = "https://www.dreamjob.ma"
    attribution = "Annonces via Dreamjob.ma"
    terms_url = "https://www.dreamjob.ma"
    market = "morocco"
    FEEDS = ("https://www.dreamjob.ma/feed/",)
    _RECRUTE = re.compile(r"^(?P<company>.+?)\s+(recrute|lance|ouvre|annonce|offre)\b", re.I)

    def to_job(self, item: dict) -> NormalizedJob | None:
        title = item["title"]
        match = self._RECRUTE.search(title)
        if not match:
            return None  # news articles, not job announcements
        description = html_to_text(item["description"])
        return NormalizedJob(
            external_id=item["guid"] or item["link"],
            title=title,
            company_name=match.group("company").strip(),
            url=item["link"],
            apply_url=item["link"],
            description=description,
            location_raw="Maroc",
            published_at=parse_datetime(item["pubDate"]),
            tags=item["categories"][:10],
            language="fr",
        )


class CustomRSSAdapter(RSSFeedAdapter):
    """Feeds listed in EXTRA_RSS_FEEDS (e.g. a company's own careers RSS)."""

    key = "custom_rss"
    name = "Custom RSS feeds"
    base_url = ""
    market = "both"

    def feeds(self) -> tuple[str, ...]:
        return tuple(settings.extra_rss_feeds)
