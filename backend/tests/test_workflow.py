"""Approval workflow and sending guards. No real e-mail is ever sent (MockSender)."""

import pytest
from sqlalchemy import select

from app.core.database import utcnow
from app.models import Application, JobMatch, User
from app.services.applications import (
    ApplicationError,
    approve,
    maybe_auto_approve,
    prepare_application,
    send_application,
)


def _setup(client, onboarded, db):
    user = db.scalar(select(User))
    apps = list(db.scalars(select(Application).where(Application.user_id == user.id)))
    return user, apps


def test_drafts_are_prepared_but_never_sent_automatically(client, onboarded, db, mock_sender):
    user, apps = _setup(client, onboarded, db)
    assert apps, "direct-email matches should produce drafts"
    assert all(a.status == "pending_approval" and a.approved_at is None for a in apps)
    assert mock_sender.sent == []


def test_cannot_send_without_approval(client, onboarded, db, mock_sender):
    _, apps = _setup(client, onboarded, db)
    with pytest.raises(ApplicationError, match="not been approved"):
        send_application(db, apps[0])
    r = client.post(f"/api/v1/applications/{apps[0].id}/send", headers=onboarded)
    assert r.status_code == 409
    assert mock_sender.sent == []


def test_approved_application_is_sent_with_attachments(client, onboarded, db, mock_sender):
    _, apps = _setup(client, onboarded, db)
    r = client.post(f"/api/v1/applications/{apps[0].id}/approve", json={"send_now": True}, headers=onboarded)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "sent" and body["approved_by"] == "user"
    msg = mock_sender.sent[0]
    assert msg.to == apps[0].recipient_email
    names = [a.filename for a in msg.attachments]
    assert any(n.startswith("CV_") for n in names) and any(n.endswith(".pdf") for n in names)
    events = [e["event_type"] for e in body["events"]]
    assert events[-2:] == ["approved", "sent"]


def test_duplicate_application_is_prevented(client, onboarded, db, mock_sender):
    user, apps = _setup(client, onboarded, db)
    client.post(f"/api/v1/applications/{apps[0].id}/approve", json={"send_now": True}, headers=onboarded)
    db.expire_all()
    with pytest.raises(ApplicationError, match="already applied"):
        prepare_application(db, user, apps[0].job, regenerate=True)
    r = client.post("/api/v1/applications", json={"job_id": apps[0].job_id}, headers=onboarded)
    assert r.status_code == 409


def test_company_cooldown_blocks_second_contact(client, onboarded, db, mock_sender):
    user, apps = _setup(client, onboarded, db)
    first, second = apps[0], apps[1]
    second.recipient_email = first.recipient_email
    db.commit()
    client.post(f"/api/v1/applications/{first.id}/approve", json={"send_now": True}, headers=onboarded)
    r = client.post(f"/api/v1/applications/{second.id}/approve", json={"send_now": True}, headers=onboarded)
    assert r.status_code == 409 and "already contacted" in r.json()["detail"]
    assert len(mock_sender.sent) == 1


def test_daily_limit_and_pause(client, onboarded, db, mock_sender):
    user, apps = _setup(client, onboarded, db)
    user.automation.daily_send_limit = 1
    db.commit()
    assert (
        client.post(
            f"/api/v1/applications/{apps[0].id}/approve", json={"send_now": True}, headers=onboarded
        ).status_code
        == 200
    )
    r = client.post(f"/api/v1/applications/{apps[1].id}/approve", json={"send_now": True}, headers=onboarded)
    assert r.status_code == 409 and "Daily sending limit" in r.json()["detail"]
    user.automation.daily_send_limit, user.automation.sending_paused = 10, True
    db.commit()
    r = client.post(f"/api/v1/applications/{apps[1].id}/send", headers=onboarded)
    assert r.status_code == 409 and "paused" in r.json()["detail"]


def test_editing_an_approved_draft_requires_reapproval(client, onboarded, db, mock_sender):
    _, apps = _setup(client, onboarded, db)
    client.post(f"/api/v1/applications/{apps[0].id}/approve", json={}, headers=onboarded)
    r = client.put(
        f"/api/v1/applications/{apps[0].id}/draft",
        json={"subject": "New subject", "body": "Bonjour, voici ma candidature modifiée."},
        headers=onboarded,
    )
    assert r.json()["status"] == "pending_approval" and r.json()["approved_at"] is None
    assert r.json()["draft"]["generator"] == "user"


def test_auto_mode_requires_explicit_consent(client, onboarded, db):
    r = client.put("/api/v1/settings/automation", json={"send_mode": "auto"}, headers=onboarded)
    assert r.status_code == 422
    r = client.put(
        "/api/v1/settings/automation", json={"send_mode": "auto", "confirm_auto_send": True}, headers=onboarded
    )
    assert r.status_code == 200 and r.json()["auto_send_consent_at"]
    r = client.put("/api/v1/settings/automation", json={"send_mode": "approval"}, headers=onboarded)
    assert r.json()["auto_send_consent_at"] is None


def test_auto_rule_only_approves_within_rules(client, onboarded, db):
    user, apps = _setup(client, onboarded, db)
    app = apps[0]
    user.automation.send_mode = "auto"
    assert not maybe_auto_approve(db, user, app)  # no consent timestamp
    user.automation.auto_send_consent_at = utcnow()
    user.automation.auto_send_min_score = 101
    assert not maybe_auto_approve(db, user, app)  # score below rule
    user.automation.auto_send_min_score = 55
    assert maybe_auto_approve(db, user, app) and app.approved_by == "auto_rule"


def test_send_failure_is_recorded(client, onboarded, db):
    from app.services.email_sender import factory
    from app.services.email_sender.base import SendError

    class Failing:
        provider = "failing"

        def send(self, message):
            raise SendError("SMTP authentication failed", retryable=False)

    factory.set_sender_override(Failing())
    _, apps = _setup(client, onboarded, db)
    approve(db, apps[0])
    db.commit()
    with pytest.raises(ApplicationError):
        send_application(db, apps[0])
    assert apps[0].status == "failed" and apps[0].attempts == 3 and "authentication" in apps[0].last_error


def test_opted_out_contact_is_never_emailed(client, onboarded, db, mock_sender):
    _, apps = _setup(client, onboarded, db)
    apps[0].contact.opted_out = True
    approve(db, apps[0])
    db.commit()
    with pytest.raises(ApplicationError, match="opted out"):
        send_application(db, apps[0])


def test_mark_applied_externally_and_tracking(client, onboarded, db):
    _, apps = _setup(client, onboarded, db)
    r = client.post(f"/api/v1/applications/{apps[0].id}/mark-applied", headers=onboarded)
    assert r.json()["status"] == "applied_externally"
    r = client.patch(
        f"/api/v1/applications/{apps[0].id}",
        json={"response_received": "yes", "interview_status": "scheduled"},
        headers=onboarded,
    )
    assert r.json()["interview_status"] == "scheduled"
    match = db.scalar(select(JobMatch).where(JobMatch.job_id == apps[0].job_id))
    assert match.status == "applied"
