import httpx
from openpyxl import load_workbook
from sqlalchemy import select

from app.models import Application, JobMatch, Notification, User
from app.services.excel_export.workbook import (
    APP_COLUMNS,
    APPS_SHEET,
    JOB_COLUMNS,
    JOBS_SHEET,
    SYNC_SHEET,
    export_csv,
    sync_workbook,
)
from app.services.notifications import channels
from app.services.notifications.service import notify_new_matches, send_digest


def test_workbook_structure(client, onboarded, db):
    user = db.scalar(select(User))
    path = sync_workbook(db, user)
    assert path.name == "AI_Job_Applications.xlsx"
    wb = load_workbook(path)
    assert wb.sheetnames == [JOBS_SHEET, APPS_SHEET, SYNC_SHEET]
    jobs = wb[JOBS_SHEET]
    assert [c.value for c in jobs[1]] == JOB_COLUMNS
    assert [c.value for c in wb[APPS_SHEET][1]] == APP_COLUMNS
    assert jobs.freeze_panes == "C2" and jobs.auto_filter.ref.startswith("A1")
    assert jobs.conditional_formatting  # score colours
    assert jobs.max_row == 13  # header + 12 demo jobs
    url_col = JOB_COLUMNS.index("Job URL") + 1
    assert jobs.cell(row=2, column=url_col).hyperlink is not None
    assert wb[SYNC_SHEET].sheet_state == "veryHidden"
    hr_col = JOB_COLUMNS.index("HR Email") + 1
    assert "Not found" in {jobs.cell(row=r, column=hr_col).value for r in range(2, 14)}


def test_manual_edits_survive_resync(client, onboarded, db):
    user = db.scalar(select(User))
    path = sync_workbook(db, user)
    db.commit()
    wb = load_workbook(path)
    jobs, apps = wb[JOBS_SHEET], wb[APPS_SHEET]
    notes_col = JOB_COLUMNS.index("Notes") + 1
    status_col = JOB_COLUMNS.index("Application Status") + 1
    jobs.cell(row=2, column=notes_col).value = "Called the recruiter"
    jobs.cell(row=3, column=status_col).value = "dismissed"
    interview_col = APP_COLUMNS.index("Interview Status") + 1
    apps.cell(row=2, column=interview_col).value = "first round"
    wb.save(path)

    sync_workbook(db, user)  # imports the edits, then regenerates
    db.commit()
    wb = load_workbook(path)
    assert wb[JOBS_SHEET].cell(row=2, column=notes_col).value == "Called the recruiter"
    assert wb[APPS_SHEET].cell(row=2, column=interview_col).value == "first round"
    assert db.scalar(select(JobMatch).where(JobMatch.notes == "Called the recruiter")) is not None
    assert db.scalar(select(JobMatch).where(JobMatch.status == "dismissed")) is not None
    assert db.scalar(select(Application).where(Application.interview_status == "first round")) is not None
    # a third sync without edits changes nothing
    sync_workbook(db, user)
    assert load_workbook(path)[JOBS_SHEET].cell(row=2, column=notes_col).value == "Called the recruiter"


def test_csv_export(client, onboarded, db):
    user = db.scalar(select(User))
    text = export_csv(db, user, "jobs")
    assert text.splitlines()[0].startswith("Company Name,Position")
    assert len(text.splitlines()) == 13
    r = client.get("/api/v1/exports/csv?sheet=applications", headers=onboarded)
    assert r.status_code == 200 and "Recipient Email" in r.text


def test_notifications_respect_threshold_and_daily_cap(client, onboarded, db):
    user = db.scalar(select(User))
    in_app = list(db.scalars(select(Notification).where(Notification.kind == "new_match")))
    matches = {m.job_id: m for m in db.scalars(select(JobMatch))}
    assert in_app and all(matches[n.job_id].score >= 70 and matches[n.job_id].eligible for n in in_app)
    payload = in_app[0].payload
    for key in (
        "title",
        "company",
        "location",
        "work_arrangement",
        "score",
        "explanation",
        "url",
        "hr_email",
        "discovered_at",
    ):
        assert key in payload
    for m in matches.values():
        m.notified_at = None
    user.automation.max_daily_notifications = len(in_app) + 1
    db.commit()
    assert notify_new_matches(db, user, list(matches.values())) == 1


def test_daily_digest_groups_matches(client, onboarded, db):
    user = db.scalar(select(User))
    user.automation.notification_frequency = "daily"
    for m in db.scalars(select(JobMatch)):
        m.notified_at = None
    db.commit()
    assert notify_new_matches(db, user, list(db.scalars(select(JobMatch)))) == 0
    count = send_digest(db, user)
    assert count >= 1
    digest = db.scalar(select(Notification).where(Notification.kind == "digest"))
    assert len(digest.payload["jobs"]) == count


def test_external_channels_are_mocked(client, onboarded, db, monkeypatch):
    from app.core.config import settings
    from app.core.security import encrypt_secret

    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr(channels, "_http_override", httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(settings, "telegram_bot_token", "123:abc")
    user = db.scalar(select(User))
    user.automation.notification_channels = ["in_app", "telegram", "discord"]
    user.automation.telegram_chat_id = "42"
    user.automation.discord_webhook_encrypted = encrypt_secret("https://discord.com/api/webhooks/1/x")
    db.commit()
    r = client.post("/api/v1/notifications/test", headers=onboarded)
    statuses = {x["channel"]: x["status"] for x in r.json()["results"]}
    assert statuses == {"in_app": "sent", "telegram": "sent", "discord": "sent"}
    assert any("api.telegram.org" in c for c in calls) and any("discord.com" in c for c in calls)
