"""Manual import: the user pastes a job URL and/or text (e.g. from LinkedIn, Rekrute, Indeed).

When a URL is given and robots.txt allows it, schema.org JobPosting JSON-LD on the page is
used to fill the fields. Pages that block automated access are never fetched; the pasted
text is used instead.
"""

import hashlib
import json
import logging

from bs4 import BeautifulSoup

from app.services.job_discovery.base import JobSourceAdapter, NormalizedJob, SearchQuery
from app.services.job_discovery.http import RobotsDisallowed
from app.services.job_discovery.sources._common import parse_datetime
from app.services.text_utils import html_to_text

logger = logging.getLogger(__name__)


class ManualImportAdapter(JobSourceAdapter):
    key = "manual"
    name = "Manual import"
    kind = "manual"
    market = "both"

    def fetch(self, query: SearchQuery, http) -> list[NormalizedJob]:
        return []  # not part of scheduled discovery

    @staticmethod
    def from_json_ld(html: str) -> dict | None:
        soup = BeautifulSoup(html, "html.parser")
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or "")
            except (json.JSONDecodeError, TypeError):
                continue
            candidates = (
                data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
            )
            for node in candidates:
                if isinstance(node, dict) and node.get("@type") == "JobPosting":
                    return node
        return None

    def build(
        self,
        http,
        url: str | None,
        title: str | None,
        company: str | None,
        description: str | None,
        location: str | None,
    ) -> tuple[NormalizedJob, str]:
        """Return the job and a status message describing how it was obtained."""
        status = "Created from the text you provided."
        posting: dict | None = None
        if url:
            try:
                response = http.get(url)
                posting = self.from_json_ld(response.text)
                status = "Imported structured data (schema.org JobPosting) from the page." if posting else status
            except RobotsDisallowed:
                status = "This site does not allow automated access; the text you pasted was used instead."
            except Exception:  # noqa: BLE001
                status = "The page could not be fetched; the text you pasted was used instead."
        org = (posting or {}).get("hiringOrganization") or {}
        loc = (posting or {}).get("jobLocation") or {}
        if isinstance(loc, list):
            loc = loc[0] if loc else {}
        address = loc.get("address", {}) if isinstance(loc, dict) else {}
        posting_location = (
            ", ".join(str(x) for x in (address.get("addressLocality"), address.get("addressCountry")) if x)
            if isinstance(address, dict)
            else ""
        )
        if (posting or {}).get("jobLocationType") == "TELECOMMUTE":
            posting_location = f"Remote {posting_location}".strip()
        job = NormalizedJob(
            external_id=hashlib.sha256((url or f"{title}{company}{description}").encode()).hexdigest()[:40],
            title=(title or (posting or {}).get("title") or "Untitled position").strip(),
            company_name=(company or (org.get("name") if isinstance(org, dict) else "") or "Unknown company").strip(),
            url=url or "",
            apply_url=url,
            description=description or html_to_text((posting or {}).get("description")),
            location_raw=location or posting_location,
            published_at=parse_datetime((posting or {}).get("datePosted")),
            employment_type=str((posting or {}).get("employmentType") or "") or None,
            company_website=org.get("sameAs") if isinstance(org, dict) and isinstance(org.get("sameAs"), str) else None,
        )
        return job, status
