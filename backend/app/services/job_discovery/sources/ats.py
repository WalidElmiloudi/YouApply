"""Greenhouse and Lever public job-board APIs (configure board tokens in the environment).

Both expose public, documented endpoints intended for listing jobs on external sites.
"""

from app.core.config import settings
from app.services.job_discovery.base import JobSourceAdapter, NormalizedJob, SearchQuery
from app.services.job_discovery.sources._common import parse_datetime
from app.services.text_utils import html_to_text


class GreenhouseAdapter(JobSourceAdapter):
    key = "greenhouse"
    name = "Greenhouse job boards"
    kind = "ats"
    base_url = "https://boards-api.greenhouse.io/v1/boards"
    terms_url = "https://developers.greenhouse.io/job-board.html"
    official_api = True
    market = "both"

    def boards(self) -> list[str]:
        return settings.greenhouse_boards

    def fetch(self, query: SearchQuery, http) -> list[NormalizedJob]:
        jobs = []
        for board in self.boards():
            data = http.get(f"{self.base_url}/{board}/jobs", params={"content": "true"}, respect_robots=False).json()
            for item in data.get("jobs", []):
                description = html_to_text(item.get("content"))
                if not self.keyword_match(f"{item.get('title', '')} {description[:3000]}", query.keywords):
                    continue
                jobs.append(
                    NormalizedJob(
                        external_id=f"{board}:{item['id']}",
                        title=item.get("title", "").strip(),
                        company_name=item.get("company_name") or board,
                        url=item["absolute_url"],
                        apply_url=item["absolute_url"],
                        description=description,
                        location_raw=(item.get("location") or {}).get("name", ""),
                        published_at=parse_datetime(item.get("first_published") or item.get("updated_at")),
                        language=item.get("language"),
                    )
                )
        return jobs[: query.limit_per_source]


class LeverAdapter(JobSourceAdapter):
    key = "lever"
    name = "Lever job boards"
    kind = "ats"
    base_url = "https://api.lever.co/v0/postings"
    terms_url = "https://github.com/lever/postings-api"
    official_api = True
    market = "both"

    def boards(self) -> list[str]:
        return settings.lever_boards

    def fetch(self, query: SearchQuery, http) -> list[NormalizedJob]:
        jobs = []
        for board in self.boards():
            data = http.get(f"{self.base_url}/{board}", params={"mode": "json"}, respect_robots=False).json()
            for item in data:
                categories = item.get("categories") or {}
                description = item.get("descriptionPlain") or html_to_text(item.get("description"))
                lists = " ".join(
                    f"{li.get('text', '')}: {html_to_text(li.get('content'))}" for li in item.get("lists") or []
                )
                description = f"{description}\n{lists}".strip()
                if not self.keyword_match(f"{item.get('text', '')} {description[:3000]}", query.keywords):
                    continue
                workplace = item.get("workplaceType")
                salary_range = item.get("salaryRange") or {}
                salary = (
                    f"{salary_range.get('currency', '')} {salary_range['min']:,} – {salary_range['max']:,}"
                    if salary_range.get("min") and salary_range.get("max")
                    else None
                )
                jobs.append(
                    NormalizedJob(
                        external_id=item["id"],
                        title=item.get("text", "").strip(),
                        company_name=board.replace("-", " ").title(),
                        url=item["hostedUrl"],
                        apply_url=item.get("applyUrl") or item["hostedUrl"],
                        description=description,
                        location_raw=categories.get("location", "") + (f" ({workplace})" if workplace else ""),
                        published_at=parse_datetime(item.get("createdAt")),
                        employment_type=categories.get("commitment"),
                        salary=salary,
                        remote_hint=True
                        if workplace == "remote"
                        else (False if workplace in ("on-site", "onsite") else None),
                    )
                )
        return jobs[: query.limit_per_source]
