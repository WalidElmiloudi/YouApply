"""API, authentication and user-isolation tests."""

from tests.conftest import register


def test_health_and_docs(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/api/v1/openapi.json").status_code == 200


def test_auth_flow(client):
    r = client.post("/api/v1/auth/register", json={"email": "a@example.com", "password": "short"})
    assert r.status_code == 422
    r = client.post("/api/v1/auth/register", json={"email": "a@example.com", "password": "abcdefgh1"})
    assert r.status_code == 201
    assert (
        client.post("/api/v1/auth/register", json={"email": "A@example.com", "password": "abcdefgh1"}).status_code
        == 409
    )
    assert (
        client.post("/api/v1/auth/login", data={"username": "a@example.com", "password": "wrong123"}).status_code == 401
    )
    token = client.post("/api/v1/auth/login", data={"username": "a@example.com", "password": "abcdefgh1"}).json()
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token['access_token']}"})
    assert me.json()["email"] == "a@example.com"


def test_endpoints_require_auth(client):
    for path in (
        "/api/v1/profile",
        "/api/v1/jobs",
        "/api/v1/applications",
        "/api/v1/dashboard/stats",
        "/api/v1/exports/excel",
        "/api/v1/privacy/export",
    ):
        assert client.get(path).status_code == 401
    assert client.get("/api/v1/jobs", headers={"Authorization": "Bearer forged.token.value"}).status_code == 401


def test_cv_upload_flow(client, auth, cv_docx):
    r = client.post(
        "/api/v1/profile/cv", files={"file": ("cv.docx", cv_docx, "application/octet-stream")}, headers=auth
    )
    assert r.status_code == 201
    profile = r.json()
    assert profile["full_name"] == "Yasmine Benali" and not profile["reviewed"]
    r = client.put(
        "/api/v1/profile", json={"skills": ["Python", "fastapi", "My Custom Tool"], "reviewed": True}, headers=auth
    )
    names = [s["name"] for s in r.json()["skills"]]
    assert names == ["Python", "FastAPI", "My Custom Tool"] and r.json()["reviewed"]
    bad = client.post("/api/v1/profile/cv", files={"file": ("cv.pdf", b"hello", "application/pdf")}, headers=auth)
    assert bad.status_code == 422


def test_preferences_defaults_and_validation(client, auth):
    prefs = client.get("/api/v1/preferences", headers=auth).json()
    assert prefs["candidate_country"] == "Morocco" and "internship" in prefs["seniority_levels"]
    assert prefs["matching_weights"]["skills"] == 35
    prefs["matching_weights"] = {"bogus": 10}
    assert client.put("/api/v1/preferences", json=prefs, headers=auth).status_code == 422


def test_jobs_listing_filters(client, onboarded):
    r = client.get("/api/v1/jobs?eligible_only=true&min_score=70", headers=onboarded).json()
    assert r["total"] > 0 and all(j["match"]["eligible"] and j["match"]["score"] >= 70 for j in r["items"])
    scores = [j["match"]["score"] for j in r["items"]]
    assert scores == sorted(scores, reverse=True)
    remote = client.get("/api/v1/jobs?work_arrangement=remote", headers=onboarded).json()
    assert all(j["work_arrangement"] == "remote" for j in remote["items"])
    detail = client.get(f"/api/v1/jobs/{r['items'][0]['id']}", headers=onboarded).json()
    assert detail["description"] and detail["match"]["breakdown"]["skills"]["weight"] == 35


def test_user_isolation(client, onboarded):
    other = register(client, "other@example.com")
    my_apps = client.get("/api/v1/applications", headers=onboarded).json()
    assert my_apps
    assert client.get("/api/v1/applications", headers=other).json() == []
    assert client.get(f"/api/v1/applications/{my_apps[0]['id']}", headers=other).status_code == 404
    assert client.post(f"/api/v1/applications/{my_apps[0]['id']}/approve", json={}, headers=other).status_code == 404
    assert client.get("/api/v1/jobs", headers=other).json()["total"] == 0  # no matches without a CV
    cvs = client.get("/api/v1/profile/cvs", headers=onboarded).json()
    assert client.get(f"/api/v1/profile/cvs/{cvs[0]['id']}/download", headers=other).status_code == 404
    # manually imported jobs are private
    imported = client.post(
        "/api/v1/jobs/import",
        headers=onboarded,
        json={
            "title": "Data Analyst",
            "company": "Private Co",
            "location": "Casablanca",
            "description": "Analyse de données avec Python, SQL et Power BI. Envoyez votre CV à rh@private-co.example",
        },
    )
    assert imported.status_code == 201, imported.text
    assert client.get(f"/api/v1/jobs/{imported.json()['id']}", headers=other).status_code == 404
    assert client.get("/api/v1/companies", headers=other).json() == []


def test_dashboard_stats(client, onboarded):
    stats = client.get("/api/v1/dashboard/stats", headers=onboarded).json()
    assert stats["total_jobs"] == 12 and stats["excellent_matches"] >= 1
    assert stats["pending_approval"] >= 1 and len(stats["timeline"]) == 14


def test_llm_settings_key_is_write_only(client, auth):
    r = client.put(
        "/api/v1/settings/llm", json={"provider": "anthropic", "api_key": "sk-ant-secret-value"}, headers=auth
    )
    assert r.json()["api_key_set"] is True and r.json()["api_key"] is None
    assert "sk-ant" not in client.get("/api/v1/settings/llm", headers=auth).text


def test_privacy_export_and_account_deletion(client, onboarded):
    export = client.get("/api/v1/privacy/export", headers=onboarded)
    assert export.status_code == 200 and export.json()["profile"]["full_name"] == "Yasmine Benali"
    assert client.delete("/api/v1/privacy/account", headers=onboarded).status_code == 204
    assert client.get("/api/v1/auth/me", headers=onboarded).status_code == 401


def test_smtp_password_is_encrypted(client, auth, db):
    from sqlalchemy import select

    from app.models import EmailAccount

    r = client.post(
        "/api/v1/email-accounts/smtp",
        headers=auth,
        json={
            "email_address": "me@example.com",
            "smtp_host": "smtp.example.com",
            "smtp_port": 587,
            "smtp_username": "me@example.com",
            "smtp_password": "app-password-123",
        },
    )
    assert r.status_code == 201 and "password" not in r.text
    account = db.scalar(select(EmailAccount))
    assert "app-password-123" not in (account.secret_encrypted or "")


def test_list_settings_accept_csv_and_json(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setenv("CORS_ORIGINS", "http://a.test, http://b.test")
    monkeypatch.setenv("GREENHOUSE_BOARDS", '["acme", "beta"]')
    monkeypatch.setenv("LEVER_BOARDS", "")
    s = Settings()
    assert s.cors_origins == ["http://a.test", "http://b.test"]
    assert s.greenhouse_boards == ["acme", "beta"] and s.lever_boards == []
