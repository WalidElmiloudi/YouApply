"""Arbeitnow public job board API — https://www.arbeitnow.com/api (Europe-focused, remote flag)."""

from app.services.job_discovery.base import JobSourceAdapter, NormalizedJob, SearchQuery
from app.services.job_discovery.sources._common import parse_datetime
from app.services.text_utils import html_to_text


class ArbeitnowAdapter(JobSourceAdapter):
    key = "arbeitnow"
    name = "Arbeitnow"
    kind = "api"
    base_url = "https://www.arbeitnow.com/api/job-board-api"
    attribution = "Jobs via Arbeitnow"
    terms_url = "https://www.arbeitnow.com/api"
    official_api = True

    def fetch(self, query: SearchQuery, http) -> list[NormalizedJob]:
        jobs = []
        for page in (1, 2):
            data = http.get(self.base_url, params={"page": page}, respect_robots=False).json()
            for item in data.get("data", []):
                if not item.get("remote"):
                    continue  # on-site jobs in Europe are not reachable for the default audience
                text = (
                    f"{item.get('title', '')} {' '.join(item.get('tags') or [])} {item.get('description', '')[:2000]}"
                )
                if not self.keyword_match(text, query.keywords):
                    continue
                jobs.append(
                    NormalizedJob(
                        external_id=item["slug"],
                        title=item.get("title", "").strip(),
                        company_name=(item.get("company_name") or "").strip(),
                        url=item["url"],
                        apply_url=item["url"],
                        description=html_to_text(item.get("description")),
                        location_raw=f"Remote ({item.get('location', '')})",
                        published_at=parse_datetime(item.get("created_at")),
                        employment_type=", ".join(item.get("job_types") or []) or None,
                        tags=list(item.get("tags") or [])[:10],
                        remote_hint=True,
                    )
                )
        return jobs[: query.limit_per_source]
