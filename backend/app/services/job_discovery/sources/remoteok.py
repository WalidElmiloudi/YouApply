"""Remote OK public API — https://remoteok.com/api.

Terms: link back to the Remote OK URL and mention Remote OK as the source.
"""

from app.services.job_discovery.base import JobSourceAdapter, NormalizedJob, SearchQuery
from app.services.job_discovery.sources._common import parse_datetime
from app.services.text_utils import html_to_text


class RemoteOKAdapter(JobSourceAdapter):
    key = "remoteok"
    name = "Remote OK"
    kind = "api"
    base_url = "https://remoteok.com/api"
    attribution = "Jobs via Remote OK (remoteok.com)"
    terms_url = "https://remoteok.com/api"
    official_api = True

    def fetch(self, query: SearchQuery, http) -> list[NormalizedJob]:
        data = http.get(self.base_url, respect_robots=False).json()
        jobs = []
        for item in data:
            if not isinstance(item, dict) or "id" not in item or "position" not in item:
                continue  # first element is the legal notice
            text = f"{item['position']} {' '.join(item.get('tags') or [])} {item.get('description', '')[:2000]}"
            if not self.keyword_match(text, query.keywords):
                continue
            salary = None
            if item.get("salary_min") and item.get("salary_max"):
                salary = f"${int(item['salary_min']):,} – ${int(item['salary_max']):,}"
            jobs.append(
                NormalizedJob(
                    external_id=str(item["id"]),
                    title=item["position"].strip(),
                    company_name=(item.get("company") or "").strip(),
                    url=item.get("url") or f"https://remoteok.com/remote-jobs/{item['id']}",
                    apply_url=item.get("apply_url") or item.get("url"),
                    description=html_to_text(item.get("description")),
                    location_raw=item.get("location") or "",
                    published_at=parse_datetime(item.get("epoch") or item.get("date")),
                    salary=salary,
                    tags=list(item.get("tags") or [])[:15],
                    remote_hint=True,
                    company_logo=item.get("company_logo") or item.get("logo") or None,
                )
            )
            if len(jobs) >= query.limit_per_source:
                break
        return jobs
