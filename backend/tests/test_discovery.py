import json
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from app.models import JobOffer
from app.services.job_discovery.base import SearchQuery
from app.services.job_discovery.http import PoliteHttpClient, RobotsDisallowed
from app.services.job_discovery.service import run_discovery, sync_sources, upsert_job
from app.services.job_discovery.sources.ats import GreenhouseAdapter, LeverAdapter
from app.services.job_discovery.sources.himalayas import HimalayasAdapter
from app.services.job_discovery.sources.manual import ManualImportAdapter
from app.services.job_discovery.sources.remoteok import RemoteOKAdapter
from app.services.job_discovery.sources.remotive import RemotiveAdapter
from app.services.job_discovery.sources.rss import DreamjobAdapter, WeWorkRemotelyAdapter

NOW = datetime.now(UTC).isoformat()
REMOTIVE = {
    "jobs": [
        {
            "id": 1,
            "url": "https://remotive.com/remote-jobs/software-dev/python-dev-1",
            "title": "Junior Python Developer",
            "company_name": "Acme",
            "category": "Software Development",
            "tags": ["python"],
            "job_type": "full_time",
            "publication_date": NOW,
            "candidate_required_location": "Worldwide",
            "salary": "",
            "description": "<p>Python, FastAPI and <b>SQL</b>.</p>",
        }
    ]
}
REMOTEOK = [
    {"legal": "notice"},
    {
        "id": "9",
        "position": "ML Engineer",
        "company": "Beta",
        "tags": ["python", "ml"],
        "description": "Machine learning with Python",
        "location": "Europe",
        "epoch": 1797000000,
        "url": "https://remoteok.com/remote-jobs/9",
        "apply_url": "https://beta.example.org/apply",
        "salary_min": 50000,
        "salary_max": 70000,
    },
]
HIMALAYAS = {
    "jobs": [
        {
            "title": "Data Scientist",
            "companyName": "Gamma",
            "employmentType": "Full Time",
            "seniority": ["Entry-level"],
            "locationRestrictions": ["Morocco", "Tunisia"],
            "timezoneRestrictions": [0, 1, 2],
            "description": "<p>Python and pandas</p>",
            "pubDate": 1797000000,
            "applicationLink": "https://himalayas.app/companies/gamma/jobs/ds",
            "guid": "https://himalayas.app/companies/gamma/jobs/ds",
        }
    ]
}
RSS = """<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
<item><title>Delta: Backend Python Engineer</title><link>https://weworkremotely.com/remote-jobs/delta-backend</link>
<guid>wwr-1</guid><pubDate>Mon, 14 Dec 2026 09:00:00 +0000</pubDate><region>Anywhere in the World</region>
<description>&lt;p&gt;Python, Django, PostgreSQL&lt;/p&gt;</description></item></channel></rss>"""
DREAMJOB = """<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
<item><title>Banque Exemple recrute des Data Scientists</title><link>https://www.dreamjob.ma/emploi/banque-exemple</link>
<guid>dj-1</guid><pubDate>Mon, 14 Dec 2026 09:00:00 +0000</pubDate>
<content:encoded>&lt;p&gt;Poste basé à Casablanca. Python, Machine Learning, SQL.&lt;/p&gt;</content:encoded></item>
<item><title>Les 10 conseils pour réussir son entretien</title><link>https://www.dreamjob.ma/conseils</link>
<guid>dj-2</guid><pubDate>Mon, 14 Dec 2026 09:00:00 +0000</pubDate><description>Article</description></item>
</channel></rss>"""


def make_http(routes: dict[str, object], robots: str = "User-agent: *\nAllow: /") -> PoliteHttpClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        for prefix, payload in routes.items():
            if str(request.url).startswith(prefix):
                if isinstance(payload, str):
                    return httpx.Response(200, text=payload)
                return httpx.Response(200, json=payload)
        return httpx.Response(404)

    return PoliteHttpClient(transport=httpx.MockTransport(handler), min_delay=0)


Q = SearchQuery(keywords=["python", "machine learning", "data"])


def test_remotive_adapter():
    jobs = RemotiveAdapter().fetch(Q, make_http({"https://remotive.com/api": REMOTIVE}))
    assert jobs[0].title == "Junior Python Developer" and jobs[0].remote_hint
    assert "FastAPI" in jobs[0].description and "<p>" not in jobs[0].description
    assert jobs[0].url.startswith("https://remotive.com")


def test_remoteok_adapter_skips_legal_notice():
    jobs = RemoteOKAdapter().fetch(Q, make_http({"https://remoteok.com/api": REMOTEOK}))
    assert len(jobs) == 1 and jobs[0].salary.startswith("$50,000")


def test_himalayas_structured_restrictions():
    jobs = HimalayasAdapter().fetch(SearchQuery(keywords=["data"]), make_http({"https://himalayas.app": HIMALAYAS}))
    assert jobs[0].location_restrictions == ["Morocco", "Tunisia"]
    assert jobs[0].timezone_hint == "UTC+0 to UTC+2"


def test_rss_adapters():
    wwr = WeWorkRemotelyAdapter().fetch(Q, make_http({"https://weworkremotely.com": RSS}))
    assert wwr[0].company_name == "Delta" and wwr[0].title == "Backend Python Engineer"
    dj = DreamjobAdapter().fetch(Q, make_http({"https://www.dreamjob.ma": DREAMJOB}))
    assert len(dj) == 1 and dj[0].company_name == "Banque Exemple"  # news article ignored


