"""Demo source: clearly labelled sample offers for trying the platform without network access.

Enabled only when DEMO_MODE=true. Companies use reserved example domains (example.com, .test)
so sample data cannot be mistaken for real offers or real contacts.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.services.job_discovery.base import JobSourceAdapter, NormalizedJob, SearchQuery

SAMPLE_FILE = Path(__file__).resolve().parents[3] / "sample_data" / "jobs.json"


class DemoAdapter(JobSourceAdapter):
    key = "demo"
    name = "Demo (sample data)"
    kind = "demo"
    attribution = "Sample data — not real job offers"
    market = "both"

    def fetch(self, query: SearchQuery, http) -> list[NormalizedJob]:
        items = json.loads(SAMPLE_FILE.read_text(encoding="utf-8"))
        now = datetime.now(UTC)
        return [
            NormalizedJob(
                external_id=item["id"],
                title=item["title"],
                company_name=item["company"],
                url=item["url"],
                apply_url=item.get("apply_url", item["url"]),
                description=item["description"],
                location_raw=item["location"],
                published_at=now - timedelta(days=item.get("age_days", 1)),
                employment_type=item.get("employment_type"),
                salary=item.get("salary"),
                remote_hint=item.get("remote"),
                company_website=item.get("website"),
                language=item.get("language"),
            )
            for item in items
        ]
