"""Tailored CVs (selection only, never invention) and GitHub project import (API mocked, no network)."""

import base64

import httpx
from pypdf import PdfReader
from sqlalchemy import select

from app.models import Application, CandidateProfile, CandidateSkill, JobOffer
from app.services import github_import
from app.services.cv_tailor import render_cv_pdf, tailor_cv
from app.services.job_discovery.http import PoliteHttpClient


def _profile() -> CandidateProfile:
    p = CandidateProfile(
        full_name="Sara Test",
        headline="Junior AI Engineer",
        email="sara@example.com",
        location="Rabat, Morocco",
        summary="Junior engineer.",
        links=["github.com/sara"],
        projects=[
            {"name": "Chat RAG", "description": "RAG assistant", "technologies": ["Python", "LangChain", "FastAPI"]},
            {"name": "Shop", "description": "E-commerce site", "technologies": ["PHP", "Laravel"]},
            {"name": "Vision", "description": "Image classifier", "technologies": ["PyTorch", "Python"]},
            {"name": "Blog", "description": "Static blog", "technologies": ["HTML", "CSS"]},
            {"name": "Game", "description": "Small game", "technologies": ["Java"]},
        ],
        education=[{"degree": "Master IA", "institution": "ENSIAS", "start_year": 2024, "in_progress": True}],
        experience=[],
        certifications=[{"name": "AWS Cloud Practitioner"}],
        languages=[{"language": "French", "level": "C1", "cefr": "C1"}],
    )
    p.skills = [
        CandidateSkill(name=n, normalized_name=n.lower(), category="x", source="cv")
        for n in ["PHP", "Laravel", "HTML", "CSS", "Java", "Python", "FastAPI", "LangChain", "PyTorch", "Docker"]
    ]
    return p


def _job() -> JobOffer:
    return JobOffer(
        title="Backend Python Engineer",
        description="We need Python, FastAPI and Docker. LangChain is a plus. Kubernetes required.",
        company_name="Acme",
    )


def test_tailored_cv_selects_and_orders_without_inventing(tmp_path):
    profile, job = _profile(), _job()
    cv = tailor_cv(profile, job, "en")
    assert cv.key_skills[:3] == ["Python", "FastAPI", "Docker"]
    assert "Kubernetes" not in cv.key_skills + cv.other_skills  # required by the job but not owned
    assert cv.projects[0]["name"] == "Chat RAG"
    assert "Game" not in [p["name"] for p in cv.projects] and cv.omitted["projects"] >= 1
    owned = {s.name for s in profile.skills}
    assert set(cv.key_skills + cv.other_skills) <= owned
    assert cv.education == profile.education  # education is never dropped
    path = render_cv_pdf(cv, tmp_path / "cv.pdf")
    reader = PdfReader(str(path))
    text = "".join(page.extract_text() for page in reader.pages)
    assert len(reader.pages) == 1 and "Sara Test" in text and "Kubernetes" not in text


def test_prepared_application_attaches_tailored_cv(client, onboarded, db, mock_sender):
    app = db.scalars(select(Application)).first()
    assert app.tailored_cv_path and app.tailored_cv_path.endswith(".pdf")
    r = client.get(f"/api/v1/applications/{app.id}/cv", headers=onboarded)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    client.post(f"/api/v1/applications/{app.id}/approve", json={"send_now": True}, headers=onboarded)
    names = [a.filename for a in mock_sender.sent[0].attachments]
    assert any(n.startswith("CV_") and n.endswith(".pdf") for n in names)


def _fake_github(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/users/sara/repos":
        return httpx.Response(
            200,
            json=[
                {
                    "name": "rag-assistant",
                    "html_url": "https://github.com/sara/rag-assistant",
                    "description": "",
                    "topics": ["fastapi", "llm"],
                    "stargazers_count": 3,
                    "pushed_at": "2026-10-01T00:00:00Z",
                    "fork": False,
                    "archived": False,
                    "private": False,
                },
                {
                    "name": "someone-elses-lib",
                    "html_url": "https://github.com/sara/someone-elses-lib",
                    "description": "fork",
                    "fork": True,
                    "archived": False,
                    "private": False,
                },
            ],
        )
    if path == "/repos/sara/rag-assistant/languages":
        return httpx.Response(200, json={"Python": 9000, "Dockerfile": 300, "Makefile": 10})
    if path == "/repos/sara/rag-assistant/readme":
        readme = "# RAG\n\nA retrieval assistant answering questions over PDF documents with citations.\n\nUses Redis."
        return httpx.Response(200, json={"encoding": "base64", "content": base64.b64encode(readme.encode()).decode()})
    if path == "/repos/sara/rag-assistant/contents":
        return httpx.Response(
            200,
            json=[
                {"name": "app.py", "type": "file", "size": 10, "download_url": "https://raw.test/app.py"},
                {"name": "requirements.txt", "type": "file", "size": 40, "download_url": "https://raw.test/req.txt"},
            ],
        )
    if request.url.host == "raw.test" and path == "/req.txt":
        return httpx.Response(200, text="fastapi>=0.110\nscikit-learn==1.5\n# comment\nrequests\n")
    return httpx.Response(404)


def _http() -> PoliteHttpClient:
    http = PoliteHttpClient(min_delay=0)
    http.client = httpx.Client(transport=httpx.MockTransport(_fake_github))
    return http


def test_github_preview_skips_forks_and_uses_only_github_facts(db):
    profile = _profile()
    repos = github_import.fetch_repositories("sara", profile, http=_http())
    assert [r.name for r in repos] == ["rag-assistant"]
    repo = repos[0]
    assert repo.technologies[:2] == ["Python", "Docker"] and "FastAPI" in repo.technologies
    assert "scikit-learn" in repo.technologies  # declared in requirements.txt
    assert "Redis" in repo.readme_skills and "Redis" not in repo.technologies
    assert "retrieval assistant" in repo.description


class _NoDB:
    def flush(self):
        pass


def test_github_import_adds_projects_and_backed_skills():
    profile, db = _profile(), _NoDB()
    repos = github_import.fetch_repositories("sara", profile, http=_http())
    added, skills = github_import.import_repositories(db, profile, repos, ["rag-assistant"], add_skills=True)
    assert added == 1 and profile.projects[-1]["source"] == "github" and profile.projects[-1]["name"] == "Rag Assistant"
    assert "Redis" not in skills  # README mentions are not proof of use
    assert profile.reviewed is False
    again = github_import.fetch_repositories("sara", profile, http=_http())
    assert again[0].already_in_profile


def test_github_import_requires_owner_confirmation(client, auth):
    r = client.post("/api/v1/profile/github/import", json={"username": "sara", "repositories": ["x"]}, headers=auth)
    assert r.status_code == 422


def test_repository_matching_a_cv_project_is_linked_not_duplicated():
    profile, db = _profile(), _NoDB()
    profile.projects = [{"name": "RAG Assistant AI", "description": "From the CV", "technologies": ["Python"]}]
    repos = github_import.fetch_repositories("sara", profile, http=_http())
    assert repos[0].matches_project == "RAG Assistant AI" and not repos[0].already_in_profile
    github_import.import_repositories(db, profile, repos, ["rag-assistant"], add_skills=False)
    assert len(profile.projects) == 1
    project = profile.projects[0]
    assert project["description"] == "From the CV" and project["url"].endswith("/sara/rag-assistant")
    assert "FastAPI" in project["technologies"]
    github_import.mark_existing(repos, profile.projects)
    assert repos[0].already_in_profile