def test_ats_adapters(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "greenhouse_boards", ["acme"])
    monkeypatch.setattr(settings, "lever_boards", ["beta"])
    gh = {
        "jobs": [
            {
                "id": 5,
                "title": "Python Engineer",
                "company_name": "Acme",
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/5",
                "location": {"name": "Casablanca, Morocco"},
                "content": "&lt;p&gt;Python&lt;/p&gt;",
                "first_published": NOW,
            }
        ]
    }
    lv = [
        {
            "id": "x1",
            "text": "Data Intern",
            "hostedUrl": "https://jobs.lever.co/beta/x1",
            "applyUrl": "https://jobs.lever.co/beta/x1/apply",
            "categories": {"location": "Rabat", "commitment": "Internship"},
            "descriptionPlain": "Data and Python",
            "lists": [],
            "createdAt": 1797000000000,
            "workplaceType": "onsite",
        }
    ]
    http = make_http({"https://boards-api.greenhouse.io": gh, "https://api.lever.co": lv})
    assert GreenhouseAdapter().fetch(Q, http)[0].external_id == "acme:5"
    lever_job = LeverAdapter().fetch(Q, http)[0]
    assert lever_job.remote_hint is False and lever_job.apply_url.endswith("/apply")


def test_robots_txt_is_respected():
    http = make_http({"https://blocked.example.org": "<html></html>"}, robots="User-agent: *\nDisallow: /")
    with pytest.raises(RobotsDisallowed):
        http.get("https://blocked.example.org/jobs")


def test_manual_import_falls_back_to_pasted_text_when_blocked():
    http = make_http({}, robots="User-agent: *\nDisallow: /")
    job, status = ManualImportAdapter().build(
        http,
        "https://www.linkedin.example/jobs/1",
        "Data Analyst",
        "Acme",
        "Analyse de données avec Python et SQL à Casablanca.",
        "Casablanca",
    )
    assert "does not allow" in status and job.title == "Data Analyst"


def test_manual_import_reads_json_ld():
    page = """<html><script type="application/ld+json">{"@type":"JobPosting","title":"AI Intern","datePosted":"2026-12-01",
    "hiringOrganization":{"@type":"Organization","name":"Omega"},"jobLocation":{"address":{"addressLocality":"Rabat",
    "addressCountry":"MA"}},"description":"<p>Python and PyTorch</p>"}</script></html>"""
    job, status = ManualImportAdapter().build(
        make_http({"https://omega.example.org": page}), "https://omega.example.org/jobs/1", None, None, None, None
    )
    assert job.title == "AI Intern" and job.company_name == "Omega" and "Rabat" in job.location_raw
    assert "schema.org" in status


def test_upsert_deduplicates(db):
    sources = sync_sources(db)
    item = RemotiveAdapter().fetch(Q, make_http({"https://remotive.com/api": REMOTIVE}))[0]
    job1, outcome1 = upsert_job(db, sources["remotive"], item)
    job2, outcome2 = upsert_job(db, sources["remotive"], item)
    assert (outcome1, outcome2) == ("created", "updated") and job1.id == job2.id
    item.external_id = "other-board-id"  # same job posted on another board
    _, outcome3 = upsert_job(db, sources["himalayas"], item)
    assert outcome3 == "duplicate"
    assert len(list(db.scalars(select(JobOffer)))) == 1
    assert job1.remote_scope == "worldwide" and job1.url.startswith("https://remotive.com")


def test_run_discovery_isolates_failing_source(db, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(RemotiveAdapter, "fetch", broken)
    http = make_http({})
    report = run_discovery(db, ["remotive", "demo"], http)
    assert report.sources["remotive"].startswith("error")
    assert (
        report.sources["demo"].startswith("ok") and report.created == 11
    )  # 20-day-old demo job is past the 14-day default window
    assert json.dumps(report.sources)


def test_remotive_respects_call_budget(db):
    """Remotive's terms allow ~4 calls a day: one request per run, at most one run every 6 hours."""
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json=REMOTIVE)

    http = PoliteHttpClient(transport=httpx.MockTransport(handler), min_delay=0)
    first = run_discovery(db, ["remotive"], http)
    second = run_discovery(db, ["remotive"], http)
    assert first.sources["remotive"].startswith("ok") and len(calls) == 1
    assert second.sources["remotive"].startswith("skipped")
    assert len(calls) == 1


def test_himalayas_fractional_timezones():
    data = {"jobs": [{**HIMALAYAS["jobs"][0], "timezoneRestrictions": [-3.5, 0, 5.5]}]}
    jobs = HimalayasAdapter().fetch(SearchQuery(keywords=["data"]), make_http({"https://himalayas.app": data}))
    assert jobs[0].timezone_hint == "UTC-3.5 to UTC+5.5"


def test_internship_not_inferred_from_english_stage():
    from app.services.job_discovery.location import detect_seniority

    assert detect_seniority("Backend Engineer", "Join our Plan stage. The DevOps stage team…") == "unknown"
    assert detect_seniority("Data Analyst", "Nous proposons un stage de fin d'études") == "internship"
    assert detect_seniority("Intermediate Backend Engineer") == "mid"


def test_remote_within_restriction_without_terminator():
    from app.services.job_discovery.location import check_eligibility, classify_location

    info = classify_location(
        "Anywhere in the World",
        "Data Scientist",
        "Headquarters: NY, or Remote within Canada or United States  In 1999, NASA",
        True,
    )
    assert check_eligibility(info, "Morocco").eligible is False
