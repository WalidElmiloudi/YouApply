"""Remotive public API — https://remotive.com/api-documentation.

Terms: link back to the Remotive URL and mention Remotive as the source; at most ~4 calls a day.
We make one request per run and run_discovery enforces a 6-hour minimum interval (≤ 4 calls a day).
"""

from app.services.job_discovery.base import JobSourceAdapter, NormalizedJob, SearchQuery
from app.services.job_discovery.sources._common import parse_datetime
from app.services.text_utils import html_to_text

RELEVANT_CATEGORIES = {"software development", "data", "data analysis", "ai / ml", "devops / sysadmin", "all others"}


class RemotiveAdapter(JobSourceAdapter):
    key = "remotive"
    name = "Remotive"
    kind = "api"
    base_url = "https://remotive.com/api/remote-jobs"
    attribution = "Jobs via Remotive (remotive.com)"
    terms_url = "https://remotive.com/api-documentation"
    official_api = True
    min_interval_hours = 6

    def fetch(self, query: SearchQuery, http) -> list[NormalizedJob]:
        # One request covering every category (Remotive asks for at most ~4 calls a day); filter locally.
        response = http.get(self.base_url, respect_robots=False)
        jobs: dict[str, NormalizedJob] = {}
        for item in response.json().get("jobs", []):
            if (item.get("category") or "").lower() not in RELEVANT_CATEGORIES:
                continue
            try:
                text = f"{item['title']} {item.get('category', '')} {' '.join(item.get('tags') or [])}"
                if not self.keyword_match(text + " " + (item.get("description") or "")[:2000], query.keywords):
                    continue
                jobs[str(item["id"])] = NormalizedJob(
                    external_id=str(item["id"]),
                    title=item["title"].strip(),
                    company_name=(item.get("company_name") or "").strip(),
                    url=item["url"],
                    apply_url=item["url"],
                    description=html_to_text(item.get("description")),
                    location_raw=item.get("candidate_required_location") or "",
                    published_at=parse_datetime(item.get("publication_date")),
                    employment_type=item.get("job_type"),
                    salary=item.get("salary") or None,
                    tags=list(item.get("tags") or [])[:15],
                    remote_hint=True,
                    company_logo=item.get("company_logo"),
                )
            except (KeyError, TypeError):
                continue
        return list(jobs.values())
