"""Himalayas public jobs API — https://himalayas.app/api.

Provides structured location and time-zone restrictions, which feed the eligibility check.
"""

from app.services.job_discovery.base import JobSourceAdapter, NormalizedJob, SearchQuery
from app.services.job_discovery.sources._common import parse_datetime
from app.services.text_utils import html_to_text


class HimalayasAdapter(JobSourceAdapter):
    key = "himalayas"
    name = "Himalayas"
    kind = "api"
    base_url = "https://himalayas.app/jobs/api/search"
    attribution = "Jobs via Himalayas (himalayas.app)"
    terms_url = "https://himalayas.app/api"
    official_api = True

    def fetch(self, query: SearchQuery, http) -> list[NormalizedJob]:
        jobs: dict[str, NormalizedJob] = {}
        for keyword in (query.keywords or ["developer"])[:4]:
            response = http.get(self.base_url, params={"q": keyword, "page": 1}, respect_robots=False)
            for item in response.json().get("jobs", []):
                guid = item.get("guid") or item.get("applicationLink")
                if not guid or guid in jobs:
                    continue
                restrictions = list(item.get("locationRestrictions") or [])
                tz = item.get("timezoneRestrictions") or []
                tz_hint = f"UTC{min(tz):+g} to UTC{max(tz):+g}" if tz and len(tz) < 20 else None
                salary = None
                if item.get("minSalary") and item.get("maxSalary"):
                    salary = (
                        f"{item.get('currency', '')} {int(item['minSalary']):,} – {int(item['maxSalary']):,}".strip()
                    )
                seniority = (item.get("seniority") or [None])[0]
                jobs[guid] = NormalizedJob(
                    external_id=guid,
                    title=item.get("title", "").strip(),
                    company_name=(item.get("companyName") or "").strip(),
                    url=guid,
                    apply_url=item.get("applicationLink") or guid,
                    description=html_to_text(item.get("description") or item.get("excerpt")),
                    location_raw=", ".join(restrictions) if restrictions else "Worldwide",
                    published_at=parse_datetime(item.get("pubDate")),
                    employment_type=item.get("employmentType"),
                    seniority=seniority,
                    salary=salary,
                    tags=list(item.get("categories") or [])[:10],
                    remote_hint=True,
                    location_restrictions=restrictions or ["worldwide"],
                    timezone_hint=tz_hint,
                    company_logo=item.get("companyLogo"),
                )
        return list(jobs.values())[: query.limit_per_source]
