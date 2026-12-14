"""Remotive public API — https://remotive.com/api-documentation.

Terms: link back to the Remotive URL and mention Remotive as the source; at most ~4 calls a day.
"""

from app.services.job_discovery.base import JobSourceAdapter, NormalizedJob, SearchQuery
from app.services.job_discovery.sources._common import parse_datetime
from app.services.text_utils import html_to_text

CATEGORIES = ("software-dev", "data", "ai-ml")


class RemotiveAdapter(JobSourceAdapter):
    key = "remotive"
    name = "Remotive"
    kind = "api"
    base_url = "https://remotive.com/api/remote-jobs"
    attribution = "Jobs via Remotive (remotive.com)"
    terms_url = "https://remotive.com/api-documentation"
    official_api = True

    def fetch(self, query: SearchQuery, http) -> list[NormalizedJob]:
        jobs: dict[str, NormalizedJob] = {}
        for category in CATEGORIES:
            response = http.get(
                self.base_url, params={"category": category, "limit": query.limit_per_source}, respect_robots=False
            )
            for item in response.json().get("jobs", []):
                try:
                    text = f"{item['title']} {item.get('category', '')} {' '.join(item.get('tags') or [])}"
                    if not self.keyword_match(text + " " + item.get("description", "")[:2000], query.keywords):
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
